# Sunshine Ledger — Operational Runbook

Practical reference for running, deploying, and debugging the live app.
Complements the [README](../README.md) (which covers setup/architecture) —
this covers what to do when something needs attention.

## Where things live

| Thing | Location |
|---|---|
| Docker host (`docker-host`, Proxmox VM) | `192.168.4.20` — SSH alias `docker` |
| Ollama host (Powerstation) | `192.168.4.50:11434` at time of writing — **verify current IP first**, see "Powerstation IP drift" below |
| Compose project name | `sunshineledger` (containers: `sunshineledger-{db,backend,frontend,cloudflared}-1`) |
| Public frontend | https://sunshineledger.josephbernal.com |
| Public API | https://sunshineledger-api.josephbernal.com |
| Repos | GitHub `jbern1022/Sunshine_Ledger`, Gitea `gitea.josephbernal.com/joe/Sunshine_Ledger` (both kept in sync) |
| Local working copy | This Mac, `docker --context sunshine-vm compose ...` runs commands against the remote host without SSHing in manually |

Cron jobs, `~/scripts/`, logs and local backups all live on `docker-host`,
as user `joe` (`ssh docker`). A root shell on the machine named `omen` is a
different box -- `/home/joe/scripts` doesn't exist there. Check the prompt
says `joe@docker-host` before running any host command in this runbook.

## Deploy / redeploy

**Automatic: every push to `main`.** Woodpecker
(https://woodpecker.josephbernal.com, repo `joe/Sunshine_Ledger`) runs the
backend and frontend tests on every push; on a push to `main` that passes
both, its `deploy` step runs `scripts/deploy.sh` on docker-host against the
local Docker socket. So: merge to `main`, push to gitea, and the deploy
happens -- don't also run `deploy.sh` by hand. Requirements, all one-time:

- The production `.env` copy at `/home/joe/sunshine-ledger/deploy.env` on
  docker-host (chmod 600). **That server file is the source of truth**: keys
  are added there (Cognito, AWS, `CONGRESS_API_KEY`), and a stale local `.env`
  copied over it would silently delete them. Never `scp` a local `.env` onto it.
  Use `scripts/sync-env.sh`:
  - `scripts/sync-env.sh pull` copies the server file to `./.env` (mode 600),
    backs up the old one and lists the key names added, removed or changed.
  - `scripts/sync-env.sh diff` lists differing key names only.
  - `scripts/sync-env.sh push --yes` replaces the server file, but refuses if
    the local file lacks any key the server has, and keeps
    `deploy.env.bak-<timestamp>` on the server. Recreate the backend afterwards.
  - `scripts/sync-env.sh ssm-diff` / `ssm-push --yes` compare and copy the
    server file into AWS SSM Parameter Store (`/sunshine-ledger/prod/env/*`),
    which is all the pilot-light standby can read.
  - **SSM is now the source for deploys (2026-12-09).** The Woodpecker deploy
    step builds `.env` from SSM (`ENV_SOURCE=ssm` in `.woodpecker.yml`, read-only
    IAM user `sunshine-ledger-config-reader`, secrets `aws_config_reader_id` and
    `aws_config_reader_secret`). **Change a setting with `scripts/sync-env.sh set
    KEY`** (hidden prompt) or `unset KEY --yes`, then redeploy (re-run the last
    pipeline). If AWS is unreachable the deploy warns and falls back to the host
    file `deploy.env`, which is only a cache now, so after a `set` also update it
    (or run `ssm-diff` to see what is stale). `ENV_SOURCE: file` restores the old
    behaviour (rollback = one line).
    After every successful deploy the `refresh-env-cache` step rewrites the host
    `deploy.env` from the deployed `.env` (sorted `KEY=value`, comments dropped),
    first saving the old file in `/home/joe/sunshine-ledger/deploy-env-backups/`
    (last 10 kept). The two Woodpecker secrets are scoped to this repo's deploy
    step only (changed 2026-12-09); rotate the IAM key for
    `sunshine-ledger-config-reader` by 2027-12-09.
  Values are never printed. `scripts/test-sync-env.sh` checks the script against
  a fake server.
- The repo marked **Trusted → volumes** in Woodpecker's repo settings
  (the step mounts the Docker socket and that file).

`deploy.sh` stops the deploy, before touching the running containers, if the
database isn't at the revision the new code expects (apply the migration by
hand -- see "Manual commands" -- then re-run the pipeline or `deploy.sh`), and
waits up to 30 minutes for a running `app.pipeline` job (e.g. the nightly
ingestion) rather than restarting the backend under it.

**Manual path: `scripts/deploy.sh`.** Same script, run from anywhere on the
local Mac with a clean repo checkout -- for a redeploy without a push, or
when Woodpecker is down:

```bash
scripts/deploy.sh
```

It resolves the compose file and `.env` relative to its own location (never
the caller's `cwd`), refuses to run if either is missing, refuses to build if
`NEXT_PUBLIC_API_URL` isn't a real public `https://` origin, always passes
`-p sunshineledger -f docker-compose.yml --env-file .env` against the
`sunshine-vm` docker context, and finishes by running `scripts/smoke-test.sh`
against the live site. This exists because the 2026-09-20 outage was caused
by an ad hoc `docker compose` invocation that picked up a stale scratchpad
clone's compose file and `.env` instead of the repo's own — a build that
succeeded and deployed clean, then silently pointed every visitor's browser
at `localhost`. Prefer this script over typing `docker compose` commands by
hand; use the manual commands below only for the cases it doesn't cover
(migrations) or for debugging.

**Smoke test only** (no deploy): `scripts/smoke-test.sh` — checks
`GET /health` on the public API and scans the frontend's served JS chunks
for a hardcoded `localhost` API URL, the exact failure mode from that outage.

### Manual commands (migrations, or debugging a deploy.sh failure)

All commands run from the repo root on the local Mac, targeting the remote host via the `sunshine-vm` docker context:

```bash
docker context use sunshine-vm   # or prefix each command with --context sunshine-vm

# after changing backend code:
docker compose -f docker-compose.yml build backend
docker compose -f docker-compose.yml up -d backend

# after changing frontend code (NEXT_PUBLIC_* vars are baked in at build time):
docker compose -f docker-compose.yml build frontend
docker compose -f docker-compose.yml up -d frontend

# after adding/changing a model -- generate + apply a migration:
docker compose -f docker-compose.yml run --name sl_migrate --rm=false backend \
  alembic revision --autogenerate -m "description"
docker compose -f docker-compose.yml cp sl_migrate:/app/migrations/versions/<file>.py \
  backend/migrations/versions/<file>.py
docker compose -f docker-compose.yml rm -f sl_migrate
docker compose -f docker-compose.yml build backend   # bake the migration file in
docker compose -f docker-compose.yml run --rm backend alembic upgrade head

# after a migration that ADDS a lookup/seed table (e.g. bill topic tagging's
# `tags` table) -- run the matching seed script once, or every row it
# depends on stays silently empty. tag_local_bill/assign_tags_for_bill do
# NOT raise on an empty Tag table; they just insert zero tags, so nothing
# errors and nothing warns you -- confirmed the hard way 2026-09-18, when a
# fresh deploy ran the topic-tagging backfill and silently wrote 0 tags for
# 20 bills before anyone noticed:
docker compose -f docker-compose.yml exec backend python -m app.pipeline.topic_tagging_seed
```

**Shipping a migration with CI (what worked on 2026-09-26).** A push with a
new migration makes CI's deploy step stop at deploy.sh's migration check --
by design, nothing is replaced. CI has already built the new images on
docker-host, so apply the migration with that image, then deploy:

```bash
ssh docker 'docker run --rm --network sunshineledger_default \
  --env-file ~/sunshine-ledger/deploy.env sunshineledger-backend:latest alembic upgrade head'
./scripts/deploy.sh   # from a Mac checkout at gitea/main (or restart the pipeline in Woodpecker)
```

**`--project-name`/`-p` matters if your local checkout's folder name differs
from `sunshineledger`.** Compose derives the project name from the working
directory by default, so a differently-named clone (e.g. a scratch checkout)
silently targets a *different*, parallel stack instead of the real one —
`docker compose ... ps` would show nothing instead of the live containers.
Always pass `-p sunshineledger` explicitly, or verify with `docker compose -f
docker-compose.yml -p sunshineledger ps` before any `up -d` against prod.

**Important**: `docker compose -f docker-compose.yml ...` (explicit `-f`) skips
`docker-compose.override.yml`, which is local-dev-only (bind mounts +
hot reload). Always use explicit `-f docker-compose.yml` against the remote
host — omitting it would try to bind-mount local Mac paths that don't exist
on the remote daemon.

**Container restarts wipe `/tmp`.** If you download something into a
container (e.g. a TIGER/Line shapefile) and then rebuild/restart that same
container before using the file, it's gone. Do the download and the work
that needs it in the same `docker compose exec` session, or write to a
mounted volume instead.

## Branching workflow

**Gitea `main` is canonical.** It's what production is deployed from.
GitHub is a mirror, pushed in the same step.

1. **Start every piece of work from a fresh fetch**, on a branch:
   ```bash
   git fetch --all
   git switch -c feature/<name> gitea/main
   ```
2. **Never commit directly to local `main`.** Merge a branch into `main`
   only right before pushing, and push in the same sitting:
   ```bash
   git switch main && git merge --ff-only gitea/main   # refuse to proceed if main has drifted
   git merge --no-ff feature/<name>
   git push gitea main && git push github main
   ```
3. **Deploy only a `main` that matches `gitea/main`.** Before running
   `scripts/deploy.sh`, `git rev-parse main gitea/main` should print the
   same hash twice.
4. **Don't leave unpushed work sitting across sessions.** If a branch isn't
   ready to merge, push the branch itself (`git push gitea feature/<name>`)
   so it's visible and can't silently fork from what's deployed.

Why: in the 2026-09-20 outage, local `main` (9 unpushed commits) and
`gitea/main` (20 commits, the deployed code) had diverged from a common
ancestor, and each had built its own incompatible version of bill topic
tagging with different DB schemas. Deploying local `main` mid-fix caused a
second outage (`column bill_tags.category does not exist`). Every rule above
would have caught that before it reached production.

## Scheduled ingestion

`/home/joe/scripts/run-ingestion.sh` runs on docker-host itself (not from the Mac)
via cron, operating directly on the live `sunshineledger-backend-1`
container with `docker exec` -- no repo checkout needed on that host.

```
0 4 * * *   /home/joe/scripts/run-ingestion.sh              # daily: LegiScan, Legistar, Miami iQM2, summaries, layers
0 5 * * 0   /home/joe/scripts/run-ingestion.sh --gdelt-only # weekly (Sunday): GDELT headlines only
```

The Sunday line used to be `--with-gdelt`, which repeated the whole nightly
run an hour after the 04:00 one; `--gdelt-only` runs just GDELT, now limited
to recently active bills and 45 minutes (see docs/DATA_SOURCES.md).

GDELT is deliberately weekly, not daily -- it re-checks every bill in the
database against GDELT's free DOC API with an 8s/bill minimum throttle,
so a full pass takes multiple hours even before 429 retries. Daily would
hammer a free third-party API for no real benefit.

LegiScan ingestion skips bills whose `change_hash` hasn't changed since
the last pull (see `legiscan.py`), so daily reruns only spend API quota on
bills that actually changed -- important given the 30,000 query/month
free-tier cap. Legistar and Miami iQM2 don't have the same metering
concern and just upsert every run.

Logs land in `/home/joe/scripts/ingestion.log` on docker-host (uncapped --
worth an eye on size over time, no rotation configured yet).

**Steps are deliberately isolated, and the script does not use `set -e`.**
Each source runs independently; a failure is recorded, the run continues,
and the script exits non-zero at the end naming what failed. This is not
stylistic. The original `set -e` version meant a crash in the Legistar step
cancelled the Miami scrape and the summarization run behind it — nightly
ingestion was dead for four consecutive nights (Aug 21–24) and 45 bills sat
ingested but unsummarized. If you edit this script, keep the isolation.

**The daily run also purges flag reporter emails** (`purge_flag_emails`).
The public privacy page promises emails left on "Flag this" reports are
deleted within 90 days of the report being resolved (`flags.resolved_at`,
set when a flag is marked reviewed/dismissed). This step is what keeps
that promise; if it starts failing, the privacy page becomes untrue.
Preview with `docker exec sunshineledger-backend-1 python -m
app.pipeline.purge_flag_emails --dry-run`. `/home/joe/scripts/` on docker-host is
a hand-copied snapshot of `scripts/`, not a checkout -- after changing
`run-ingestion.sh`, copy it over.

**Nothing alerts on failure.** Both this and the backup script fail loudly
to their logs, but cron discards the exit code, so "loud" still means
"nobody finds out". Until a push monitor exists (tracked in Todoist):

```bash
grep 'INGESTION FAILED' /home/joe/scripts/ingestion.log
grep 'BACKUP FAILED' /home/joe/scripts/backup.log
```

## Bill page layers (Bill Says / Interpretation / Expected Effect / Who it affects)

Design: `docs/superpowers/specs/2026-09-23-bill-layers-design.md`.

- Nightly step `bill_layers_batch --limit 400 --max-minutes 180` in
  `run-ingestion.sh`. Only blocks whose inputs changed are regenerated;
  each change inserts a new version and never edits an old one. The batch
  stops starting new bills once the wall clock budget is spent, so a large
  backlog can't run into the morning.
- Preview what would run: `docker exec sunshineledger-backend-1 python -m app.pipeline.bill_layers_batch --dry-run --limit 20`
- Layers can run a different (larger) model than summaries: set `OLLAMA_LAYERS_MODEL`
  (defaults to `OLLAMA_MODEL` when unset). Layer calls also use a longer
  timeout (300s vs. the 120s default) with one retry on a connection error.
- Quality report (writes nothing): `docker exec sunshineledger-backend-1 python -m app.pipeline.review_bill_layers --sample 20 > layers-review.md`
- Comparing two models on the exact same bills (`--model` overrides the
  configured model for the run; `--bills-from` reuses an earlier report's
  bill list). The first run draws the sample; the second reuses it with no
  `--sample` of its own, so both runs cover identical bills:
  ```bash
  python -m app.pipeline.review_bill_layers --model llama3.1:8b --bills-from <old report> --sample 20 > r8b.md
  python -m app.pipeline.review_bill_layers --model qwen2.5:14b --bills-from r8b.md > r14b.md
  ```
- Don't run a manual backfill while the nightly ingestion is running:
  concurrent writers touching the same bill will fail that bill.
- Time the first manual `--limit 25` backfill and use it to size `--limit`
  and `--max-minutes` for later runs (including the nightly step above).
- Review queue (admin auth, same as flags):
  ```bash
  curl -u "$ADMIN_USERNAME:$ADMIN_PASSWORD" https://sunshineledger-api.josephbernal.com/bill-layers/admin/unreviewed?limit=20
  curl -u "$ADMIN_USERNAME:$ADMIN_PASSWORD" -X POST -H 'Content-Type: application/json' \
    -d '{"decision":"approved"}' https://sunshineledger-api.josephbernal.com/bill-layers/admin/<id>/review
  ```
- **Who it affects** (2026-10-01; rules: Notion Data Model v1, "Scope and
  Affected Population") is generated by the nightly only when
  `LAYERS_WHO_IT_AFFECTS=true` is in the env (Mac `.env` and the host's
  `~/sunshine-ledger/deploy.env`; redeploy after changing it). Before
  turning it on, review a sample: `python -m app.pipeline.review_bill_layers
  --who-only --sample 20 > who-review.md` (one model call per bill). Turning
  it on adds one model call to every bill with text, so the backlog drains
  at the nightly `--limit` over many nights. The page picks the verb (Would
  apply / Will apply beginning ... / Applies / Would have applied) from the
  bill's current status and effective date, so a status change never needs
  a regeneration.
- Bumping a value in `METHOD_VERSIONS` (`app/pipeline/bill_layers.py`)
  re-versions every block of that kind over the following nights, and
  every new version starts "not reviewed". Don't bump for typo fixes.

## Running pipeline jobs manually

Florida amendment list and authors from flsenate.gov (one bill page per
bill at the 10 s crawl delay, ~5.5 h per regular session; resumable, since
bills already checked are skipped; no LegiScan calls). It shares
flsenate.gov with the nightly and the `flsenate-backfill.sh` chunks, so
run one flsenate job at a time and stop before 04:00 UTC:

```bash
docker exec sunshineledger-backend-1 python -m app.pipeline.flsenate_amendments --session "2026 Regular Session" --max-documents 1900
```

For one-off/ad-hoc runs (backfills, testing changes) from the Mac against
the remote docker context, rather than the scheduled job above:

```bash
# Real FL state bills (needs LEGISCAN_API_KEY in .env)
docker compose -f docker-compose.yml exec -T backend python -c "
from app.db import SessionLocal
from app.pipeline.legiscan import ingest_state_bills
db = SessionLocal()
ingest_state_bills(db, limit=1897)  # omit limit for whatever the current session size is
"

# Real Jacksonville bills (client token: jaxcityc)
docker compose -f docker-compose.yml exec -T backend python -c "
from app.db import SessionLocal
from app.pipeline.legistar import ingest_local_bills
db = SessionLocal()
ingest_local_bills(db, client_name='jaxcityc', limit=200)
"

# Real Miami bills (scraped from iQM2, not Legistar -- see gotcha below)
# Paced at the portal's Crawl-delay (60 s/request), so one run covers ~150
# requests / 150 min at most and RESUMES from the `crawl_checkpoints` row
# "iqm2:miamifl" next time. Flags: --max-requests, --max-minutes, --pace
# (cannot go below the portal's Crawl-delay; faster needs written permission
# from the portal). `source_checks` (the site's "last checked") moves only
# when a whole cycle finishes; a stopped run writes "incomplete: ..." into
# its last_result instead. To start a cycle over: delete that checkpoint row.
# The nightly runs this in the background, alongside the other steps, and its
# new items are summarized the following night. Any other iQM2 portal added
# later (Okeechobee has one) must use IQM2Client so the same policy applies.
# A deploy waits up to 30 min for a running pipeline job; this one may be
# mid-cycle, which is fine to stop: docker stop is safe, the checkpoint
# is committed after every record.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.miami_iqm2

# Backfill amendments and roll-call votes for state bills already ingested
# before those features existed (ingest_state_bills syncs both going
# forward, but skips already-stable bills entirely, so it never revisits
# them). Resumable -- bills already synced at their current change_hash are
# skipped. Costs LegiScan quota (10,000/month from 2026-10-01); see README's
# "Roll-call votes" section before running without --limit.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.legiscan --sync-history --limit 20
# Whole session from LegiScan's dataset zip: 2 API calls instead of ~6,000.
# Used on 2026-09-25 for the 2026 Regular Session (79 s).
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.legiscan --sync-history --from-dataset "2026 Regular Session"

# Amendment document text for the diff view: one getAmendment call per
# amendment without text. --clean-stored [--apply] strips form furniture
# from stored text with no API calls.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.amendments --limit 20

# Ingest a past session nightly ingestion doesn't follow (it only reads the
# current session's master list), e.g. the 2026 special sessions. 2 calls
# per session, then run bill_text for their text (2 calls per new bill).
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.legiscan --ingest-dataset "2026 Fourth Special Session"

# Flag committee sponsors (committee substitutes list their committees as
# sponsors) for sessions ingested before the flag was recorded. 2 calls each.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.legiscan --mark-committees "2026 Regular Session"

# Topic-tag bills with the local model: local bills, plus state bills with
# --include-state (LegiScan's subjects are empty for FL). No LegiScan quota.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.topic_tagging_backfill --include-state
# Hide model-assigned Governance badges on bills that have a more specific one.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.topic_tagging_backfill --hide-redundant-governance --apply

# Census/BLS overlay (needs CENSUS_API_KEY). Bump ACS_YEAR in
# demographic_overlay.py each December when the next 5-year release is out.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.demographic_overlay

# LegiScan quota: 10,000 calls/month from 2026-10-01. Every LegiScan CLI
# (and the nightly LegiScan step) ends by printing "LegiScan API calls this
# run: N (op counts)" -- HTTP logging is off, so that line is the only
# record. See docs/DATA_SOURCES.md.

# Summarize bills whose summaries are missing or stale. Safe and cheap to
# re-run: each claim stores a hash of what generated it (source text +
# model + prompt version), so unchanged bills are skipped without a model
# call, and amended bills are refreshed. The run logs how many it skipped.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.summarize_batch

# Re-summarize everything regardless of hash (after a prompt change, say).
# Expensive at full corpus size -- normally the hash check is what you want.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.summarize_batch --force

# One-off: mark pre-existing claims as current instead of re-summarizing
# them. Read the docstring first -- it asserts each stored summary came
# from the description now in the DB, which is false for any bill amended
# since it was last summarized.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.summarize_batch --mark-current

# GDELT headlines (slow -- ~8s/bill minimum due to rate limiting, see gotcha below)
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.gdelt

# FL staff bill analyses (legislative-intent context, per-committee-stop --
# a bill can pick up several over its life). One getBill call per already-
# ingested bill plus one getSupplement call per not-yet-stored analysis, so
# it spends real LegiScan quota; safe to re-run, only fetches new ones.
docker compose -f docker-compose.yml exec -T backend python -m app.pipeline.staff_analysis
```

## Secrets / rotation

All production secrets live in `deploy.env` on docker-host (the source of
truth; see "Deploy / redeploy" above for `scripts/sync-env.sh`). There is no
standing `.env` on the Mac. A copy of every key is kept in AWS SSM Parameter
Store (SecureString, `/sunshine-ledger/prod/env/<KEY>`, account 269314582841,
us-east-2). Since 2026-12-09 the deploy reads SSM, so rotate with
`scripts/sync-env.sh set KEY` and redeploy (and keep deploy.env, the fallback
cache, in step).

| Secret | Where to get a new one |
|---|---|
| `LEGISCAN_API_KEY` | legiscan.com account |
| `CLOUDFLARE_TUNNEL_TOKEN` | Zero Trust → Networks → Tunnels → sunshine-ledger. Rotating requires updating the tunnel in Cloudflare's dashboard, then `./scripts/deploy.sh` (the cloudflared services only start with `--profile tunnel`, which deploy.sh passes) |
| `POSTGRES_PASSWORD` | Change in `.env`, then `docker compose up -d db backend` -- existing data isn't affected, just the connection credential |
| `OLLAMA_HOST` | See "Powerstation IP drift" below |

## Known gotchas (learned the hard way during the build)

- **Powerstation IP drift — real cause found.** Not simple DHCP lease
  renewal as first assumed: the Powerstation has **two network interfaces
  live on the same LAN at once** -- wired Ethernet via a Hyper-V virtual
  switch ("LabSwitch", MAC `34-5A-60-C5-B5-3D`) and Wi-Fi (MAC
  `AC-F2-3C-CB-BC-B7`) -- each with its own DHCP-assigned IP (`.50` and
  `.48` respectively at time of writing). Ollama binds `0.0.0.0` so it's
  reachable on whichever is current; `OLLAMA_HOST` breaks silently
  whenever the "live" one isn't the one it's pointed at. If summarization
  stops working, check the Powerstation's current IP (`ipconfig` over
  SSH: `ssh powerstation "ipconfig | findstr IPv4"`) before assuming
  Ollama itself is down. Real fix: DHCP-reserve the wired MAC, or just
  disable Wi-Fi on a machine that's always plugged in anyway (see Todoist
  ticket).
- **Ollama must run as a scheduled task, not from the tray app.** On
  2026-09-23 the nightly summaries failed because the Powerstation had
  rebooted and nobody signed in. The tray app only starts Ollama at sign-in,
  and when it did start it often came up **CPU-only**: its GPU discovery ran
  before the NVIDIA driver was ready. On CPU the default context is 4096
  tokens, which silently truncates bill prompts. Separately, the tray app's
  own Settings → Context length overrides the `OLLAMA_CONTEXT_LENGTH`
  environment variable (it was set to 128k, too big for the 12 GB card).
  Fix: `scripts/powerstation/`. In an admin PowerShell on the Powerstation,
  run `powershell -ExecutionPolicy Bypass -File .\install-ollama-tasks.ps1`
  from that folder. It sets machine env `OLLAMA_HOST=0.0.0.0:11434` and
  `OLLAMA_CONTEXT_LENGTH=8192`, and registers two tasks. "Ollama Server"
  starts at boot after a 2-minute delay, whether or not anyone signs in.
  "Ollama Watchdog" runs every 5 minutes and restarts the server if the API
  is down or it fell back to CPU (a GPU retry is attempted at most once per
  30 minutes). It also moves the tray app's Startup shortcut aside.
  Logs: `%LOCALAPPDATA%\Ollama\serve-task.log` and `watchdog.log`. Undo with
  `uninstall-ollama-tasks.ps1`. Quick GPU check from the Mac:
  `ssh powerstation "powershell -NoProfile -Command \"Select-String -Path $env:LOCALAPPDATA\Ollama\serve-task.log -Pattern 'inference compute' | Select-Object -Last 1\""`
  must name the RTX 5070, not `library=cpu`. A missed night doesn't need
  a manual rerun: summarization only processes bills without current
  summaries, so the next nightly run catches up.
- **Miami's iQM2 attachments are not bill text, and some contain personal
  data.** iQM2 legislation pages link documents via
  `FileOpen.aspx?Type=N&ID=NNNNN`. At least one of those is a scan of
  **public comment cards carrying residents' full names and home street
  addresses**. Do not add iQM2 attachment ingestion without a verified way
  to tell the legislation document apart from comment cards, minutes and
  videos — feeding one of these to the summarizer would republish private
  addresses on a public site and contradict the privacy page. Miami bills
  summarize from their descriptions instead, which is a deliberate choice,
  not an unfinished one (see the Todoist ticket for the full reasoning).
- **Legistar client tokens aren't guessable from the city name.** Miami's
  is `miamifl`, Jacksonville's is `jaxcityc`, Fort Lauderdale's is
  `fortlauderdale`. Wrong guesses 500 with `LegistarConnectionString
  setting is not set up in InSite for client: X` -- confirm via
  `https://webapi.legistar.com/v1/{token}/Matters?$top=1` before wiring
  up a new city.
- **`MatterName` is null on every Legistar client tested so far** (Miami,
  Jacksonville, Fort Lauderdale) -- the real title lives in `MatterTitle`.
  `legistar.py` already handles this; if a new city's ingestion produces
  bills with empty titles, this is the first thing to check.
- **Miami's Legistar client (`miamifl`) is not the city's real active
  data source.** It only has ~6 legacy records, no sponsor data. Miami's
  actual current legislation lives on a completely different platform
  (Granicus iQM2, `miamifl.iqm2.com`), scraped by `miami_iqm2.py` instead.
  If you're investigating a new city and its Legistar client returns very
  few records, check whether it's actually the city's primary system
  before concluding "not much data" -- it might be the wrong system
  entirely (Orlando: eSCRIBE. Tampa: its Municode is a codified-law
  repository, the wrong shape, but its meetings are on OnBase Agenda Online).
  See docs/NATIONWIDE_COVERAGE.md and docs/ONBOARDING_A_CITY.md.
- **Cloudflare's free Universal SSL only covers one level of wildcard
  subdomain.** A hostname like `api.sunshineledger.example.com` (two
  labels before the root domain) fails the TLS handshake outright --
  `curl` reports `TLS alert, handshake failure`, which looks like a
  connectivity problem but is actually a missing certificate. Keep every
  public hostname to a single label (`sunshineledger-api.example.com`,
  not `api.sunshineledger.example.com`).
- **GDELT's free DOC API rate-limits harder than documented.** Even an
  8-second-minimum throttle with 30s/2-retry backoff can still get
  bursts of 429s if run right after other GDELT activity. The batch
  script (`gdelt.py`) skips a bill that fails rather than aborting the
  whole run -- if a run comes back with low success numbers, it's likely
  rate limiting, not a code bug. Re-running later picks up where it left
  off (dedup by URL).
- **New `Entity` rows have `None`, not `{}`, for `external_ids`/
  `attributes` until the first `db.flush()`.** These columns use a
  DB-level `default=dict` that only applies at INSERT time. Spreading
  `{**entity.external_ids, ...}` on a freshly-constructed (unflushed)
  entity raises `TypeError: 'NoneType' object is not a mapping`. Always
  pass `external_ids={}` explicitly in the constructor, or flush first.
- **Watch DB column length limits when ingesting free-text fields from
  external sources.** `entity.name` is capped at 500 chars, `bill.chamber`
  at 50 -- both have been hit by real data (a Legistar `MatterTitle` or a
  `department` field longer than the column). Truncate before storing IDs
  that don't have a controlled max length.

## Running tests

```bash
./scripts/run-tests.sh
```

Spins up an ephemeral Postgres/PostGIS container (tmpfs data, distinct db
name, port never exposed to the host) on the **local Docker Desktop
context**, runs the backend pytest suite against it, then tears the whole
stack down -- pass or fail. It never touches the `sunshine-vm` remote
context or any real data; that's why the script hardcodes
`--context desktop-linux` rather than using whatever context happens to be
active.

Coverage so far: pure-function pipeline parsing/mapping (`legiscan.py`,
`gdelt.py`) and the bills/flags API routes (including the admin auth
gate), using FastAPI's `TestClient` with a real DB per test rolled back
via a savepoint.

Frontend tests run separately (Vitest + React Testing Library, no
container needed -- everything's mocked at the `lib/api` boundary):

```bash
cd frontend && npm test
```

Covers `BillCard` (expand-to-fetch-sources, flag submission success/error)
and the browse page (`geo`-filter passthrough to the API, pagination).
No component/integration tests for the map view yet (Leaflet + jsdom is
more friction than it's worth right now).

## Reviewing flags (the correction process)

Rules: Notion "Correction, Dispute & Right-of-Reply Process" (decisions
agreed 2026-10-01). Targets: Critical, triage in 2 days and decide in 7;
Material, 7 and 30; Minor, as time allows. A disputed statement stays
visible with a label, never hidden. Every correction keeps the earlier
text, the corrected text and the evidence. All endpoints use HTTP Basic
(`ADMIN_USERNAME`/`ADMIN_PASSWORD`; unset = every request rejected).

```bash
API=https://sunshineledger-api.josephbernal.com; AUTH="-u admin:<password>"
# Queue: open (pending + triaged), Critical first, then oldest.
curl $AUTH "$API/flags/admin"                      # ?status=pending|triaged|decided|dismissed|all

# Triage: dismiss spam/off-topic/duplicates...
curl $AUTH -H "Content-Type: application/json" -d '{"dismiss": true, "note": "spam"}' "$API/flags/admin/<id>/triage"
curl $AUTH -H "Content-Type: application/json" -d '{"duplicate_of_id": "<other-id>"}' "$API/flags/admin/<id>/triage"
# ...or set severity; "disputed": true puts the Disputed label on the page
# (material/critical only).
curl $AUTH -H "Content-Type: application/json" -d '{"severity": "critical", "disputed": true}' "$API/flags/admin/<id>/triage"

# Decide. no_change needs an explanation only:
curl $AUTH -H "Content-Type: application/json" \
  -d '{"decision": "no_change", "explanation": "Section 1 does say 15 days."}' "$API/flags/admin/<id>/decide"
# Anything else records a correction (change_type must match the decision):
curl $AUTH -H "Content-Type: application/json" -d '{
  "decision": "correction", "explanation": "The deadline is 30 days.",
  "correction": {"change_type": "correction", "severity": "material",
    "explanation": "Interpretation misread Section 1.",
    "prior_text": "...", "current_text": "...", "prior_version": 1, "current_version": 2,
    "evidence_links": [{"url": "https://www.flsenate.gov/...", "role": "supporting"}],
    "origin": "sunshine_ledger_ai", "was_reviewed": false}}' "$API/flags/admin/<id>/decide"

# A correction nobody reported (internal_review | source_change | methodology_change):
curl $AUTH -H "Content-Type: application/json" -d '{"bill_entity_id": "<bill>", "object_type": "page_copy",
  "trigger": "internal_review", "change_type": "correction", "severity": "minor",
  "explanation": "Fixed a broken source link."}' "$API/corrections/admin"

# A verified right-of-reply response (verify via the contact on their
# official filing first; verified_via is shown publicly):
curl $AUTH -H "Content-Type: application/json" -d '{"bill_entity_id": "<bill>", "responder_name": "...",
  "responder_role": "Sponsor", "text": "...", "received_at": "2026-10-01T12:00:00Z",
  "verified_via": "confirmed via the email on the Division of Elections candidate filing"}' "$API/responses/admin"
```

Public: `GET /corrections` (Material + Critical; `?severity=critical`
narrows, `?severity=all` adds Minor; `?change_type=` filters; entries carry
`bill_number`/`bill_name`), and each `GET /bills/{id}` carries `disputes`,
`corrections` and `responses`. On the site: labels on the affected block,
vote or amendment ("Disputed — under review", "Corrected [date]" plus the
earlier-version note for Material/Critical), the bill's "Corrections,
disputes and responses" section (`#corrections`, all severities), the
`/corrections` log, and the methodology "Found something wrong?" section.
For a block, set `object_id` to the bill_layer version id (any version of
the block matches). Decided and dismissed flags start the 90-day reporter-email
retention clock (`purge_flag_emails`).

## Monitoring

Heartbeat-ping scaffolding shipped 2026-09-02 (`scripts/monitoring.sh`,
wired into both `backup-db.sh` and `run-ingestion.sh` — see "Scheduled
ingestion" above). Each script pings on success and failure; a *missing*
ping is itself an alert, which catches the job not running at all, not
just a job that ran and failed.

**State as of 2026-09-22 (audited from Kuma's own database):**
`~/scripts/monitoring.env` exists on docker-host, and Kuma has a Push monitor for
the nightly backup ("Sunshine Ledger nightly backup"). There's no Push
monitor for ingestion yet, and the frontend has an HTTP monitor but the API
doesn't.

**Push URLs must use `http://localhost:3001/api/push/<token>`, never the
public `https://uptime.josephbernal.com/...` URL Kuma displays.** The public
hostname sits behind Authelia, so a cron job's unauthenticated `curl` gets a
302 to the login page and never reaches Kuma. `monitor_ping` swallows the
failure by design, so nothing logs it. That's exactly what happened: backups
succeeded every night, while Kuma recorded "No heartbeat in the time window"
and marked the backup monitor DOWN every day, at least 2026-09-18 → 09-22.
Kuma runs on the same host as cron, so `localhost` skips the auth proxy
entirely.

**A DOWN monitor still pages nobody unless Kuma has a notification
channel.** As of this audit it had none. ntfy runs on the same host
(`http://192.168.4.20:8095`). Add it under Settings → Notifications with
"Default enabled" and "Apply on all existing monitors" ticked, then check it
with a test notification.

Point the API's HTTP monitor at `/health/data`, not `/health`. See below for
why.

Two endpoints exist, and they answer different questions:

```bash
# Liveness: is the process up. Dependency-free by design -- it must not
# start failing because the database is slow or the pipeline is behind.
curl -s https://sunshineledger-api.josephbernal.com/health

# Freshness: is the DATA current. 200 when healthy, 503 when stale, with
# `reasons` naming the failing check.
curl -s https://sunshineledger-api.josephbernal.com/health/data

curl -s -o /dev/null -w "%{http_code}\n" https://sunshineledger.josephbernal.com/
```

`/health` alone is not enough, and this is not hypothetical: it stayed
green through three days of stale data (Aug 21-24) while nightly ingestion
crashed every night. The process was alive the entire time. `/health/data`
is the check that would have caught it — point any monitor at that one.

It flags three conditions:
- Last ingestion older than 48h (one missed daily run is tolerated so a
  single transient failure doesn't page anyone).
- Bills older than 24h that still have no summary. The 24h grace exists
  because scraping and summarizing run back-to-back in the same job, so a
  bill without a summary mid-run is normal rather than a fault.
- An election calendar past its `verify_by` date. Those dates are
  hand-entered from the state's published calendar with no machine-readable
  feed behind them, and the stakes are higher than for bill data — the next
  Florida event is a **voter registration deadline**, and publishing a wrong
  one could cost someone their vote. When this fires, re-check the dates
  against the source in `app/data/elections.py` and move `verify_by`
  forward.

## Backups

Automated, off-box, and restore-tested as of 2026-08-04.

- **What**: `pg_dump -F c` (custom format, compressed) of the full
  database, run against the live `sunshineledger-db-1` container.
- **Where**: `/home/joe/scripts/backup-db.sh` on docker-host, cron'd
  daily at 03:00 (`crontab -l` on docker-host to confirm). Local copies land in
  `/home/joe/sunshineledger-backups/` on docker-host.
- **Off-box destination**: rsynced to the Pi (`192.168.4.2`,
  `/home/joe/backups/sunshineledger/`) — a separate physical device, so an
  docker-host disk failure doesn't take the backups with it. The rsync uses a
  dedicated key (`~/.ssh/sunshineledger_backup_key` on docker-host) restricted via
  `rrsync -wo` in the Pi's `authorized_keys` — that key can only write into
  that one directory, nothing else on the Pi is reachable with it.
- **Second off-site copy (S3, outside the house)**: when `S3_BACKUP_BUCKET` is
  set in the cron environment, the verified dump is also uploaded to
  `s3://sunshine-ledger-backups-269314582841/backups/` (us-east-2, versioned,
  SSE-S3, TLS-only; lifecycle expires `backups/` after 30 days and old versions
  after 7). The credential is IAM user `sunshine-ledger-backup-writer`, which can
  only `s3:PutObject` on `backups/*`, so the script never lists, reads back or
  prunes in S3. Once configured, an S3 failure fails the run and turns Kuma red
  even though the Pi copy succeeded; the verified local dump is kept. Until
  configured, the log says "S3 copy skipped".

  Setup on docker-host (owner):
  1. Install the AWS CLI v2.
  2. Put the writer's keys in `~/.aws/credentials` under `[sunshine-backup]`
     (`chmod 600`).
  3. Add `S3_BACKUP_BUCKET=sunshine-ledger-backups-269314582841` to the backup
     cron line (or the environment file it sources).
  4. Run the script once by hand and confirm the log line
     `Uploaded to s3://…` and a green Kuma push.
  5. Copy the new `scripts/backup-db.sh` to `/home/joe/scripts/` (keep a
     `.bak-YYYYMMDD`).
- **Retention**: 14 days, pruned automatically both on docker-host (by the backup
  script itself) and on the Pi (separate cron job there, since the
  restricted key can't run arbitrary prune commands remotely). On docker-host the
  prune runs *before* the dump, deliberately — see below.
- **Failure handling**: the script fails loudly (`BACKUP FAILED: <reason>`
  on stderr) and deletes its own partial dump (a verified dump is kept if only
  an off-site copy failed), so the backup directory
  never contains a file that isn't a real backup. It checks free space up
  front, runs `pg_restore --list` against the dump to confirm the archive
  is actually restorable, and enforces a minimum size as a backstop.

  **A backup that "exists" is not a backup that works.** On 2026-08-21 a
  full disk produced a 0-byte dump that looked like a success until the
  log was read by hand. The failure was also self-reinforcing: retention
  pruning used to run at the *end*, so an aborted run never pruned, and
  the next run had no more space than the last. If you touch the ordering
  in this script, keep the prune first.

  Cron still swallows the non-zero exit, so nothing actively alerts yet —
  check `/home/joe/scripts/backup.log`, or grep it for `BACKUP FAILED`.

### Restoring

```bash
# Get a dump onto the box you're restoring to (from docker-host or the Pi copy),
# then, against a target Postgres/PostGIS instance:
docker cp sunshineledger-<timestamp>.dump <target-container>:/tmp/restore.dump
docker exec <target-container> pg_restore -U sunshine -d sunshine_ledger --no-owner /tmp/restore.dump
```

Expect three harmless `schema "tiger"/"tiger_data"/"topology" already
exists` errors if restoring into a fresh `postgis/postgis` image (it
creates those schemas itself on init; pg_dump also captures them since the
extension owns them). Everything else should restore cleanly.

**This was verified end-to-end on 2026-08-04**: restored a real production
dump into a disposable throwaway container and confirmed `entities` (bill
count) and `claims` counts matched production exactly (2,311 bills, 4,240
claims), with real bill numbers present. The disposable container was
removed after verification — this wasn't left running.

## Evidence vault and signed fingerprints

`scripts/evidence-sync.sh` runs on docker-host at 03:45 UTC (cron, installed by
`~/sunshine-aws-setup/install-host-scripts.sh`), after the 03:00 backup. It copies new promise
snapshots from the `sunshineledger_snapshots` volume to the vault
(`s3://sunshine-ledger-evidence-269314582841-us-east-2-an/snapshots/`), writes a manifest of
SHA-256 fingerprints (the newest dump, each new snapshot, the previous manifest), signs it with
KMS `alias/sunshine-ledger-evidence-signing`, and stores `manifests/YYYY/<date>.json` + `.sig`.
Local copies: `~/evidence-manifests/`. Log: `~/scripts/evidence.log`. Tests:
`bash scripts/test-evidence-sync.sh`.

**Source changes.** Each manifest also has `source_changes`: pages fetched again at the same URL
whose bytes changed in the last 26 h (`python -m app.promises.changes`, run in the backend
container). Each entry gives the URL, the old and new SHA-256, fetch times and both vault paths.
`"review": "needs review"` means the visible text changed. `"markup only"` means only the HTML
changed (tokens, nonces). `null` means the check could not run that night. Nothing is shown on
the site yet. Two limits: the promise crawler fetches a page only once today (no re-crawl
schedule), so changes appear only after a re-crawl is added; and a page that reverts to an earlier
version is not recorded again (`uq_site_snapshots_content`). List every change ever seen:
`docker exec sunshineledger-backend-1 python -m app.promises.changes --all`.

**Verify a manifest** (anyone, with only the public key):
`openssl dgst -sha256 -verify docs/evidence-signing-public-key.pem -signature DATE.json.sig DATE.json`
prints `Verified OK`. Then compare a file's `sha256sum` with its entry, and each manifest's
`previous_manifest.sha256` with the file before it.

**The lock.** Object Lock GOVERNANCE, 365 days by default, on every object version. docker-host's
credential can add objects but cannot read, delete or bypass the lock. **Takedown** (a court order,
or a private person's details in a snapshot): from an admin session,
`aws s3api delete-object --bucket <vault> --key <key> --version-id <id> --bypass-governance-retention`.
CloudTrail records it (vault writes are data events on trail `sunshine-ledger-audit`). Note the
reason in the corrections log; the day's manifest keeps the fingerprint, which shows that something
was removed without revealing it. Never switch the bucket default to COMPLIANCE: no one could then
remove anything, even for a legal order.

## Pilot-light failover (AWS standby)

Keeps the site readable when the home internet (or docker-host) is down.
Built 2026-11-26; Todoist parent task "AWS pilot-light failover".

**How it works.** A *stopped* EC2 instance, `sunshine-ledger-standby`
(t3a.medium, x86 because `postgis/postgis` has no arm64 image), waits in
the Sunshine_Ledger AWS project (us-east-2). When the uptime alarm
`sunshine-ledger-api-down` fires (two failed 5-minute periods), the Lambda
`sunshine-ledger-standby-control` tags it `standby-mode=failover` and starts
it. On boot, `scripts/standby/standby-boot.sh` reads the settings from SSM,
restores the newest dump from `s3://sunshine-ledger-backups-269314582841/backups/`,
starts the stack with `docker-compose.standby.yml` (READ_ONLY: writes answer
503, the site shows the "backup copy" banner), and only once the API and
site answer locally starts **one** `cloudflared` connector on the production
tunnel. Cloudflare then sends traffic to it. Measured on 2026-12-14: ~11 min
to detect and start, then ~3 min to serve.

When home comes back, the alarm goes OK; the Lambda waits 10 minutes, checks
it is still OK, then stops the standby and retags it `refresh`.

**Why the uptime check can tell them apart.** The standby joins the same
tunnel, so it answers the public `/health` too. `/health` returns
`"read_only": true` there, and the Route 53 check string-matches
`"read_only":false`, so standby answers still count as "home is down" and
the standby is not stopped while it is the only origin.

**What is stale during a failover.** Data is last night's 03:00 dump (up to
~24 h old); no ingestion runs (no Ollama, no LegiScan pulls); reader flags,
corrections, admin reviews, accounts and watchlists are paused (503). Code is
whatever the last weekly refresh built (at most ~1 week behind `main`,
**provided `main` was pushed to GitHub**: the standby builds from the mirror).

**Weekly refresh.** EventBridge Scheduler `sunshine-standby-weekly-refresh`
(Sundays 10:00 ET) starts it in refresh mode: pull from the GitHub mirror
(branch = instance tag `standby-git-ref`, normally `main`), rebuild, restore
the newest dump as a test, check the apps answer, power off. It never joins
the tunnel. You get an email either way ("weekly refresh OK" / "FAILED"). Its
`Code:` line names the commit it built; "OK" does not mean that commit is
current, so compare it with `git log -1 origin/main`.

**Safety limits.**
- Failover powers itself off after 24 h (`shutdown -h +1440`); cancel from
  a shell on it with `sudo shutdown -c`.
- Instance tag `automation=disabled` stops alarm-driven starts (you still
  get the email). Set it before planned work at home that would trip the
  alarm, and remove it afterwards.
- The Lambda's role can only start/stop/retag instances tagged
  `role=standby`; the instance's role can only read the backups, the SSM
  settings and publish to the alert topic. No SSH keys, no inbound ports.
- `cloudflared` on the standby has `restart: "no"` and the boot script
  removes any leftover connector first, so a reboot never rejoins the tunnel.

**Manual operations** (profile `sunshine-ledger`, region us-east-2):

```bash
ID=$(aws ec2 describe-instances --filters Name=tag:role,Values=standby \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
# fail over by hand (e.g. planned home maintenance)
aws ec2 create-tags --resources $ID --tags Key=standby-mode,Value=failover
aws ec2 start-instances --instance-ids $ID
# fail back by hand: stop it, and reset the mode
aws ec2 stop-instances --instance-ids $ID
aws ec2 create-tags --resources $ID --tags Key=standby-mode,Value=refresh
# pause / resume the automation
aws ec2 create-tags --resources $ID --tags Key=automation,Value=disabled
aws ec2 delete-tags --resources $ID --tags Key=automation
# a shell on it (no SSH): Session Manager
aws ssm start-session --target $ID      # then: sudo journalctl -u sunshine-standby
```

**Lab rehearsal 2026-12-02 (alarm chain only, not a game day).** The stacks
were built from scratch in a separate test account and the Route 53 check was
failed on purpose. Times from CloudWatch alarm history and the control
Lambda's logs (UTC): alarm ALARM 03:31:58; Lambda retagged the instance
`failover` and started it 03:32:10 (12 s later); check restored, alarm OK
03:36:58; Lambda stopped it and retagged `refresh` at 03:47:46 (10 min 48 s
after OK, which includes the 10-minute wait). The failure was injected at about
03:20, so detection to start was about 12 minutes. **Not tested:** the
restore, the read-only site and the tunnel join. That test instance had no
Docker or `sunshine-standby` service, so only the alarm, Lambda, start and
stop path was proven. The real game day ran later, on 2026-12-14 (below).

**Game day 2026-12-14 (planned failover, passed).** Script and pass criteria:
`docs/GAME_DAY_2026-12-06.md`. Both home `cloudflared` containers were stopped
on docker-host and later started again; nothing was touched in AWS.

| Mark | Time (UTC) | Since T0 |
|---|---|---|
| T0 home tunnel stopped | 16:00:02 | 0 |
| T1 alarm ALARM | 16:10:51 | 10 min 49 s |
| T2 standby running | by 16:11:29 | 11 min 27 s |
| Restore done | 16:12:36 | 12 min 34 s |
| T3 standby joined the tunnel | 16:13:49 | 13 min 47 s |
| T4 home tunnel started | 16:18:26 | 18 min 24 s |
| T5 alarm OK | 16:20:51 | 20 min 49 s |
| T6 standby stopped | 16:31:49 | 31 min 47 s |

Boot to serving took 143 s: settings at 7 s, 204 MB dump downloaded at 14 s,
restore done at 70 s (22,280 entities, 34,500 claims, 0 unexpected
`pg_restore` errors), API up at 81 s, site up at 142 s. The home, bill and
sponsor pages loaded with the backup banner. `POST /flags` answered 503.

**Cost (Cost Explorer, checked 2026-12-16, figures still marked estimated):**
EC2 $0.023 + EBS $0.077 + public IPv4 $0.003 = $0.10 for 2026-12-14, under the
$0.25 pass mark. The day includes both failovers (07:41-07:56 unplanned,
16:11-16:31 planned). EBS is charged every day, running or not.

Findings:
- The GitHub mirror had not been pushed since 2026-12-01, so the standby ran
  code 11 merges old (only the nightly pipeline differed). Pushed the same day.
- The report form showed "Couldn't submit. Try again." on the 503. Fix on
  branch `fix/report-form-read-only`.
- `POST /usage` also answers 503 on the standby, so failover visits are not
  counted.

Decisions: prebuilt images (ECR + CodeBuild) and a static S3 mirror are not
needed. Not tested: home and the standby both unavailable. Cost of the test is
still to be checked in Cost Explorer (from 2026-12-16, pass is under $0.25).

**Unplanned failover, same day.** Both home tunnel connectors lost their
connections at 07:33. Alarm 07:40:51, standby started 07:41, "serving
(read-only)" email 07:43, alarm OK 07:45:51, standby stopped 07:56. No manual
action.

**Incident 2026-11-26 (false failover, ~5 h).** While the uptime bridge was being switched to the
string-match check, its `CHECK_NAME` was also renamed (`sunshine-ledger-api-home`), so it published the
metric under a dimension the alarm does not watch. The alarm (dimension `Check=sunshine-ledger-api`) got
no data at all; it treats missing data as breaching, fired at 14:10 UTC, and the Lambda started the
standby although home was up. With both connected, Cloudflare sent roughly half the visitors to the
standby's stale, read-only copy, and with no data the alarm could never clear, so it never failed back.
(An IAM-permission lag on the bridge that morning was first blamed; it only added a few minutes.)
`CHECK_NAME` was restored at 19:50 UTC. Stopped by hand
at 19:13 UTC; no data lost (the standby refuses writes). Fixes: `CHECK_NAME` back to the alarm's dimension (and a warning in its source,
`infra/aws/uptime-bridge/`); the bridge now uses Route 53's own
rule (healthy when more than 18% of checkers pass), and the control Lambda **confirms the outage with
Route 53 before starting** (it refuses, and emails "failover NOT started", when more than 18% of
checkers still reach home). Lesson: change monitoring with `automation=disabled` set.

**Cost.** ~$2.40/month for the stopped 30 GB disk, plus ~$0.04/hour only
while it runs (t3a.medium + public IPv4): the weekly refresh is ~30-40 min.

