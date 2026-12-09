# Local end-to-end run of the 3D catalog

This guide runs the whole 3D catalog on one machine with real local services: PostgreSQL, MinIO (S3), the backend and its
workers, Mailpit and the frontend. It exists to find integration faults **before** the first deployment to Railway. Contract
and design: [model catalog contract](01-model-catalog-contract.md) and [ADR-004](../adr/0004-prebuilt-3d-catalog.md).

## What runs

`compose/docker-compose.catalog.yml` is an overlay of `compose/docker-compose.yml`. Use both files:

| Service | Role | Host port |
|---|---|---|
| `minio` | S3 API and web console. Bucket CORS is a server setting (see below). | `9000` (API), `9001` (console) |
| `minio-init` | One-shot. Creates three buckets (`catalog-local`, `catalog-empty`, `catalog-partial`) and a read-only key for the backend. | none |
| `catalog-builder` | One-shot. `catalog-builder build --group all`, `verify`, `upload` against MinIO. 69 models. | none |
| `backend`, `quotation-worker`, `email-worker` | Same as the main file, plus the `CATALOG_ENABLED` and `S3_*` settings. | `8000` |
| `frontend` | Next.js, built with `NEXT_PUBLIC_API_BASE_URL` as a build argument. | `3000` |
| `mailpit` | Captures the e-mail. UI and API on `8025`. | `8025`, `1025` |
| `mock-cad-worker` | The CAD mock for products without a catalog model (`DRONE_CHASSIS`). | none |

Sibling repositories must sit next to this one: `../marketplace-backend`, `../marketplace-frontend`,
`../marketplace-cad-worker`. The 15 music box STEP files are read from `CATALOG_STEP_DIR`
(default `../../planos/cajas_musicales` relative to `compose/`, that is `<workspace>/planos/cajas_musicales`). They are
mounted read-only and never copied into the repository.

## Prerequisites

- Docker with the Compose plugin. About 12 GB of free disk for the images (the builder image is 4.4 GB) and 3 GB of RAM
  while the catalog is built (the builder peaks near 0.9 GB).
- `python3` (standard library only), `curl`, `bash`.
- Optional, for the browser test: Node 20+, the frontend's `node_modules` (for `@playwright/test`) and a Playwright Chromium.
- The host must resolve `minio.localhost` (see "Presigned URL endpoint").
- If `docker buildx` is missing, Compose falls back to the classic builder; set `COMPOSE_BAKE=false`
  (the script does). The classic builder builds every stage of the builder Dockerfile, including `test`.

## Set up the configuration files

```bash
cp compose/.env.example compose/.env
mkdir -p compose/env
for f in env-examples/*.env.example; do cp "$f" "compose/env/$(basename "$f" .example)"; done
# optional: CATALOG_STEP_DIR=/absolute/path/to/planos/cajas_musicales in compose/.env
```

Both locations are ignored by Git. The MinIO keys in `compose/.env.example` are **local development values only**; never
reuse them. The variables of the catalog overlay (all have defaults):

| Variable | Default | Meaning |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | API URL inlined into the frontend bundle at **build time** |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | The only origin MinIO allows for CORS |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | local values | Admin key. Used only by the builder and by the test preparing the partial bucket |
| `S3_READER_ACCESS_KEY_ID`, `S3_READER_SECRET_ACCESS_KEY` | local values | Read-only key created by `minio-init` |
| `S3_ENDPOINT` | `http://minio.localhost:9000` | Endpoint the backend reads and **signs** with (see below) |
| `S3_BUCKET`, `S3_REGION` | `catalog-local`, `us-east-1` | Bucket and region |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | the read-only key | What backend and workers use |
| `CATALOG_ENABLED` | `true` | Turns the catalog on for backend and workers |
| `CATALOG_GIT_SHA` | `0000000` | Seven hexadecimal characters in the catalog version label. The e2e script passes the short git commit |
| `CATALOG_STEP_DIR` | `../../planos/cajas_musicales` | Folder with the 15 STEP files |
| `S3_EMPTY_BUCKET`, `S3_PARTIAL_BUCKET` | `catalog-empty`, `catalog-partial` | Buckets for the failure scenarios |

## Run everything

```bash
bash scripts/e2e-catalog.sh              # builds images, runs steps (a) to (i), then `down -v`
bash scripts/e2e-catalog.sh --no-build   # reuse images
bash scripts/e2e-catalog.sh --keep       # leave the stack running (needed by the browser test)
E2E_PROJECT=other bash scripts/e2e-catalog.sh   # another Compose project name (default t9catalog)
```

Long commands may hang a terminal; run them in the background and read the log:
`nohup setsid sh -c 'bash scripts/e2e-catalog.sh --no-build' > /tmp/e2e.log 2>&1 < /dev/null &`.

Each line is `OK`, `FALLO` (failure), `INFO` or `AVISO` (warning). The script exits with 1 if any check fails. The steps:

| Step | Checks |
|---|---|
| a | Stack up: backend `/health` and `/health/ready`, frontend, Mailpit, MinIO from the host |
| b | Builder exit code 0; `catalog/current.json` in MinIO; manifest with 69 models (15 + 36 + 18); size and SHA-256 of a sample of objects |
| c, d | One quotation for each of `MUSIC_BOX_3D`, `EXTERIOR_TABLE_3D`, `INTERIOR_DESK_3D`, three combinations each, up to `SENT`; the Mailpit message carries the PDF whose SHA-256 equals the manifest, with `/3D` annotation and U3D stream; the body has "Cómo ver el modelo 3D" and the browser link |
| e | `POST /products/{id}/model`: presigned URLs, GLB downloaded from the host, GLB node names equal `parts`, CORS for the frontend origin and none for another origin, preflight; 404 `MODEL_NOT_AVAILABLE` for a product without model and for a valid combination missing from a manifest |
| f | `DRONE_CHASSIS` follows the CAD mock flow to `SENT` |
| g | `CATALOG_ENABLED=false`: a music box quotation follows the mock flow; `POST /model` answers 404 |
| h | Catalog on, bucket without `catalog/current.json` (see "Behavior when the catalog is missing or broken") |
| i | Wrong S3 keys: `POST /model` answers 503, the quotation ends `FAILED`, and logs hold no key and no presigned URL |

Steps g, h, e (partial bucket) and i recreate only `backend`, `quotation-worker` and `email-worker` with other variables.

### Browser test

```bash
bash scripts/e2e-catalog.sh --keep
FRONTEND_DIR=../marketplace-frontend node scripts/e2e-browser.mjs   # screenshots in /tmp/T9-shots (SHOTS_DIR)
```

It signs in through the UI, opens the music box product, checks that the canvas has rendered pixels and that the GLB comes
from MinIO, changes "Diseño" and "Tamaño" (each change must issue a new `POST /model` and change the picture), opens a
`SENT` quotation and checks its viewer, and fails on CORS errors in the console. The browser needs WebGL; the script starts
Chromium with SwiftShader, so no GPU is required. Set `PLAYWRIGHT_BROWSERS_PATH` if the browsers are not in `~/.cache/ms-playwright`.

### Clean up

```bash
docker compose -p t9catalog --project-directory compose -f compose/docker-compose.yml -f compose/docker-compose.catalog.yml down -v --remove-orphans
```

`down -v` removes the volumes (database, MinIO data, builder output). Images stay; remove them with `docker image rm`
if you need the space (`t9catalog-*`).

## Presigned URL endpoint

The backend signs GLB URLs and the browser on the host opens them as they are. The host name belongs to the SigV4
signature, so it cannot be rewritten afterwards, and the Compose name `minio` does not exist on the host. Decision:

- One endpoint, `S3_ENDPOINT=http://minio.localhost:9000`, used by everyone.
- Inside Compose, `minio` has the network alias `minio.localhost`, so containers resolve it.
- On the host, `*.localhost` resolves to loopback (RFC 6761; Chromium always, glibc and systemd-resolved usually).
  MinIO publishes port 9000 on `127.0.0.1` and `[::1]` (the host may resolve the name to `::1` first).
- The builder is the exception: it uploads with the admin key straight to `http://minio:9000`; nothing signs for a browser there.

If your resolver does not handle `*.localhost`, add `127.0.0.1 minio.localhost` to `/etc/hosts`. The alternative (an internal
endpoint to read and a separate public endpoint to sign) needs a new backend setting that does not exist; it is not used. In
Railway the bucket endpoint is public, so a single `S3_ENDPOINT` works.

## CORS of the bucket

The viewer downloads the GLB from the bucket with `fetch`, so the bucket must answer the origin of the frontend.

- **MinIO** has no per-bucket CORS (`PutBucketCors` is not implemented). CORS is the server setting
  `MINIO_API_CORS_ALLOW_ORIGIN`, set here to `FRONTEND_ORIGIN`. Verified: `Access-Control-Allow-Origin` is returned for that
  origin only, and the `OPTIONS` preflight answers 204.
- **Railway Buckets**: the [documentation](https://docs.railway.com/storage-buckets) lists presigned URLs and does not
  mention CORS. Whether a rule can be set (for example with `PutBucketCors` against the S3 API) is **unverified**. See the checklist.
- A fallback that needs no bucket CORS is to proxy the GLB through the backend. It costs service egress and is not implemented.

## Behavior when the catalog is missing or broken

Observed in this run (backend `main` at `881097d`):

| Situation | `POST /products/{id}/model` | Quotation of a music box |
|---|---|---|
| `CATALOG_ENABLED=false` | 404 `MODEL_NOT_AVAILABLE` | Mock CAD worker flow, `SENT` |
| Bucket without `catalog/current.json` | 404 `MODEL_NOT_AVAILABLE` | Treated as an empty catalog: mock CAD worker flow, `SENT` (the PDF has no catalog model; a warning is logged) |
| Manifest without the requested valid combination | 404 `MODEL_NOT_AVAILABLE` | `FAILED`, reason `MODEL_NOT_FOUND` |
| Wrong S3 keys | 503 `MODEL_SERVICE_UNAVAILABLE` | `FAILED` after about 100 s, reason `CALCULATION_FAILED` (the specific `CATALOG_ACCESS_DENIED` is lost, see findings) |

An empty bucket silently degrades to the mock PDF. In production this means a mistyped bucket name or a missing upload
would send customers a PDF without the 3D model and no error. Watch the `catalog has no current.json` warning.

## What this run does not cover (Railway)

- **Real CORS.** MinIO is configured by an environment variable; Railway may offer nothing equivalent.
- **Real keys and key scope.** The read-only policy here is MinIO's built-in `readonly`; Railway's per-key permissions are unknown.
- **URL style.** MinIO answers path-style (`host/bucket/key`), which is what botocore builds for a custom endpoint. Railway
  documents virtual-hosted style (`bucket.host/key`) and path style only for older buckets. The backend does not set an
  addressing style.
- **TLS and a public domain.** Everything here is plain HTTP on loopback. Mixed content, HSTS and certificates are untested.
- **Latency and size.** Loopback hides transfer time of GLB files up to 1 MB and PDFs up to 280 KB, and the cold start of the free plan.
- **Plan Free limits.** Memory of the real services, SMTP blocked by Railway (production uses Brevo, not Mailpit), and
  Brevo's attachment limit are not exercised. Local PDFs are 54 to 273 KB.
- **Real Acrobat.** The test checks the `/3D` annotation and the U3D stream bytes, not that Acrobat opens the model (task T8).
- **Rate limits.** Registration is limited to 5 per hour per IP (fixed in code, in memory): the scripts register one user per step.

## First Railway run: checklist

Variables per service (names are fixed for all services, see the [contract](01-model-catalog-contract.md)):

1. **Bucket**: create it, note the *Credentials* tab values (`ENDPOINT`, `BUCKET`, `ACCESS_KEY_ID`, `SECRET_ACCESS_KEY`, `REGION`
   which is `auto`). The bucket name carries a hash suffix: use `BUCKET`, not the display name.
2. **Backend, quotation worker, email worker**: `CATALOG_ENABLED=true`, `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`,
   `S3_SECRET_ACCESS_KEY`, `S3_REGION`. Prefer a read-only key if Railway can issue one; otherwise record that the backend holds a write key.
   Optional: `CATALOG_MANIFEST_TTL_SECONDS` (60), `CATALOG_URL_TTL_SECONDS` (900).
3. **CI (catalog builder)**: the same five `S3_*` secrets with a write key, plus `CATALOG_GIT_SHA` derived from the commit (seven hex characters).
4. **Backend**: `CORS_ALLOWED_ORIGINS` and `APP_BASE_URL` equal to the real frontend origin; `API_PUBLIC_URL` if used.
5. **Frontend**: `NEXT_PUBLIC_API_BASE_URL` is a build argument, set it before the build.

Checks, in order, from your own machine (do not paste keys into tickets or logs):

1. Presigned GET with the backend key on a known object: `403` means a wrong key or region; a connection or `NoSuchBucket`
   error means a wrong endpoint or bucket. With the AWS CLI: `aws s3 presign s3://$BUCKET/catalog/current.json --endpoint-url $ENDPOINT`.
2. **Addressing style.** `POST /products/{id}/model` must return URLs that download. If the URL is `https://ENDPOINT/BUCKET/key`
   and the download fails, the backend needs a virtual-hosted setting (see findings). Inspect only the host and path of the URL.
3. **Upload** with the builder (write key): `catalog-builder upload`, then `catalog/current.json` and the manifest must be readable.
4. **CORS.** `curl -i -H 'Origin: https://<frontend>' '<presigned GLB url>'` must return `Access-Control-Allow-Origin`. Also send
   `-X OPTIONS -H 'Access-Control-Request-Method: GET'`. Repeat with another origin: it must not be allowed. If Railway cannot
   configure CORS, decide on the proxy fallback before going live.
5. **Browser.** Open a music box product with DevTools: the GLB request goes to the bucket host, with no CORS error.
6. **E-mail.** One quotation per product with a model; the PDF attached by Brevo must be below 3.5 MB and have the 3D annotation.
7. **Failure behavior.** Confirm that `catalog/current.json` exists before enabling the catalog (an empty bucket silently falls back to the mock flow).
8. **URL lifetime.** Check that presigned URLs live as long as `CATALOG_URL_TTL_SECONDS` and that Railway accepts the maximum you set.
