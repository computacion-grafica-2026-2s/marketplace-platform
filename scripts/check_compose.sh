#!/usr/bin/env bash
# Create env files from the *.example files in a temp copy of compose/ and run `docker compose config` on the base file and
# on base + catalog overlay. Then check the Railway-like architecture of the rendered models (see check_compose_model.py):
# no volume shared by backend and workers with the catalog, same-origin proxy settings, matching proxy secrets.
# Nothing is written inside the repository. Needs the Docker CLI with the compose plugin (no daemon needed) and python3.
# The overlay uses the `!reset` YAML tag: Docker Compose 2.24.4 or newer.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Minimum Compose version for `!reset`.
ver="$(docker compose version --short 2>/dev/null | sed 's/^v//')"
if [ -z "$ver" ]; then echo "FAIL: docker compose is not available"; exit 1; fi
if [ "$(printf '%s\n%s\n' 2.24.4 "$ver" | sort -V | head -1)" != "2.24.4" ]; then
  echo "FAIL: Docker Compose $ver is older than 2.24.4 (the catalog overlay needs the !reset tag)"; exit 1
fi

check_model() { # dir with compose files
  local d="$1" base="$1/docker-compose.yml" cat="$1/docker-compose.catalog.yml"
  docker compose -f "$base" config > /dev/null || return 1
  docker compose -f "$base" -f "$cat" config > /dev/null || return 1
  docker compose -f "$base" config --format json > "$d/base.json" || return 1
  docker compose -f "$base" -f "$cat" config --format json > "$d/catalog.json" || return 1
  python3 "$ROOT/scripts/check_compose_model.py" "$d/base.json" "$d/catalog.json"
}

if [ "${COMPOSE_IN_PLACE:-0}" = "1" ]; then
  # CI: the runner is disposable, so create the (git-ignored) files in the repo like the compose file expects.
  mkdir -p "$ROOT/compose/env"
  for f in "$ROOT"/env-examples/*.env.example; do b="$(basename "$f" .example)"; cp "$f" "$ROOT/compose/env/$b"; done
  cp "$ROOT/compose/.env.example" "$ROOT/compose/.env"
  check_model "$ROOT/compose"
  rc=$?
  rm -f "$ROOT/compose/base.json" "$ROOT/compose/catalog.json"
  [ "$rc" -eq 0 ] && echo "docker compose config OK" || echo "FAIL: docker compose config"
  exit $rc
fi
# Local: the compose file has relative build contexts (../../marketplace-*), so keep the same depth:
# TMP/platform/compose, with the env files beside it.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/platform/compose/env"
cp "$ROOT/compose/docker-compose.yml" "$ROOT/compose/docker-compose.catalog.yml" "$TMP/platform/compose/"
cp "$ROOT/compose/.env.example" "$TMP/platform/compose/.env"
for f in "$ROOT"/env-examples/*.env.example; do b="$(basename "$f" .example)"; cp "$f" "$TMP/platform/compose/env/$b"; done
check_model "$TMP/platform/compose"
rc=$?
[ "$rc" -eq 0 ] && echo "docker compose config OK" || echo "FAIL: docker compose config"
exit $rc
