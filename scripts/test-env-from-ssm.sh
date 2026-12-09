#!/usr/bin/env bash
# Offline test for scripts/env-from-ssm.sh with a fake `aws`. No network.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
fail() { echo "FAIL: $*"; exit 1; }
cat > "$W/aws" <<'STUB'
#!/usr/bin/env bash
[ -n "${FAKE_FAIL:-}" ] && { echo "boom" >&2; exit 255; }
if [ -n "${FAKE_JSON:-}" ]; then printf '%s\n' "$FAKE_JSON"; else echo '{"Parameters":[]}'; fi
STUB
chmod +x "$W/aws"; export AWS="$W/aws"
export FAKE_JSON='{"Parameters":[{"Name":"/sunshine-ledger/prod/env/DATABASE_URL","Value":"postgres://secret-db"},{"Name":"/sunshine-ledger/prod/env/OLLAMA_HOST","Value":"http://x"}]}'
S="$HERE/env-from-ssm.sh"

"$S" "$W/out.env" 2>/dev/null
[ "$(stat -c %a "$W/out.env" 2>/dev/null || stat -f %Lp "$W/out.env")" = 600 ] || fail "output not mode 600"
grep -qx 'DATABASE_URL=postgres://secret-db' "$W/out.env" || fail "key missing from output"

printf 'DATABASE_URL=postgres://secret-db\nOLLAMA_HOST=http://x\n' > "$W/host.env"
"$S" "$W/out2.env" --compare "$W/host.env" 2>/dev/null || fail "identical files reported as different"

printf 'DATABASE_URL=postgres://secret-db\nOLLAMA_HOST=http://old\nEXTRA=1\n' > "$W/host2.env"
set +e; err=$("$S" "$W/out3.env" --compare "$W/host2.env" 2>&1); rc=$?; set -e
[ "$rc" = 3 ] || fail "differences should exit 3, got $rc"
grep -q 'OLLAMA_HOST (value differs)' <<<"$err" || fail "changed key not reported"
grep -q 'EXTRA (only in file)' <<<"$err" || fail "file-only key not reported"
grep -q -e 'secret-db' -e 'http://' <<<"$err" && fail "a value was printed"

FAKE_JSON='{"Parameters":[]}' bash -c "'$S' '$W/o4.env'" 2>/dev/null && fail "empty SSM should fail"
FAKE_FAIL=1 bash -c "'$S' '$W/o5.env'" 2>/dev/null && fail "unreachable SSM should fail"
echo "env-from-ssm tests passed"
