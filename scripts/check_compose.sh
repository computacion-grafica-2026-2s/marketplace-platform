#!/usr/bin/env bash
# Create env files from the *.example files in a temp copy of compose/ and run `docker compose config`.
# Nothing is written inside the repository. Needs the Docker CLI with the compose plugin (no daemon needed).
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ "${COMPOSE_IN_PLACE:-0}" = "1" ]; then
  # CI: the runner is disposable, so create the (git-ignored) files in the repo like the compose file expects.
  mkdir -p "$ROOT/compose/env"
  for f in "$ROOT"/env-examples/*.env.example; do b="$(basename "$f" .example)"; cp "$f" "$ROOT/compose/env/$b"; done
  cp "$ROOT/compose/.env.example" "$ROOT/compose/.env"
  docker compose -f "$ROOT/compose/docker-compose.yml" config > /dev/null && docker compose -f "$ROOT/compose/docker-compose.yml" -f "$ROOT/compose/docker-compose.catalog.yml" config > /dev/null
  exit $?
fi
# Local: the compose file has relative build contexts (../../marketplace-*), so keep the same depth:
# TMP/platform/compose, with the env files beside it.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/platform/compose/env"
cp "$ROOT/compose/docker-compose.yml" "$ROOT/compose/docker-compose.catalog.yml" "$TMP/platform/compose/"
cp "$ROOT/compose/.env.example" "$TMP/platform/compose/.env"
for f in "$ROOT"/env-examples/*.env.example; do b="$(basename "$f" .example)"; cp "$f" "$TMP/platform/compose/env/$b"; done
docker compose -f "$TMP/platform/compose/docker-compose.yml" config > /dev/null && docker compose -f "$TMP/platform/compose/docker-compose.yml" -f "$TMP/platform/compose/docker-compose.catalog.yml" config > /dev/null
rc=$?
[ "$rc" -eq 0 ] && echo "docker compose config OK" || echo "FAIL: docker compose config"
exit $rc
