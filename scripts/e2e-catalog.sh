#!/usr/bin/env bash
# Prueba local de punta a punta del catálogo 3D con la arquitectura de Railway (tareas T9 y T13).
# Levanta el Compose principal más compose/docker-compose.catalog.yml (PDF temporal en el bucket, sin disco compartido,
# el navegador y la API a través del proxy del frontend), construye y publica el catálogo en MinIO, y comprueba
# cotizaciones, correo, modelo prefirmado, CORS, límites por IP detrás del proxy y los casos de error.
# Guía: docs/phase5/04-local-run.md.
#
# Uso: scripts/e2e-catalog.sh [--no-build] [--keep] [--no-down]
#   --no-build  no reconstruye imágenes (usa las existentes)
#   --keep      no ejecuta `down -v` al terminar (deja el stack para la prueba de navegador)
# Variables: E2E_PROJECT (proyecto Compose, por defecto t13catalog), E2E_QUOTE_TIMEOUT (segundos por cotización).
# Los puertos del host salen de compose/.env (FRONTEND_HOST_PORT, BACKEND_HOST_PORT, MAILPIT_UI_PORT, MINIO_API_PORT).
# Requisitos: docker con el plugin compose (2.24.4 o más nuevo, por `!reset`), python3 (solo biblioteca estándar),
# compose/.env y compose/env/*.env creados desde los ejemplos. Los hermanos marketplace-backend/-frontend/-cad-worker
# deben estar junto al repo.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 2
BUILD=1
KEEP=0
for arg in "$@"; do
  case "$arg" in
    --no-build) BUILD=0 ;;
    --keep|--no-down) KEEP=1 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "Argumento desconocido: $arg"; exit 2 ;;
  esac
done

PROJECT="${E2E_PROJECT:-t13catalog}"
export COMPOSE_BAKE=false   # sin buildx: el constructor clásico basta
DC=(docker compose -p "$PROJECT" --project-directory "$ROOT/compose" -f "$ROOT/compose/docker-compose.yml" -f "$ROOT/compose/docker-compose.catalog.yml")

# Valores de compose/.env (solo los que usa la prueba), con los mismos valores por defecto del Compose.
envval() { local v; v="$(grep -E "^$1=" "$ROOT/compose/.env" 2>/dev/null | tail -1 | cut -d= -f2-)"; echo "${v:-$2}"; }
FRONT_PORT="$(envval FRONTEND_HOST_PORT 3000)"
BACK_PORT="$(envval BACKEND_HOST_PORT 8000)"
MINIO_PORT="$(envval MINIO_API_PORT 9000)"
export FRONTEND_URL="$(envval FRONTEND_ORIGIN "http://localhost:$FRONT_PORT")"
export API_URL="${API_URL:-$FRONTEND_URL/api/v1}"                    # a través del proxy del frontend
export DIRECT_API_URL="${DIRECT_API_URL:-http://localhost:$BACK_PORT/api/v1}"   # directo al backend (solo para comprobar el proxy)
export PROXY_SECRET="$(envval PROXY_SHARED_SECRET local-dev-proxy-secret-0123456789)"
export MAILPIT_URL="${MAILPIT_URL:-http://localhost:$(envval MAILPIT_UI_PORT 8025)}"
export S3_PUBLIC_ENDPOINT="$(envval S3_ENDPOINT "http://minio.localhost:$MINIO_PORT")"
export S3_BUCKET="$(envval S3_BUCKET catalog-local)"
export S3_REGION="$(envval S3_REGION us-east-1)"
export S3_READ_KEY_ID="$(envval S3_APP_ACCESS_KEY_ID app-runtime)"            # clave de ejecución (política app-runtime)
export S3_READ_SECRET="$(envval S3_APP_SECRET_ACCESS_KEY app-runtime-local-secret)"
EMPTY_BUCKET="$(envval S3_EMPTY_BUCKET catalog-empty)"
export S3_PARTIAL_BUCKET="$(envval S3_PARTIAL_BUCKET catalog-partial)"
export S3_ADMIN_KEY_ID="$(envval MINIO_ROOT_USER minio-local-admin)"      # solo para preparar el bucket parcial
export S3_ADMIN_SECRET="$(envval MINIO_ROOT_PASSWORD minio-local-admin-secret)"
# Etiqueta de versión del catálogo: 7 caracteres hexadecimales (el commit corto de este repo, o ceros).
export CATALOG_GIT_SHA="${CATALOG_GIT_SHA:-$(git -C "$ROOT" rev-parse --short=7 HEAD 2>/dev/null || echo 0000000)}"
PY=(python3 "$ROOT/scripts/e2e_catalog.py")

FAILED=0
T0=$(date +%s)
paso() { echo; echo "=== $* ($(( $(date +%s) - T0 )) s desde el inicio)"; }
run_py() { "${PY[@]}" "$@" || FAILED=$((FAILED + 1)); }
fallo() { echo "FALLO  $*"; FAILED=$((FAILED + 1)); }
bien() { echo "OK     $*"; }

wait_http() { # url, tope en segundos
  local end=$(( $(date +%s) + $2 ))
  while [ "$(date +%s)" -lt "$end" ]; do
    curl -fsS -o /dev/null --max-time 3 "$1" 2>/dev/null && return 0
    sleep 2
  done
  return 1
}

wait_exit_ok() { # servicio, tope: espera a que el trabajo de un solo uso termine con código 0
  local svc="$1" end=$(( $(date +%s) + $2 )) cid state code
  while [ "$(date +%s)" -lt "$end" ]; do
    cid="$("${DC[@]}" ps -a -q "$svc" 2>/dev/null | head -1)"
    if [ -n "$cid" ]; then
      state="$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null)"
      code="$(docker inspect -f '{{.State.ExitCode}}' "$cid" 2>/dev/null)"
      if [ "$state" = "exited" ]; then [ "$code" = "0" ] && return 0 || return 1; fi
    fi
    sleep 3
  done
  return 2
}

# Reinicia solo backend y workers con variables distintas (las del shell pesan más que compose/.env).
# El limitador de la API es en memoria: reiniciar el backend lo deja en cero.
restart_app() {
  "${DC[@]}" up -d --no-deps --force-recreate backend quotation-worker email-worker > /dev/null 2>&1
  wait_http "$API_URL/health" 90 || fallo "el backend no respondió (a través del frontend) tras el reinicio"
  sleep 3
}

cleanup() {
  if [ "$KEEP" = "1" ]; then
    echo; echo "Stack conservado (--keep). Para limpiar: docker compose -p $PROJECT --project-directory compose -f compose/docker-compose.yml -f compose/docker-compose.catalog.yml down -v"
  else
    echo; echo "Limpiando: docker compose down -v"
    "${DC[@]}" down -v --remove-orphans > /dev/null 2>&1
  fi
}
trap cleanup EXIT

for f in compose/.env compose/env/backend.env compose/env/cad-worker.env compose/env/frontend.env; do
  [ -f "$ROOT/$f" ] || { echo "FALLO  falta $f (cópialo desde los ejemplos: ver docs/phase5/04-local-run.md)"; exit 2; }
done

# ---------------------------------------------------------------- (a) stack
paso "Paso a: stack arriba y sano"
if [ "$BUILD" = "1" ]; then
  T=$(date +%s); "${DC[@]}" build > /tmp/e2e-catalog-build.log 2>&1 \
    && bien "imágenes construidas en $(( $(date +%s) - T )) s (log: /tmp/e2e-catalog-build.log)" \
    || { fallo "la construcción de imágenes falló (ver /tmp/e2e-catalog-build.log)"; exit 1; }
fi
"${DC[@]}" down -v --remove-orphans > /dev/null 2>&1   # estado limpio: bases y buckets nuevos
T=$(date +%s)
"${DC[@]}" up -d > /tmp/e2e-catalog-up.log 2>&1 || { fallo "docker compose up falló (ver /tmp/e2e-catalog-up.log)"; exit 1; }
wait_http "$API_URL/health" 180 || { fallo "el backend no respondió (a través del frontend) en 180 s"; exit 1; }
wait_http "$FRONTEND_URL/login" 120 || fallo "el frontend no respondió en 120 s"
bien "servicios arriba en $(( $(date +%s) - T )) s"
run_py stack

# Sin disco compartido: ningún volumen en backend, worker de cotización ni worker de correo (ni bind mounts).
shared=""
for svc in backend quotation-worker email-worker; do
  cid="$("${DC[@]}" ps -q "$svc" | head -1)"
  mounts="$(docker inspect -f '{{range .Mounts}}{{.Type}}:{{.Destination}} {{end}}' "$cid" 2>/dev/null)"
  [ -z "${mounts// /}" ] && bien "$svc no monta ningún volumen" || { fallo "$svc monta: $mounts"; shared="$shared $svc"; }
done
backend_tmp="$("${DC[@]}" exec -T backend sh -c 'ls -A /var/lib/marketplace/tmp 2>/dev/null | wc -l' | tr -d ' \r')"
[ "${backend_tmp:-x}" = "0" ] && bien "el directorio temporal local del backend está vacío (el PDF no pasa por disco)" || fallo "el directorio temporal local del backend no está vacío (${backend_tmp:-?})"

# ---------------------------------------------------------------- (b) catálogo
paso "Paso b: catálogo construido y publicado; política de la clave de ejecución"
T=$(date +%s)
wait_exit_ok catalog-builder 1500
case $? in
  0) bien "catalog-builder terminó con código 0 en $(( $(date +%s) - T )) s" ;;
  1) fallo "catalog-builder terminó con error: $("${DC[@]}" logs --tail 15 catalog-builder 2>&1 | tail -15)"; exit 1 ;;
  *) fallo "catalog-builder no terminó en 1500 s"; exit 1 ;;
esac
run_py catalog
run_py policy
restart_app   # el backend arrancó antes de que existiera catalog/current.json: se reinicia para leer el catálogo ya publicado

# ---------------------------------------------------------------- (c), (d), (e), (f)
paso "Pasos c y d: cotizaciones de los tres productos con modelo, correo y PDF (PDF temporal en S3, sin disco compartido)"
run_py quotes --timings
paso "Paso e: URL prefirmada, GLB, CORS y 404 sin modelo"
run_py model
paso "Paso f: producto sin modelo (DRONE_CHASSIS) con el worker mock, PDF subido y leído por el bucket"
run_py drone

# ---------------------------------------------------------------- límites por IP detrás del proxy
paso "Paso d (T13): límites por IP detrás del proxy (backend recién reiniciado)"
restart_app
run_py limits
restart_app   # la prueba siguiente agota el cupo de la IP del anfitrión
run_py limits-peer

paso "Paso e (T13): TRUSTED_PROXY_SECRET ausente en el backend, secreto presente en el frontend"
TRUSTED_PROXY_SECRET="" restart_app
run_py noproxy

# ---------------------------------------------------------------- PDF grande por enlace de descarga
paso "Paso a (T13): PDF grande por enlace de descarga (EMAIL_MAX_ATTACHMENT_BYTES=60000, enlace de 1 minuto)"
EMAIL_MAX_ATTACHMENT_BYTES=60000 DOWNLOAD_LINK_TTL_MINUTES=1 restart_app
EMAIL_MAX_ATTACHMENT_BYTES=60000 DOWNLOAD_LINK_TTL_MINUTES=1 run_py large

# ---------------------------------------------------------------- catálogo apagado
paso "Paso g: CATALOG_ENABLED=false"
CATALOG_ENABLED=false CATALOG_REQUIRED_TEMPLATES="" restart_app
run_py nocatalog

# ---------------------------------------------------------------- bucket sin current.json
paso "Paso f (T13): catálogo encendido con plantillas obligatorias y un bucket sin catalog/current.json ($EMPTY_BUCKET)"
CATALOG_ENABLED=true S3_BUCKET="$EMPTY_BUCKET" restart_app
run_py empty

# ---------------------------------------------------------------- combinación válida sin entrada en el manifiesto
paso "Paso e (2): combinación válida sin entrada en el manifiesto (bucket $S3_PARTIAL_BUCKET)"
run_py partial-prepare
CATALOG_ENABLED=true S3_BUCKET="$S3_PARTIAL_BUCKET" restart_app
run_py partial

# ---------------------------------------------------------------- credenciales incorrectas
paso "Paso g (T13): credenciales S3 incorrectas"
BAD_ID="bad-key-id-e2e"; BAD_SECRET="bad-secret-e2e-not-valid"
CATALOG_ENABLED=true S3_ACCESS_KEY_ID="$BAD_ID" S3_SECRET_ACCESS_KEY="$BAD_SECRET" restart_app
run_py badcreds
LOGS="$("${DC[@]}" logs --no-color backend quotation-worker email-worker frontend 2>&1)"
for secret in "$BAD_ID" "$BAD_SECRET" "$S3_READ_SECRET" "$S3_ADMIN_SECRET" "$PROXY_SECRET"; do
  if grep -qF -- "$secret" <<< "$LOGS"; then fallo "el log contiene un secreto (${secret:0:6}…)"; else bien "el log no contiene el secreto ${secret:0:6}…"; fi
done
if grep -qE 'X-Amz-(Signature|Credential)' <<< "$LOGS"; then fallo "el log contiene una URL prefirmada"; else bien "el log no contiene URLs prefirmadas"; fi

# Estado final: catálogo bueno otra vez (para la prueba de navegador con --keep).
paso "Restaurando la configuración normal"
restart_app

echo
if [ "$FAILED" -eq 0 ]; then echo "RESULTADO: todo OK ($(( $(date +%s) - T0 )) s)"; else echo "RESULTADO: $FAILED comprobación(es) con FALLO ($(( $(date +%s) - T0 )) s)"; fi
[ "$FAILED" -eq 0 ]
