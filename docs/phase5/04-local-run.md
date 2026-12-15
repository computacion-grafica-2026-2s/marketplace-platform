# Local end-to-end run of the 3D catalog

This guide runs the whole 3D catalog on one machine with real local services: PostgreSQL, MinIO (S3), the backend and its
workers, Mailpit and the frontend. It exists to find integration faults **before** the deployment to Railway, and since task
T13 it reproduces the **Railway architecture**: no disk shared between the backend and its workers (the temporary PDF lives in
the bucket) and a same-origin API proxy (the browser talks only to the frontend). Contract and design:
[model catalog contract](01-model-catalog-contract.md) and [ADR-004](../adr/0004-prebuilt-3d-catalog.md). The deployment
procedure is the [Railway deployment guide](../phase4/02-guia-despliegue-railway.md) (Spanish); this document does not repeat it.

## What runs

`compose/docker-compose.catalog.yml` is an overlay of `compose/docker-compose.yml`. Use both files:

| Service | Role | Host port (variable, default) |
|---|---|---|
| `minio` | S3 API and web console. Bucket CORS is a server setting (see below). | `MINIO_API_PORT` 9000, `MINIO_CONSOLE_PORT` 9001 |
| `minio-init` | One-shot. Creates three buckets (`catalog-local`, `catalog-empty`, `catalog-partial`), the `app-runtime` policy and its key (see "Runtime key policy"). | none |
| `catalog-builder` | One-shot. `catalog-builder build --group all`, `verify`, `upload` against MinIO with the admin key. 57 models. | none |
| `backend`, `quotation-worker`, `email-worker` | Same as the main file, plus the catalog settings, `TEMP_PDF_STORE=s3` and **no volume** (see "No shared disk"). | `BACKEND_HOST_PORT` 8000 (backend only) |
| `frontend` | Next.js. No build argument: the browser uses the page's own origin and the server proxies `/api/v1/*` to `BACKEND_INTERNAL_URL`. | `FRONTEND_HOST_PORT` 3000 |
| `mailpit` | Captures the e-mail. UI and API. | `MAILPIT_UI_PORT` 8025, `MAILPIT_SMTP_PORT` 1025 |
| `mock-cad-worker` | The CAD mock for products without a catalog model (`DRONE_CHASSIS`). | none |
| `postgres` | Database. | `POSTGRES_HOST_PORT` 5432 |

Sibling repositories must sit next to this one: `../marketplace-backend`, `../marketplace-frontend`,
`../marketplace-cad-worker`. The 15 music box STEP files are read from `CATALOG_STEP_DIR`
(default `../../planos/cajas_musicales` relative to `compose/`, that is `<workspace>/planos/cajas_musicales`). They are
mounted read-only and never copied into the repository.

The backend waits for `catalog-builder` to finish successfully before starting. On a first run, generation and upload can take several
minutes; this prevents the API from caching an empty catalog while `catalog/current.json` is not published yet.

## Prerequisites

- Docker with the Compose plugin **2.24.4 or newer** (the overlay uses the `!reset` tag; `scripts/check_compose.sh` fails on older
  versions). About 12 GB of free disk for the images (the builder image is 4.4 GB) and 3 GB of RAM while the catalog is built
  (the builder peaks near 0.9 GB).
- `python3` (standard library only), `curl`, `bash`.
- Optional, for the browser test: Node 20+, the frontend's `node_modules` (for `@playwright/test`) and a Playwright Chromium
  (`node node_modules/@playwright/test/cli.js install chromium` in the frontend folder).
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

Both locations are ignored by Git. All keys in `compose/.env.example` are **local development values only**; never reuse them.
The variables of the Compose files (all have defaults):

| Variable | Default | Meaning |
|---|---|---|
| `POSTGRES_HOST_PORT`, `MAILPIT_UI_PORT`, `MAILPIT_SMTP_PORT`, `BACKEND_HOST_PORT`, `FRONTEND_HOST_PORT`, `MINIO_API_PORT`, `MINIO_CONSOLE_PORT` | 5432, 8025, 1025, 8000, 3000, 9000, 9001 | Host ports (loopback only). See "Running next to another stack" |
| `PROXY_SHARED_SECRET` | `local-dev-proxy-secret-0123456789` | Local development secret of the frontend proxy. The backend and workers get the same value as `TRUSTED_PROXY_SECRET` |
| `TRUSTED_PROXY_SECRET` | the proxy secret | Optional override for the backend side only; set it empty to switch trust off (the e2e script does it to observe that case) |
| `BACKEND_INTERNAL_URL` | `http://backend:8000` | Where the frontend server proxies `/api/v1/*` |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | Browser origin and base of the links in e-mail (`APP_BASE_URL`). MinIO also allows `http://127.0.0.1:<FRONTEND_HOST_PORT>` for local access |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | local values | Admin key. Used only by the builder and by the test preparing the partial bucket |
| `S3_APP_ACCESS_KEY_ID`, `S3_APP_SECRET_ACCESS_KEY` | `app-runtime` and a local value | Runtime key created by `minio-init` (policy below) |
| `S3_ENDPOINT` | `http://minio.localhost:${MINIO_API_PORT}` | Endpoint the backend reads and **signs** with (see below) |
| `S3_BUCKET`, `S3_REGION`, `S3_ADDRESSING_STYLE` | `catalog-local`, `us-east-1`, `auto` | Bucket, region and URL style |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | the runtime key | What backend and workers use |
| `CATALOG_ENABLED` | `true` | Turns the catalog on for backend and workers |
| `CATALOG_REQUIRED_TEMPLATES` | `music-box,exterior-study,interior-study` | Quotations of these templates never fall back to the CAD mock |
| `EMAIL_MAX_ATTACHMENT_BYTES`, `DOWNLOAD_LINK_TTL_MINUTES` | 10485760, 60 | The e2e script lowers them in one short run to force a download link |
| `CATALOG_GIT_SHA` | `0000000` | Seven hexadecimal characters in the catalog version label. The e2e script passes the short git commit |
| `CATALOG_STEP_DIR` | `../../planos/cajas_musicales` | Folder with the 15 STEP files |
| `S3_EMPTY_BUCKET`, `S3_PARTIAL_BUCKET` | `catalog-empty`, `catalog-partial` | Buckets for the failure scenarios |
| `SEED_ADMIN_PASSWORD` | `local-dev-admin-password` | Used only by the `migrate` service: the seed refuses the placeholder and passwords shorter than 12 characters |

`NEXT_PUBLIC_API_BASE_URL` is **gone**: the old build argument made the browser call the backend directly.
`CORS_ALLOWED_ORIGINS` is optional since backend PR #25 (empty by default means no origin is allowed) and the API no longer needs it.
`compose/env/backend.env` may still carry it from older copies of the example: it is harmless.

### Running next to another stack

If the usual host ports are taken (for example by your own `marketplace` project), put the alternatives in `compose/.env` and use another
project name. Example used in task T13:

```bash
cat >> compose/.env <<'EOF'
POSTGRES_HOST_PORT=5532
MAILPIT_UI_PORT=8325
MAILPIT_SMTP_PORT=1325
BACKEND_HOST_PORT=8300
FRONTEND_HOST_PORT=3300
MINIO_API_PORT=9300
MINIO_CONSOLE_PORT=9301
FRONTEND_ORIGIN=http://localhost:3300
EOF
E2E_PROJECT=t13catalog bash scripts/e2e-catalog.sh --no-build --keep
```

`MINIO_API_PORT` is used inside and outside Compose (MinIO listens on it and the presigned URL has the same port on both sides).
The scripts read all ports from `compose/.env`. Never stop or remove containers or volumes of another Compose project.

## No shared disk

The main file mounts the `cad-temp` volume on the backend and both workers (`TEMP_PDF_STORE=directory`, the default). The catalog overlay
sets `TEMP_PDF_STORE=s3`, `TEMP_PDF_S3_PREFIX=tmp/` and removes the volume with the Compose merge tag **`!reset`**:

```yaml
backend:
  volumes: !reset []
```

- `!reset` empties the list that the base file defined. It needs Compose **2.24.4 or newer** (checked here with Compose 5.8.0).
- The alternative, a different named volume at the same container path in the overlay, also works because `volumes` merge by target path
  (the overlay entry replaces the base one), but it leaves three disks that nothing should use.
- `scripts/check_compose.sh` renders both models and `scripts/check_compose_model.py` fails if the catalog model mounts any volume on the three
  services, if they share one, if the store is not `s3`, or if the proxy secrets differ. `scripts/e2e-catalog.sh` also checks the running
  containers (`docker inspect` shows no mounts) and that the old temporary directory is empty.

## Runtime key policy

`minio-init` creates the policy `app-runtime` and a user with only that policy. It is **not** the admin key and **not** MinIO's built-in
`readonly` policy, because the backend and both workers must write the temporary PDF:

| Permission | Resource | Why |
|---|---|---|
| `s3:GetObject` | `<bucket>/catalog/*` | Read the pointer, the manifest and the PDF to copy |
| `s3:GetObject`, `s3:PutObject`, `s3:DeleteObject` | `<bucket>/tmp/*` | Temporary PDF: write, read, copy target, cleanup |
| `s3:ListBucket` with prefix `tmp/*` | `<bucket>` | Exact-key check before a delete, and the hourly sweep |

Verified by the `policy` step: the key reads `catalog/current.json`, writes, reads, lists and deletes under `tmp/`, and gets 403 when it writes
under `catalog/` or outside `tmp/`, deletes a catalog object, or lists `catalog/`; anonymous reads and a made-up key get 403. Railway documents
one credential pair per bucket and no scoped keys, so on Railway the same key can do more (see the deployment guide, section 6.3).

## Run everything

```bash
bash scripts/e2e-catalog.sh              # builds images, runs every step, then `down -v`
bash scripts/e2e-catalog.sh --no-build   # reuse images
bash scripts/e2e-catalog.sh --keep       # leave the stack running (needed by the browser test)
E2E_PROJECT=other bash scripts/e2e-catalog.sh   # another Compose project name (default t13catalog)
```

Long commands may hang a terminal; run them in the background and read the log:
`nohup setsid sh -c 'bash scripts/e2e-catalog.sh --no-build --keep' > /tmp/e2e.log 2>&1 < /dev/null &`.

Each line is `OK`, `FALLO` (failure), `INFO` or `AVISO` (warning). The script exits with 1 if any step fails. The API calls go **through the
frontend proxy** (`FRONTEND_URL/api/v1`), each step with its own client IP in `X-Forwarded-For` (range 198.51.100.0/24), so the registration
quota (5 per hour per IP, in memory) is not exhausted across steps. Steps, in the order they run:

| Step | Checks |
|---|---|
| a (stack) | Stack up: backend `/health` and `/health/ready` through the proxy and direct, the proxy rejects `..` paths, frontend, Mailpit, MinIO. Backend and both workers mount **no volume** and the local temporary directory stays empty |
| b (catalog, policy) | Builder exit code 0; `catalog/current.json`; manifest with 57 models (15 + 36 + 6); size and SHA-256 of a sample of objects; the runtime key policy (above) |
| c, d (quotes) | One quotation for each of `MUSIC_BOX_3D`, `EXTERIOR_TABLE_3D`, `INTERIOR_DESK_3D`, three combinations each, up to `SENT`; the Mailpit message carries the PDF whose SHA-256 equals the manifest, with `/3D` annotation and U3D stream; the body has "Cómo ver el modelo 3D" and the browser link; afterwards `tmp/` of the bucket is empty |
| e (model) | `POST /products/{id}/model`: presigned URLs, GLB downloaded from the host, GLB node names equal `parts`, CORS for the frontend origin and none for another origin, preflight; 404 `MODEL_NOT_AVAILABLE` for a product without model and for a valid combination missing from a manifest (the manifest case ends the quotation `FAILED` with `MODEL_NOT_FOUND`) |
| f (drone) | `DRONE_CHASSIS` follows the CAD mock flow to `SENT`; the mock uploads the PDF to the backend, which stores it in `tmp/`, and the email worker reads it from there; `tmp/` ends empty |
| d (limits, limits-peer) | Per-client limits behind the proxy (below) |
| e (noproxy) | `TRUSTED_PROXY_SECRET` empty in the backend, secret set in the frontend (below) |
| a (large) | `EMAIL_MAX_ATTACHMENT_BYTES=60000`, link lifetime 1 minute: the biggest PDF (280 KB) is not attached; the e-mail has a download link on the **frontend** origin that serves the PDF through the proxy with the manifest SHA-256; `tmp/` holds exactly that object while the link lives and is empty after it expires; the expired link answers 404 |
| g (nocatalog) | `CATALOG_ENABLED=false`: a music box quotation follows the mock flow; `POST /model` answers 404 |
| f (empty) | Catalog on with required templates, bucket without `catalog/current.json` ("Behavior when the catalog is missing or broken") |
| e (partial) | Manifest without one valid combination |
| g (badcreds) | Wrong S3 keys; logs hold no key, no proxy secret and no presigned URL |

The letters in the first column are the names of the steps in task T13 (items a to g of its test list) next to the original T9 names. Steps `limits` and
below recreate only `backend`, `quotation-worker` and `email-worker` with other variables (`restart_app`). The limiter is in memory, so recreating the
backend resets it; the steps are ordered so that no step spends a quota a later one needs.

### Limits behind the proxy

Observed (step `limits`, backend freshly restarted, secret configured on both sides):

- The registration quota is counted **per client**: five registrations with `X-Forwarded-For: 203.0.113.10` succeed and the sixth gets 429 with `Retry-After`,
  while `203.0.113.11` can still register.
- Only the **last** element of `X-Forwarded-For` counts (the frontend forwards that one): `1.2.3.4, 5.6.7.8, 203.0.113.10` still counts as `203.0.113.10`.
- `X-Real-IP` is ignored: a fake one neither frees an exhausted address nor spends the quota of another.
- Without `X-Forwarded-For` (step `limits-peer`) the frontend (Next.js) takes the address of whoever connects to it. From the host that is the Docker gateway,
  the same address the backend sees on a direct connection. All such clients share one quota, whatever `X-Real-IP` they send. On Railway the edge adds the client address.
- **Direct to the backend** (published only on `127.0.0.1` in Compose; on Railway it is the public domain that must be retired): `X-Forwarded-For` without
  the secret, or with a wrong secret, is ignored and every request counts as the connecting address. With the **correct** secret the header is believed, so anyone who
  knows the secret can pick the address that is counted. This is why the guide asks to retire the public domain of the backend.
- `TRUSTED_PROXY_SECRET` empty in the backend while the frontend still sends the secret (step `noproxy`): nothing breaks and nothing is logged,
  but the backend ignores `X-Forwarded-For`, so all clients share the quota of the frontend address. The sixth registration of any client, even from a new
  address, gets 429. The frontend only warns when its **own** secret is missing.

### Browser test

```bash
bash scripts/e2e-catalog.sh --keep
FRONTEND_DIR=../marketplace-frontend FRONTEND_URL=http://localhost:3000 BACKEND_HOST_PORT=8000 node scripts/e2e-browser.mjs   # screenshots in /tmp/T13-shots (SHOTS_DIR)
```

It signs in through the UI and checks the session: the `Set-Cookie` of `POST /api/v1/auth/login` comes from the frontend origin with
`refresh_token`, `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth` and no `Domain`; the browser stores it for the frontend host; after a full page reload
the session continues (`POST /api/v1/auth/refresh` answers 200). Then it opens the music box product, checks that the canvas has rendered pixels and that
the GLB comes from MinIO, changes "Diseño" and "Tamaño" (each change must issue a new `POST /model` and change the picture), opens a `SENT` quotation and
checks its viewer, checks that **no request went to the backend port**, and fails on CORS errors in the console. A 401 on the first `POST /auth/refresh` (no
session yet) is normal and shows once in the console. The browser needs WebGL; the script starts Chromium with SwiftShader, so no GPU is required.
Set `PLAYWRIGHT_BROWSERS_PATH` if the browsers are not in `~/.cache/ms-playwright`.

### Clean up

```bash
docker compose -p t13catalog --project-directory compose -f compose/docker-compose.yml -f compose/docker-compose.catalog.yml down -v --remove-orphans
```

`down -v` removes the volumes of that project only (database, MinIO data, builder output). Images stay; remove them with `docker image rm`
if you need the space (`t13catalog-*`).

## Presigned URL endpoint

The backend signs GLB URLs and the browser on the host opens them as they are. The host name belongs to the SigV4
signature, so it cannot be rewritten afterwards, and the Compose name `minio` does not exist on the host. Decision:

- One endpoint, `S3_ENDPOINT=http://minio.localhost:<MINIO_API_PORT>`, used by everyone.
- Inside Compose, `minio` has the network alias `minio.localhost`, so containers resolve it.
- On the host, `*.localhost` resolves to loopback (RFC 6761; Chromium always, glibc and systemd-resolved usually).
  MinIO publishes the port on `127.0.0.1` and `[::1]` (the host may resolve the name to `::1` first).
- The builder is the exception: it uploads with the admin key straight to `http://minio:<port>`; nothing signs for a browser there.

If your resolver does not handle `*.localhost`, add `127.0.0.1 minio.localhost` to `/etc/hosts`. The alternative (an internal
endpoint to read and a separate public endpoint to sign) needs a new backend setting that does not exist; it is not used. In
Railway the bucket endpoint is public, so a single `S3_ENDPOINT` works.

## CORS of the bucket

The viewer downloads the GLB from the bucket with `fetch`, so the bucket must answer the origin of the frontend.

- **MinIO** has no per-bucket CORS (`PutBucketCors` is not implemented). CORS is the server setting
  `MINIO_API_CORS_ALLOW_ORIGIN`, set here to `FRONTEND_ORIGIN` and the matching `127.0.0.1` origin for local access. Other
  origins remain blocked; the `OPTIONS` preflight answers 204.
- **Railway Buckets**: the [documentation](https://docs.railway.com/storage-buckets/uploading-serving) shows `aws s3api put-bucket-cors`
  against the bucket endpoint (its example allows `PUT` and `POST` for uploads from a browser). Whether it also works for `GET` and `HEAD` and answers
  as expected is **unverified**: this run could not test it. The deployment guide has the command and the pending decision if it fails.
- A fallback that needs no bucket CORS is to proxy the GLB through the backend. It costs service egress and is not implemented.

## Behavior when the catalog is missing or broken

Observed in the T13 run (backend `main` at `563fd1e`, quotation worker with `CATALOG_REQUIRED_TEMPLATES` as in the table above):

| Situation | `POST /products/{id}/model` | Quotation of a music box |
|---|---|---|
| `CATALOG_ENABLED=false` (and no required templates) | 404 `MODEL_NOT_AVAILABLE` | Mock CAD worker flow, `SENT` |
| Bucket without `catalog/current.json`, required templates set | 404 `MODEL_NOT_AVAILABLE` | `FAILED`, reason `CATALOG_NOT_PUBLISHED`, in about 2 s; no job reaches the mock worker and no e-mail is sent |
| Manifest without the requested valid combination | 404 `MODEL_NOT_AVAILABLE` | `FAILED`, reason `MODEL_NOT_FOUND` |
| Wrong S3 keys | 503 `MODEL_SERVICE_UNAVAILABLE` | `FAILED`, reason `CATALOG_ACCESS_DENIED`, in about 2 s (no retries) |

With `CATALOG_REQUIRED_TEMPLATES` empty (the default of the backend) an empty bucket still degrades silently to the mock PDF (T9 observation); that is why
the Compose overlay and the Railway guide set it. Watch the `catalog has no current.json` warning if you leave it empty.

## What this run does not cover (Railway)

- **Real CORS.** MinIO is configured by an environment variable; Railway uses the S3 API (see above).
- **Real keys and key scope.** The scoped key here is MinIO's; Railway documents one pair per bucket.
- **URL style.** MinIO answers path-style (`host/bucket/key`), which is what botocore builds for a custom endpoint with `auto`. Railway
  documents virtual-hosted style for new buckets and path style for older ones. Set `S3_ADDRESSING_STYLE` as the guide says.
- **TLS and a public domain.** Everything here is plain HTTP on loopback. Mixed content, HSTS, certificates, `Secure` cookies and the Railway edge
  (which is what writes the client address into `X-Forwarded-For`) are untested. The proxy trusts the last `X-Forwarded-For` element only behind that edge.
- **Private network.** Compose uses the default IPv4 bridge; Railway's private network (`*.railway.internal`) is untested.
- **Latency and size.** Loopback hides transfer time of GLB files up to 1 MB and PDFs up to 280 KB, and the cold start of the free plan.
- **Plan Free limits.** Memory of the real services, SMTP blocked by Railway (production uses Brevo, not Mailpit), the Brevo IP block and Brevo's attachment
  limit are not exercised. Local PDFs are 54 to 280 KB.
- **No lifecycle rule.** Railway buckets do not support lifecycle configuration, so the extra expiry rule of `tmp/` that the backend README suggests cannot be applied; only the backend cleanup and sweep remove temporary PDFs.
- **Real Acrobat.** The test checks the `/3D` annotation and the U3D stream bytes, not that Acrobat opens the model (task T8).

## Railway

Use the [deployment guide](../phase4/02-guia-despliegue-railway.md). It has the service table, the exact variables per service, the Brevo, database,
bucket and catalog steps, the order of operations and the checklist after the deployment. Two points of this run that it relies on:

- The frontend needs `BACKEND_INTERNAL_URL` and `PROXY_SHARED_SECRET` and **must not** have `NEXT_PUBLIC_API_BASE_URL` pointing at the backend.
- The backend, `quotation-worker` and `email-worker` need `TEMP_PDF_STORE=s3` and a bucket key that can write `tmp/`; with a key that cannot, every
  quotation fails with `TEMP_PDF_ACCESS_DENIED`.
