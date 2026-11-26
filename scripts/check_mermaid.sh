#!/usr/bin/env bash
# Render every mermaid block in docs/**/*.md with @mermaid-js/mermaid-cli. Fails on any syntax error
# and names the markdown file, block number and start line.
# Needs node/npx and a headless Chromium (puppeteer downloads one on first use).
# Env: MERMAID_NO_SANDBOX=1 adds --no-sandbox (needed in CI and in containers running as root).
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
python3 "$ROOT/scripts/extract_mermaid.py" "$WORK/mmd" "$ROOT" || exit 2

if [ "${MERMAID_NO_SANDBOX:-0}" = "1" ]; then
  echo '{"args":["--no-sandbox","--disable-setuid-sandbox"]}' > "$WORK/puppeteer.json"
else
  echo '{"args":[]}' > "$WORK/puppeteer.json"
fi

fail=0
total=0
while IFS=$'\t' read -r name md n start; do
  [ -z "$name" ] && continue
  total=$((total + 1))
  if ! npx --yes @mermaid-js/mermaid-cli@"${MERMAID_CLI_VERSION:-11.4.2}" \
      -p "$WORK/puppeteer.json" -i "$WORK/mmd/$name" -o "$WORK/mmd/$name.svg" -q < /dev/null > "$WORK/log.txt" 2>&1; then
    fail=$((fail + 1))
    echo "MERMAID FAILED: $md block #$n (code starts at line $start)"
    sed 's/^/    /' "$WORK/log.txt" | head -20
  else
    echo "ok: $md block #$n"
  fi
done < "$WORK/mmd/manifest.tsv"
echo "rendered $total blocks, $fail failed"
[ "$fail" -eq 0 ]
