#!/usr/bin/env bash
# Sunshine Ledger — scheduled data ingestion.
#
# Runs from the Omen docker host itself (crontab), operating directly on
# the locally-running `sunshineledger-backend-1` container via `docker
# exec` -- no repo checkout needed on this host, the image already has
# the pipeline code baked in.
#
# Steps, in order: pull new/changed state bills (LegiScan), pull new
# local matters (Legistar: Jacksonville only -- Miami's Legistar client
# is stale, see docs/RUNBOOK.md), scrape Miami's real source (iQM2, paced, in the background),
# summarize anything new, update bill page layers, purge expired flag
# reporter emails.
#
# GDELT is deliberately NOT run on every invocation: it re-checks every
# bill in the database against GDELT's free DOC API (~8s/bill minimum
# throttle, heavy 429 rate limiting observed even with backoff), so a
# full pass takes multiple hours and hammers a free third-party API.
# Run it weekly, not daily, and on its own: `--gdelt-only` runs just that
# step. (The weekly job used to be `--with-gdelt`, which repeated the whole
# nightly run -- LegiScan calls, summaries, layers -- an hour after the
# 04:00 run had done it.) It doesn't ping the ingestion monitor, which
# watches the nightly run.
#
# Usage: run-ingestion.sh [--gdelt-only]

# NOT `set -e`. The steps below are independent data sources, and an
# earlier failure must not cancel the later ones: a single over-long
# Jacksonville committee name crashed the Legistar step on four consecutive
# nights, and because the script aborted there, the Miami scrape and the
# summarization run never executed at all. Each step now records its own
# failure and the script reports them together at the end.
set -uo pipefail

# shellcheck source=monitoring.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/monitoring.sh"

CONTAINER="sunshineledger-backend-1"

# The AWS pilot-light standby runs with READ_ONLY=true: it serves the last S3
# dump, and anything written there is lost on failback. Ingestion writes to the
# database directly (not through the API's read-only guard), so it must not run.
if [ "$(docker exec "$CONTAINER" printenv READ_ONLY 2>/dev/null | tr '[:upper:]' '[:lower:]')" = "true" ]; then
    echo "[$(date)] READ_ONLY=true in ${CONTAINER} (standby): ingestion skipped."
    exit 0
fi
MODE="${1:-}"

FAILED_STEPS=()

# Run one pipeline step, isolating its failure from the rest of the run.
step() {
    local name="$1"
    shift
    echo "[$(date)] ${name}"
    if ! "$@"; then
        echo "[$(date)] STEP FAILED: ${name}" >&2
        FAILED_STEPS+=("$name")
    fi
}

py() {
    docker exec "$CONTAINER" python -c "$1"
}

# Steps that only fetch from outside sources and are safe to repeat get one
# more try at the end of the run. The home internet drops for minutes at a
# time (Nov 2026: five nights; the 11-25 run lost LegiScan and Miami to
# "Temporary failure in name resolution"), which outlasts the per-request
# backoff in app/pipeline/_retry.py (~3.5 min). Steps that need Ollama or that
# can't be re-run (the background Miami scrape) are plain `step`s.
NET_RETRY_NAMES=()
NET_RETRY_CMDS=()
net_step() {
    local name="$1" before=${#FAILED_STEPS[@]}
    step "$@"
    if [ ${#FAILED_STEPS[@]} -gt "$before" ]; then
        NET_RETRY_NAMES+=("$name")
        NET_RETRY_CMDS+=("$(printf '%q ' "${@:2}")")
    fi
}

retry_network_steps() {
    [ ${#NET_RETRY_NAMES[@]} -gt 0 ] || return 0
    local wait="${NET_RETRY_WAIT_MINUTES:-15}" i name kept
    echo "[$(date)] ${#NET_RETRY_NAMES[@]} network step(s) failed; one retry in ${wait} min: ${NET_RETRY_NAMES[*]}"
    sleep $(( wait * 60 ))
    for i in "${!NET_RETRY_NAMES[@]}"; do
        name="${NET_RETRY_NAMES[$i]}"
        echo "[$(date)] Retry: ${name}"
        # The command was serialized with printf %q, so eval only re-splits it.
        if eval "${NET_RETRY_CMDS[$i]}"; then
            echo "[$(date)] RECOVERED on retry: ${name}"
            kept=()
            for f in "${FAILED_STEPS[@]}"; do [ "$f" = "$name" ] || kept+=("$f"); done
            FAILED_STEPS=(${kept[@]+"${kept[@]}"})
        else
            echo "[$(date)] STEP FAILED again: ${name}" >&2
        fi
    done
}

if [ "$MODE" = "--gdelt-only" ]; then
    echo "[$(date)] Starting GDELT headline refresh."
    step "GDELT headline refresh" docker exec "$CONTAINER" python -m app.pipeline.gdelt
    [ ${#FAILED_STEPS[@]} -eq 0 ] || exit 1
    echo "[$(date)] GDELT headline refresh complete."
    exit 0
elif [ -n "$MODE" ]; then
    echo "Usage: $0 [--gdelt-only]" >&2
    exit 2
fi

echo "[$(date)] Starting scheduled ingestion run."

# Miami's iQM2 portal asks for one request a minute (robots.txt Crawl-delay:
# 60; policy approved 2026-10-29), so its step takes hours. It runs alongside
# everything else, on its own host, so it never delays another jurisdiction.
# It stops itself at its request or time cap (MIAMI_IQM2_MAX_MINUTES, default
# 150) and resumes from its checkpoint the next night. Its new items are
# summarized the following night. The exit code is read at the end.
MIAMI_LOG="$(mktemp -t miami-iqm2.XXXXXX)"
echo "[$(date)] Miami iQM2 scrape started in the background (log: ${MIAMI_LOG})"
( docker exec "$CONTAINER" python -m app.pipeline.miami_iqm2 \
      --max-minutes "${MIAMI_IQM2_MAX_MINUTES:-150}" >"$MIAMI_LOG" 2>&1; echo $? >"${MIAMI_LOG}.rc" ) &
MIAMI_PID=$!

miami_finish() {
    wait "$MIAMI_PID" 2>/dev/null
    cat "$MIAMI_LOG"
    local rc
    rc="$(cat "${MIAMI_LOG}.rc" 2>/dev/null || echo 1)"
    rm -f "$MIAMI_LOG" "${MIAMI_LOG}.rc"
    return "$rc"
}

# LegiScan's free tier is 10,000 calls/month from 2026-10-01. The nightly
# sync imports the session dataset when it changes (2 calls), fetches only
# bills changed since, takes new text documents from flsenate.gov, and stops
# at LEGISCAN_NIGHTLY_CALL_BUDGET calls a night (default 250); the rest wait
# a night. The calls go into the monthly ledger, and the next step posts an
# ntfy warning at 70% and 90% of LEGISCAN_MONTHLY_LIMIT.
net_step "LegiScan state bills" py "
from app.db import SessionLocal
from app.pipeline.legiscan import nightly_state_sync, report_api_usage
db = SessionLocal()
try:
    written = nightly_state_sync(db)
    print(f'LegiScan: {len(written)} bills changed/new')
finally:
    print(report_api_usage(db))
"

step "LegiScan usage check" docker exec "$CONTAINER" python -m app.pipeline.usage_alerts

# Every client marked nightly in CLIENT_JURISDICTIONS (legistar.py): adding a
# Legistar city is one registry entry, not an edit here.
# Paused while webapi.legistar.com refuses every request (403 since 2026-12-07),
# so that the run's up/down ping can report other failures again. To pause:
# `touch` the file below. To resume: delete it. Not a way around the block:
# nothing is requested while paused.
LEGISTAR_PAUSE_FILE="${LEGISTAR_PAUSE_FILE:-$HOME/scripts/legistar.paused}"
if [ -e "$LEGISTAR_PAUSE_FILE" ]; then
    echo "[$(date)] SKIPPED: Legistar (nightly cities) is paused ($LEGISTAR_PAUSE_FILE)"
else
    net_step "Legistar (nightly cities)" docker exec "$CONTAINER" python -m app.pipeline.legistar --nightly --limit 200
fi

# Legislation text for city/county items, newest first. Capped so a first run
# on a new city can't run long; items with no usable attachment are re-checked
# every 14 days, not every night. Runs before the summarizer so new text is used.
net_step "Legistar bill text" docker exec "$CONTAINER" python -m app.pipeline.bill_text --source legistar --limit 100

# (Miami iQM2 is already running in the background; see the top of the run.)

# Florida's congressional delegation: roster and tenures, sponsored and
# cosponsored bills (needs CONGRESS_API_KEY in the container; skipped without
# it), and roll-call votes from the House Clerk and the Senate (no key).
# See docs/FEDERAL_CONGRESS.md.
net_step "Federal roster" docker exec "$CONTAINER" python -m app.federal.roster
net_step "Federal sponsorships" docker exec "$CONTAINER" sh -c 'if [ -n "$CONGRESS_API_KEY" ]; then python -m app.federal.sponsorships; else echo "CONGRESS_API_KEY not set; skipped"; fi'
net_step "Federal roll calls" docker exec "$CONTAINER" python -m app.federal.rollcalls --max-minutes 40
net_step "Federal bill text and Florida places" docker exec "$CONTAINER" sh -c 'if [ -n "$CONGRESS_API_KEY" ]; then python -m app.federal.texts --limit 50; else echo "CONGRESS_API_KEY not set; skipped"; fi'

# Winners' own sites (promises): new sites and unavailable pages are tried
# nightly; a site is re-crawled in full once its last complete crawl is a week
# old (RECRAWL_AFTER), so same-URL changes reach evidence-sync.sh at 03:45. One
# request per host per minute; 400 requests a night spreads a full cycle
# (~140 sites x up to 8 pages) over about three nights.
net_step "Promise sites" docker exec "$CONTAINER" python -m app.promises.crawler --max-requests 400

step "Summarize new/changed bills" docker exec "$CONTAINER" python -m app.pipeline.summarize_batch

# Bill page layers (Bill Says / Interpretation / Expected Effect). Only
# re-generates blocks whose inputs changed. Capped per night, both by bill
# count and by wall clock, so a large backlog (e.g. after a prompt change)
# can't run into the morning. The first nightly run did
# 150 bills in 31 min (2026-09-25), so 400 should take ~85 min.
step "Bill layers" docker exec "$CONTAINER" python -m app.pipeline.bill_layers_batch --limit 400 --max-minutes 180

# Impact Lens: map the Who-it-affects entries Bill layers just produced to questions.
# Stored only; mappings that need review are held back from readers until approved
# (docs/IMPACT_LENS_NIGHTLY_MAPPING.md). Bounded by bills and wall clock; a method or
# vocabulary bump drains its backlog over several nights, newest bills first.
step "Impact Lens mapping" docker exec "$CONTAINER" python -m app.impact_lens.map_batch --pending --limit 200 --max-minutes 60

step "Miami iQM2 scrape (finish)" miami_finish

# Not ingestion, but it needs to run daily and this is the daily job. Keeps
# the privacy page's promise: reporter emails on flags resolved 90+ days ago
# are deleted.
step "Purge old flag reporter emails" docker exec "$CONTAINER" python -m app.pipeline.purge_flag_emails

retry_network_steps

if [ ${#FAILED_STEPS[@]} -gt 0 ]; then
    # Exit non-zero as well as pinging: the exit code is what a human sees
    # running this by hand, the ping is what reaches someone at 4am.
    echo "[$(date)] INGESTION FAILED: ${#FAILED_STEPS[@]} step(s) -- ${FAILED_STEPS[*]}" >&2
    # Name the failing steps in the alert. The four-night outage was one
    # step failing while the rest were fine; an alert that says which one
    # turns a debugging session into a glance.
    monitor_ping "${INGESTION_PUSH_URL:-}" down \
        "${#FAILED_STEPS[@]} step(s) failed: ${FAILED_STEPS[*]}" "$SECONDS"
    exit 1
fi

echo "[$(date)] Scheduled ingestion run complete (all steps OK)."
monitor_ping "${INGESTION_PUSH_URL:-}" up "all steps OK" "$SECONDS"
