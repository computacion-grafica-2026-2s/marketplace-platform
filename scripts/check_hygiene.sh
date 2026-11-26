#!/usr/bin/env bash
# 1. No tracked file may match *.env (only *.env.example is allowed; bare ".env" counts too).
# 2. No tracked text file may contain a private key block header.
set -u
cd "$(dirname "$0")/.." || exit 2
rc=0
bad="$(git ls-files | grep -E '(^|/)([^/]*\.)?env$' || true)"
if [ -n "$bad" ]; then
  echo "FAIL: tracked env files (only *.env.example may be committed):"
  echo "$bad" | sed 's/^/  /'
  rc=1
fi
keys="$(git ls-files -z | xargs -0 grep -I -n -E -e '-----BEGIN [A-Z ]*PRIVATE KEY-----' -- 2>/dev/null | grep -v '^scripts/check_hygiene.sh:' || true)"
if [ -n "$keys" ]; then
  echo "FAIL: private key block found:"
  echo "$keys" | sed 's/^/  /'
  rc=1
fi
[ "$rc" -eq 0 ] && echo "hygiene OK"
exit $rc
