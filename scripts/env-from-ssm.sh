#!/usr/bin/env bash
# Build a production .env from SSM Parameter Store (/sunshine-ledger/prod/env/*).
#
#   scripts/env-from-ssm.sh OUT_FILE                    write OUT_FILE (mode 600) from SSM
#   scripts/env-from-ssm.sh OUT_FILE --compare FILE     also report key NAMES that differ from FILE
#
# Used by the Woodpecker deploy step (ENV_SOURCE=ssm | ssm-check). Values are never printed, only key
# names. Exits non-zero if SSM is unreachable, returns nothing, or (with --compare) a key differs, so
# the caller decides whether to fall back to the cached host file. Same raw KEY=value convention as
# scripts/sync-env.sh. Overridable for tests: AWS, SSM_ENV_PREFIX.
set -euo pipefail
AWS="${AWS:-aws}"
PREFIX="${SSM_ENV_PREFIX:-/sunshine-ledger/prod/env}"; PREFIX="${PREFIX%/}"
OUT="${1:?usage: env-from-ssm.sh OUT_FILE [--compare FILE]}"; shift || true
CMP=""
if [ "${1:-}" = "--compare" ]; then CMP="${2:?--compare needs a file}"; fi
sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum; else shasum -a 256; fi; }  # Alpine vs macOS
umask 077
TMP="$(mktemp)"; trap 'rm -f "$TMP" "$TMP.a" "$TMP.b"' EXIT

"$AWS" ssm get-parameters-by-path --path "$PREFIX" --recursive --with-decryption --output json \
  | jq -r --arg p "$PREFIX/" '.Parameters[] | "\(.Name | ltrimstr($p))=\(.Value)"' | LC_ALL=C sort > "$TMP"
if [ ! -s "$TMP" ]; then echo "ERROR: SSM returned no parameters under $PREFIX" >&2; exit 2; fi
echo "==> SSM: $(wc -l < "$TMP" | tr -d ' ') keys under $PREFIX" >&2

if [ -n "$CMP" ]; then
  hashed() { # KEY<TAB>sha256(value), from a KEY=value file
    sed -nE 's/^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$/\2\t\3/p' "$1" | LC_ALL=C sort -t$'\t' -k1,1 -u \
      | while IFS=$'\t' read -r k v; do printf '%s\t%s\n' "$k" "$(printf '%s' "$v" | sha256 | cut -d' ' -f1)"; done
  }
  hashed "$TMP" > "$TMP.a"; hashed "$CMP" > "$TMP.b"
  diffs=$(join -t $'\t' -a 1 -a 2 -e MISSING -o 0,1.2,2.2 "$TMP.a" "$TMP.b" | awk -F'\t' '$2 != $3 {print $1 " (" ($2=="MISSING"?"only in file":($3=="MISSING"?"only in SSM":"value differs")) ")"}')
  if [ -n "$diffs" ]; then echo "DIFFERENCES between SSM and $CMP (names only):" >&2; echo "$diffs" | sed 's/^/  /' >&2; install -m 600 "$TMP" "$OUT"; exit 3; fi
  echo "==> SSM matches $CMP (every key and value)" >&2
fi
install -m 600 "$TMP" "$OUT"
