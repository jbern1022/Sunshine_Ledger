#!/usr/bin/env bash
# Capture the official source documents of a featured case into the evidence snapshot volume, so the nightly
# evidence sync copies them to the Object Lock vault and lists them in the signed fingerprint manifest
# (Gate 3 condition (e); docs/grant-ready/CASE_HB1389.md section 8).
#
#   scripts/capture-case-sources.sh --check   # fetch, compare with the recorded SHA-256, store nothing (runs anywhere)
#   scripts/capture-case-sources.sh           # same, then store the documents in the volume (run on docker-host)
#
# Only rows of the manifest that have a recorded SHA-256 are captured (the official flsenate.gov documents).
# A MISMATCH means the source changed since it was fingerprinted: the new bytes are still stored under their own
# hash, and the script exits 3 so the change is not missed. Files are stored as <first 2 hex>/<sha256>.<ext>, the
# same layout the promises crawler uses, so evidence-sync.sh needs no change.
set -euo pipefail

MANIFEST="${MANIFEST:-$(cd "$(dirname "$0")/.." && pwd)/docs/grant-ready/case-hb1389-sources.csv}"
VOLUME="${SNAPSHOT_VOLUME:-sunshineledger_snapshots}"
DOCKER="${DOCKER:-docker}"
UA="SunshineLedger-evidence-capture/1.0 (public records)"
MODE=store; [ "${1:-}" = "--check" ] && MODE=check

hash256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
log() { echo "[$(date -u +%FT%TZ)] case-capture: $*"; }

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
changed=0; fetched=0
# CSV: document,url,sha256,bytes,captured_on,in_vault (the document name may be quoted and contain commas)
python3 - "$MANIFEST" > "$TMP/rows.tsv" <<'PY'
import csv,sys
for r in csv.DictReader(open(sys.argv[1])):
    if r["sha256_at_capture"].strip(): print("\t".join([r["url"],r["sha256_at_capture"].strip(),r["document"].replace("\t"," ")]))
PY
[ -s "$TMP/rows.tsv" ] || { log "no rows with a recorded SHA-256 in $MANIFEST"; exit 1; }

while IFS=$'\t' read -r url want doc; do
  f="$TMP/dl.bin"
  code=$(curl -sS -m 90 -L -A "$UA" -o "$f" -w '%{http_code}' "$url") || { log "FAILED fetch: $url"; exit 2; }
  [ "$code" = 200 ] || { log "FAILED $url (HTTP $code)"; exit 2; }
  got=$(hash256 "$f"); fetched=$((fetched+1))
  case "$url" in */PDF|*.PDF|*.pdf) ext=pdf;; *) ext=html;; esac
  if [ "$got" = "$want" ]; then log "MATCH    $got  $doc"; else log "MISMATCH $got (recorded $want)  $doc"; changed=$((changed+1)); fi
  mkdir -p "$TMP/out/${got:0:2}"; cp "$f" "$TMP/out/${got:0:2}/$got.$ext"
  sleep 2
done < "$TMP/rows.tsv"

if [ "$MODE" = store ]; then
  "$DOCKER" run --rm -v "$TMP/out":/in:ro -v "$VOLUME":/s alpine:3 sh -c '
      # NB: not `cp -rn /in/. /s/` or `cp -rn /in/* /s/`: busybox cp -rn exits 0 but skips any prefix directory that
      # already exists in the volume (found 2026-12-15). Copy file by file, never overwriting, then verify.
      cd /in && find . -type f | while read -r f; do
        mkdir -p "/s/$(dirname "$f")" && cp -n "$f" "/s/$f" || exit 1
      done
      find . -type f | while read -r f; do [ -f "/s/$f" ] || { echo "missing in volume: $f" >&2; exit 1; }; done' \
    || { log "FAILED to write to volume $VOLUME"; exit 2; }
  log "stored $fetched file(s) in volume $VOLUME; the next evidence sync copies them to the vault and signs the manifest"
else
  log "check only: nothing stored ($fetched fetched)"
fi
[ "$changed" -eq 0 ] || { log "WARNING: $changed document(s) differ from the recorded fingerprint"; exit 3; }
