# Guía de despliegue en Railway

Guía para que el equipo despliegue la plataforma en el panel de Railway con la arquitectura que quedó después de T10 (PDF temporal en el
bucket), T11a (proxy de mismo origen en el frontend) y T11b (IP del cliente detrás del proxy). Se probó de punta a punta en Docker Compose
(MinIO en lugar del bucket de Railway, Mailpit en lugar de Brevo): ver [`docs/phase5/04-local-run.md`](../phase5/04-local-run.md). **No** se
ejecutó nada en Railway. Todo lo que dependa del panel o del comportamiento real de Railway, Brevo o el bucket queda marcado como *sin verificar*.

Decisiones relacionadas: [ADR-003](../adr/0003-brevo-http-api-in-production.md) (Brevo por HTTP) y
[ADR-004](../adr/0004-prebuilt-3d-catalog.md) (catálogo 3D precalculado en un bucket).

Convenciones de esta guía:

- Los valores marcados `EJEMPLO` son de muestra: cámbialos. `<entre-ángulos>` es un dato que debes sustituir.
- Columna **Tipo** de las tablas de variables: **S** secreto (no lo pegues en chats, tickets ni logs), **C** compartida entre servicios (conviene una
  variable compartida del proyecto o una referencia, para que no diverja), **B** de compilación (se lee al construir la imagen), **R** de ejecución.
- Los nombres de menús de Railway que aparecen abajo son los que conocemos de su documentación. Si no ves uno, busca el equivalente y anota el
  nombre real aquí.
- Los nombres de los servicios en los ejemplos son `backend`, `quotation-worker`, `email-worker`, `mock-cad-worker`, `frontend` y `Postgres`.
  Si usas otros, cambia también las referencias (`${{backend.…}}`) y la URL privada.

## 1. Arquitectura

### 1.1 De Compose a Railway

| Servicio de Compose | Servicio de Railway | Notas |
|---|---|---|
| `postgres` | `Postgres` (base de datos de Railway) | Usa el único volumen del plan Free. Variables `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`. |
| `migrate` | *pre-deploy command* del servicio `backend` | `alembic upgrade head && python -m scripts.seed`. No es un servicio aparte. |
| `backend` | `backend` | Repo `marketplace-backend`, `Dockerfile` de la raíz. Escucha en el puerto 8000. |
| `quotation-worker` | `quotation-worker` | Mismo repo e imagen que `backend`, con otro comando de arranque. |
| `email-worker` | `email-worker` | Mismo repo e imagen que `backend`, con otro comando de arranque. |
| `mock-cad-worker` | `mock-cad-worker` | Repo `marketplace-cad-worker`, `Dockerfile` de la raíz. Solo para productos sin modelo (dron). |
| `frontend` | `frontend` | Repo `marketplace-frontend`, `Dockerfile` de la raíz. Escucha en el puerto 3000. Es el **único** servicio con dominio público. |
| `mailpit` | no existe | Brevo por HTTPS (`EMAIL_PROVIDER=brevo`). |
| `minio`, `minio-init` | Bucket de Railway | Pestaña *Credentials* del bucket. |
| `catalog-builder` | Workflow `catalog.yml` en GitHub Actions | Repo `marketplace-cad-worker`. Sube el catálogo al bucket. |
| volumen `cad-temp` | no existe | El PDF temporal va a `tmp/` del bucket (`TEMP_PDF_STORE=s3`). |

```text
navegador ──https──> frontend (Next.js) ──red privada──> backend ──> Postgres
                          │                                 │  └──> bucket (tmp/ y catalog/)
                          │ (solo origen del frontend)      ├── quotation-worker ──> Postgres, bucket
                          └── cookie de sesión en este host ├── email-worker ──> Postgres, bucket, Brevo (HTTPS)
navegador ──https──> bucket (URL prefirmada del GLB, CORS) └── mock-cad-worker ──red privada──> backend
```

### 1.2 Lo que Railway no permite (o no ofrece en el plan Free)

| Límite | Consecuencia en este proyecto |
|---|---|
| **SMTP saliente bloqueado** (puertos 25, 465, 587) | El correo sale por la API HTTPS de Brevo. En Railway no se usa SMTP ni Mailpit. |
| **No se comparte un disco entre servicios** | Backend, worker de cotización y worker de correo no pueden compartir `cad-temp`. El PDF temporal vive en el bucket. |
| **Un solo volumen por proyecto en el plan Free** | Ya lo usa Postgres. Ningún otro servicio puede tener volumen. |
| **El bucket solo es accesible por red pública** (documentación de Railway) | El tráfico de los servicios al bucket cuenta como *egress* del servicio. El volumen esperado es pequeño (PDF de 50 a 280 KB por cotización). |
| **Configuración de ciclo de vida del bucket: no soportada** (documentación de Railway) | No se puede aplicar una regla que borre `tmp/` por antigüedad. El único respaldo es el barrido del backend (sección 6.4). |
| **Claves del bucket con permisos acotados: no documentadas** | Se asume una sola clave de lectura y escritura. Sección 6.3. |
| **Dominios `*.up.railway.app` son sitios distintos entre sí** (sufijo público) | La cookie de sesión del backend no viaja desde el frontend. Por eso el navegador habla solo con el frontend, que reenvía `/api/v1/*`. |

## 2. Servicios que hay que crear

| Servicio | Repo | Comando de arranque (*Custom Start Command*) | *Pre-deploy command* | Puerto | Dominio público |
|---|---|---|---|---|---|
| `backend` | `marketplace-backend` | vacío: usa el `CMD` del Dockerfile (`uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --no-access-log`) | `sh -c 'alembic upgrade head && python -m scripts.seed'` | 8000 (fijo en el Dockerfile) | **No** (se retira, sección 9) |
| `quotation-worker` | `marketplace-backend` | `python -m app.workers.quotation_worker` | vacío | ninguno | No |
| `email-worker` | `marketplace-backend` | `python -m app.workers.email_worker` | vacío | ninguno | No |
| `mock-cad-worker` | `marketplace-cad-worker` | vacío: `CMD ["python", "-m", "mock_worker"]` | vacío | ninguno | No |
| `frontend` | `marketplace-frontend` | vacío: `CMD ["node", "server.js"]` | vacío | 3000 | **Sí** |

Dónde está cada opción en el panel (nombres según la documentación de Railway, *sin verificar* en vuestro panel): en el servicio, pestaña
*Settings*, sección *Deploy* (*Custom Start Command* y *Pre-deploy Command*) y sección *Networking* (*Public Networking* y nombre de red privada).

Por qué el *pre-deploy* va **solo en el backend**:

- Migración y seed deben ejecutarse una vez por despliegue, antes de que arranque el código nuevo. Si lo ejecutaran también los dos workers, tres
  procesos correrían `alembic upgrade head` y el seed a la vez contra la misma base. El seed es idempotente por diseño, pero no hay razón para correrlo en paralelo.
- Los workers no necesitan esperar a nada: el esquema ya lo dejó el backend. Si un worker arranca antes de que termine el despliegue del backend,
  su primera consulta puede fallar y el trabajo se reintenta (el worker reintenta con espera). Para evitarlo, despliega el backend primero (sección 8).
- Se envuelve en `sh -c '…'` porque no sabemos si Railway ejecuta el comando con un intérprete que entienda `&&` (*sin verificar*). Con `sh -c` funciona en ambos casos.

Los cuatro servicios de Python escuchan o consultan por la **red privada**. Si el frontend responde `502 UPSTREAM_UNAVAILABLE` con `BACKEND_INTERNAL_URL`
bien escrita, revisa la sección 10: Railway documenta que la red privada de algunos entornos es solo IPv6 y `uvicorn --host 0.0.0.0` solo escucha IPv4
(*sin verificar*; la solución sería arrancar el backend con `--host ::`).

## 3. Variables por servicio

### 3.1 Referencias de Railway que se usan

| Para | Referencia | Notas |
|---|---|---|
| Usuario, clave, host, puerto y base de Postgres | `${{Postgres.PGUSER}}`, `${{Postgres.PGPASSWORD}}`, `${{Postgres.PGHOST}}`, `${{Postgres.PGPORT}}`, `${{Postgres.PGDATABASE}}` | Se arma `DATABASE_URL`: el backend exige el prefijo `postgresql+psycopg://`, y la variable `DATABASE_URL` que ya publica Railway tiene otro prefijo (`postgresql://`), así que **no** sirve tal cual. |
| Bucket | `${{Bucket.ENDPOINT}}`, `${{Bucket.BUCKET}}`, `${{Bucket.ACCESS_KEY_ID}}`, `${{Bucket.SECRET_ACCESS_KEY}}`, `${{Bucket.REGION}}` | `Bucket` es el nombre que le des al servicio del bucket en el lienzo. Usa `BUCKET` (nombre S3 real, con sufijo), **no** `RAILWAY_BUCKET_NAME`. |
| Dominio público del frontend | `${{frontend.RAILWAY_PUBLIC_DOMAIN}}` | Solo el host, sin `https://`. |
| Variables compartidas del proyecto | `${{shared.NOMBRE}}` | Se definen en la configuración del proyecto (*Shared Variables*) y se referencian desde cada servicio (*sin verificar* el nombre exacto del menú). |

`DATABASE_URL` (en `backend`, `quotation-worker` y `email-worker`; **S**):

```text
postgresql+psycopg://${{Postgres.PGUSER}}:${{Postgres.PGPASSWORD}}@${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/${{Postgres.PGDATABASE}}
```

### 3.2 Variables compartidas del proyecto (créalas una vez)

| Nombre | Valor | Tipo | Quién la usa |
|---|---|---|---|
| `APP_SECRET_KEY` | cadena aleatoria de 32 caracteres o más. Genera una con `openssl rand -base64 36`. **Si ya existe una en producción, conserva la actual**: cambiarla invalida las sesiones y los enlaces de descarga ya enviados | S, C | `backend`, `quotation-worker`, `email-worker` (firma los enlaces de descarga que firma el worker de correo y verifica el backend) |
| `CAD_WORKER_API_KEY` | cadena aleatoria de 32 caracteres o más | S, C | `backend`, `quotation-worker`, `email-worker` y `mock-cad-worker` (debe ser idéntica) |
| `PROXY_SECRET` | **nueva**. Cadena aleatoria de 32 caracteres o más (`openssl rand -hex 32`). Mínimo 16 en `development`, 32 en `production` | S, C | `backend` como `TRUSTED_PROXY_SECRET` y `frontend` como `PROXY_SHARED_SECRET` |

### 3.3 Backend, worker de cotización y worker de correo

Los tres usan la misma imagen y la misma clase de configuración: **los tres validan todas las variables al arrancar**. Por eso casi todas se repiten.
`✔` = obligatoria en ese servicio, `–` = no hace falta.

| Variable | Valor | Tipo | `backend` | `quotation-worker` | `email-worker` | Notas |
|---|---|---|---|---|---|---|
| `APP_ENV` | `development` (hoy) | R | ✔ | ✔ | ✔ | Ver sección 3.6 |
| `APP_SECRET_KEY` | `${{shared.APP_SECRET_KEY}}` | S, C | ✔ | ✔ | ✔ | |
| `APP_BASE_URL` | `https://${{frontend.RAILWAY_PUBLIC_DOMAIN}}` | R | ✔ | ✔ | ✔ | Origen del frontend. Base de los enlaces del correo (visor, confirmación y descarga) |
| `API_PUBLIC_URL` | **vacía** (no la definas) | R | ✔ | ✔ | ✔ | Vacía, el enlace de descarga usa `APP_BASE_URL` y pasa por el proxy del frontend. Así se puede retirar el dominio público del backend |
| `CORS_ALLOWED_ORIGINS` | no la definas | R | – | – | – | Opcional desde el PR #25 del backend (vacía por defecto = ningún origen). La API ya no necesita CORS porque el navegador habla solo con el frontend. No sustituye al CORS del bucket (sección 6.2) |
| `DATABASE_URL` | ver 3.1 | S | ✔ | ✔ | ✔ | |
| `EMAIL_PROVIDER` | `brevo` | R | ✔ | ✔ | ✔ | |
| `EMAIL_API_KEY` | clave API de Brevo | S | ✔ | ✔ | ✔ | Los tres la validan al arrancar aunque solo el worker de correo envía |
| `EMAIL_FROM` | `Marketplace <remitente-verificado@tu-dominio>` EJEMPLO | R | ✔ | ✔ | ✔ | Debe ser exactamente un remitente verificado en Brevo (sección 4) |
| `EMAIL_MAX_ATTACHMENT_BYTES` | no la definas (con Brevo el tope efectivo es 3 500 000) | R | – | – | opcional | |
| `CAD_WORKER_ENABLED` | `true` | R | ✔ | ✔ | ✔ | |
| `CAD_WORKER_API_KEY` | `${{shared.CAD_WORKER_API_KEY}}` | S, C | ✔ | ✔ | ✔ | |
| `INTERNAL_API_ENABLED` | `true` | R | ✔ | – | – | El worker CAD mock llama a `/api/v1/internal/cad/*` por la red privada |
| `TEMP_PDF_STORE` | `s3` | R | ✔ | ✔ | ✔ | Sin disco compartido. Requiere los cinco `S3_*` |
| `TEMP_PDF_S3_PREFIX` | `tmp/` | R | ✔ | ✔ | ✔ | Debe terminar en `/` y no estar dentro de `catalog/` |
| `S3_ENDPOINT` | `${{Bucket.ENDPOINT}}` | R | ✔ | ✔ | ✔ | |
| `S3_BUCKET` | `${{Bucket.BUCKET}}` | R | ✔ | ✔ | ✔ | |
| `S3_ACCESS_KEY_ID` | `${{Bucket.ACCESS_KEY_ID}}` | S | ✔ | ✔ | ✔ | |
| `S3_SECRET_ACCESS_KEY` | `${{Bucket.SECRET_ACCESS_KEY}}` | S | ✔ | ✔ | ✔ | |
| `S3_REGION` | `${{Bucket.REGION}}` (`auto`) | R | ✔ | ✔ | ✔ | |
| `S3_ADDRESSING_STYLE` | `auto` (ver 6.5) | R | ✔ | ✔ | ✔ | `auto`, `virtual` o `path` |
| `CATALOG_ENABLED` | `false` al principio; `true` en el paso 11 del orden de operaciones | R | ✔ | ✔ | ✔ | Los tres con el mismo valor |
| `CATALOG_REQUIRED_TEMPLATES` | vacía al principio; `music-box,exterior-study,interior-study` junto con `CATALOG_ENABLED=true` | R | ✔ | ✔ | ✔ | Con el catálogo activo, un bucket sin `catalog/current.json` hace fallar la cotización (`CATALOG_NOT_PUBLISHED`) en lugar de usar el worker mock |
| `CATALOG_MANIFEST_TTL_SECONDS` | no la definas (60) | R | opcional | opcional | opcional | |
| `CATALOG_URL_TTL_SECONDS` | no la definas (900) | R | opcional | – | – | Vida de las URL prefirmadas del GLB |
| `TRUSTED_PROXY_SECRET` | `${{shared.PROXY_SECRET}}` | S, C | ✔ | – | – | Solo el backend atiende HTTP. En Compose se pasa a los tres por simplicidad |
| `DOWNLOAD_LINK_TTL_MINUTES` | no la definas (60) | R | – | – | opcional | Vida del enlace cuando el PDF no cabe como adjunto |
| `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | solo si quieres un administrador de ejemplo; la clave necesita 12 caracteres o más | S | opcional | – | – | El seed solo crea el administrador en `development` y `test` |

Las demás variables (`QUOTATION_VALIDITY_DAYS`, `WORKING_DAYS`, `CONFIRMATION_*`, `QUOTATION_RATE_LIMIT_PER_HOUR`, …) tienen valor por defecto y no hace falta definirlas.
`CAD_TEMP_DIRECTORY` y el volumen `cad-temp` **no se usan** con `TEMP_PDF_STORE=s3`: no montes nada.

### 3.4 Worker CAD mock

| Variable | Valor | Tipo | Notas |
|---|---|---|---|
| `BACKEND_INTERNAL_URL` | `http://backend.railway.internal:8000/api/v1/internal/cad` | R | **Mismo nombre, otro significado** que la del frontend: aquí incluye la ruta `/api/v1/internal/cad`. Una por servicio, no la compartas |
| `CAD_WORKER_API_KEY` | `${{shared.CAD_WORKER_API_KEY}}` | S, C | Igual que la del backend |
| `CAD_WORKER_ID` | `mock-railway-1` EJEMPLO | R | |
| `WORKER_MODE` | `mock` | R | Es el único modo admitido |
| `MOCK_TEMPLATE_ALLOWLIST` | `interior-study,exterior-study,music-box,drone-chassis` | R | Con el catálogo activo y `CATALOG_REQUIRED_TEMPLATES` solo llega `drone-chassis`; antes de activarlo llegan las cuatro |
| `MOCK_CAD_DELAY_SECONDS`, `POLL_INTERVAL_SECONDS` | `2`, `3` | R | Opcionales |

### 3.5 Frontend

| Variable | Valor | Tipo | Notas |
|---|---|---|---|
| `BACKEND_INTERNAL_URL` | `http://backend.railway.internal:8000` | R | Origen del backend por la red privada: `http://<servicio-backend>.railway.internal:<puerto>`. Sin ruta. Si falta, todo `/api/v1/*` responde `502 UPSTREAM_NOT_CONFIGURED` |
| `PROXY_SHARED_SECRET` | `${{shared.PROXY_SECRET}}` | S, C | Idéntica a `TRUSTED_PROXY_SECRET` del backend. Si falta, el límite por IP del backend se vuelve global (sección 10) |
| `PROXY_MAX_BODY_BYTES` | no la definas (2 MB) | R | Opcional |
| `NEXT_PUBLIC_API_BASE_URL` | **bórrala** | B | Era la URL pública del backend. Railway la pasa como argumento de compilación al `Dockerfile` y se incrusta en el JavaScript del navegador: si se queda, el navegador seguirá llamando al backend directamente y la sesión se perderá al recargar. Tras borrarla hay que volver a **construir** el frontend (un reinicio no basta) |

### 3.6 `APP_ENV`: por qué se queda en `development` por ahora

Hoy el despliegue usa `APP_ENV=development`. Se mantiene por una razón concreta: el seed solo crea los **productos, materiales, tarifas y operaciones de
ejemplo** cuando `APP_ENV` es `development` o `test`. En `staging` o `production` el seed solo carga datos de referencia y la tienda quedaría sin
productos que cotizar. Mientras los datos del negocio sean los de ejemplo (ver [`00-assumptions.md`](../00-assumptions.md)), `development` es lo que hace funcionar la demostración.

Qué cambia al pasar a `production` (según el código del backend):

- `APP_SECRET_KEY`, `CAD_WORKER_API_KEY` y `TRUSTED_PROXY_SECRET` deben tener **32 caracteres o más** y no ser el valor de ejemplo; si no, el servicio no arranca.
- La cookie de sesión lleva el atributo `Secure`. Hoy, con `development`, la cookie **no** lo lleva aunque el sitio sea HTTPS (aceptable para la demostración, no para producción).
- El seed deja de crear el administrador y los datos de ejemplo. Los productos tendrían que cargarse con otro procedimiento que hoy no existe.

Pasar a `production` es una decisión pendiente para cuando haya un procedimiento de carga de datos reales.

## 4. Brevo (correo)

Brevo es el proveedor de correo de Railway porque el plan Free bloquea SMTP ([ADR-003](../adr/0003-brevo-http-api-in-production.md)).

1. **Cuenta.** Crea una cuenta gratuita en Brevo. El plan gratuito permite **300 correos por día** (el volumen esperado son unas pocas cotizaciones al día).
2. **Remitente.** Verifica en Brevo la dirección que usarás como remitente (sección de remitentes de la cuenta; el nombre exacto del menú puede variar). Brevo envía un correo de
   confirmación a esa dirección. `EMAIL_FROM` debe ser **exactamente** esa dirección verificada; con otra, Brevo responde un 4xx, que el backend trata como fallo permanente
   y la cotización termina en `FAILED` con `EMAIL_DELIVERY_FAILED`.
3. **Clave API.** Genera la clave en *SMTP & API* > *API keys* y pégala solo en la variable `EMAIL_API_KEY` (secreto). No la dejes en el chat, en un documento ni en el repositorio.
4. **IPs autorizadas.** Brevo bloquea por defecto las peticiones a la API desde IPs desconocidas. La IP de salida de Railway en el plan Free **no es fija**, así que hay que
   **desactivar el bloqueo de IPs desconocidas** (*Security* > *Authorized IPs*).
   - Riesgo: si alguien consigue la clave API, puede usarla desde cualquier IP. La contrapartida es que la clave solo vive en las variables de Railway; si se filtra, revócala en Brevo y genera otra.
   - Alternativa que no requiere desactivar el bloqueo: una IP de salida fija, que el plan Free de Railway no ofrece (*sin verificar* en vuestra cuenta).
5. **Adjuntos.** Con Brevo el backend limita el adjunto a **3 500 000 bytes** (Brevo rechaza 4 MB o más). Los PDF del catálogo miden entre 54 KB y 280 KB, así que van adjuntos. Uno mayor sale como enlace de descarga firmado.
6. **Spam.** Sin un dominio propio autenticado (SPF, DKIM, DMARC), Brevo puede enviar desde su propio dominio y el mensaje tiene más probabilidad de caer en la carpeta de spam. Los dominios de
   servicios gratuitos como `gmail.com` no se pueden autenticar en Brevo. No se ha probado con una cuenta real. Durante las pruebas, pide que revisen también la carpeta de spam. La solución real es un dominio propio.
7. **Aceptado no es entregado.** Brevo aceptar el mensaje no garantiza que llegue a la bandeja. No hay webhooks de entrega implementados.

## 5. Base de datos

### 5.1 Respaldo antes de empezar

Postgres de Railway es la única copia de los datos (el plan Free no ofrece copias automáticas que podamos garantizar: *sin verificar*). Haz el respaldo **antes** de cualquier cambio. Para conectar desde tu equipo,
la base necesita acceso público (en la base de datos de Railway, *Settings* > *Networking*; el nombre exacto de la opción es *sin verificar*). Con él, Railway publica la variable `DATABASE_PUBLIC_URL`.

```bash
# DATABASE_PUBLIC_URL: cópiala del panel de Railway (variable del servicio Postgres). Es un secreto.
export DATABASE_PUBLIC_URL='<postgresql://usuario:clave@host-publico:puerto/railway>'   # EJEMPLO de formato
pg_dump "$DATABASE_PUBLIC_URL" --format=custom --no-owner --file="marketplace-$(date +%F-%H%M).dump"
pg_restore --list "marketplace-$(date +%F)-*.dump" | head -20      # el archivo se puede leer
ls -l marketplace-*.dump                                           # tamaño distinto de cero
```

Usa un `pg_dump` de la misma versión mayor que la base o más nueva. Guarda el archivo fuera del repositorio (contiene datos de clientes). Cuando termines, **vuelve a desactivar el acceso público** de la base si no lo necesitas.

### 5.2 Qué hace el *pre-deploy*

`alembic upgrade head && python -m scripts.seed` se ejecuta en cada despliegue del backend.

- **Migración.** El esquema no cambia desde el 25 de noviembre: con la base ya migrada, `alembic upgrade head` no hace nada.
- **Seed.** Es idempotente. Añade los productos nuevos (`MUSIC_BOX_3D`, `EXTERIOR_TABLE_3D`, `INTERIOR_DESK_3D`), deja **inactivos** los viejos
  (`INTERIOR_STUDY`, `INTERIOR_COMPACT`, `INTERIOR_WIDE`, `TABLE`, `CHAIR`, `EXTERIOR_STUDY`, `EXTERIOR_PERGOLA`, `EXTERIOR_GAZEBO`, …: lista `RETIRED_PRODUCT_CODES` de `scripts/seed.py`) y
  borra las operaciones genéricas de ejemplo antiguas de los productos que define (nombres `Assembly (PLACEHOLDER)`, `Packaging (PLACEHOLDER)`, `Transportation (PLACEHOLDER)`).
  Se repitió el seed sobre una base de Compose ya sembrada y con una existencia editada a mano: **no pisó la existencia** (`on_hand_quantity` conservada) y **no añadió precios, materiales ni usuarios** (24, 24 y 30 antes y después).
  **Desde el PR #25 del backend el seed no pisa decisiones del equipo:** en un producto existente solo refresca `product_type`, `inventor_template_id` e `inventor_template_version`, y **no** toca
  `name`, `description`, `category` ni `is_active`. Un producto que el equipo desactive o renombre a mano **conserva ese estado** en el siguiente despliegue. La única excepción es la lista `RETIRED_PRODUCT_CODES`, que sí impone `is_active=false`.
  En los parámetros existentes solo refresca `inventor_parameter_name` y añade al final las opciones nuevas; no toca etiquetas, valores por defecto ni límites. Para volver todos los parámetros del seed a sus valores originales: `python -m scripts.seed --refresh-parameters` (sobrescribe ediciones manuales de esos parámetros; ejecútalo a mano, no en el *pre-deploy*).
  Lo que no esté definido en el seed (productos creados a mano con otro código) no se toca. Se comprobó una base sembrada con la versión anterior del seed y re-sembrada con la nueva: las 10 tablas quedaron idénticas. La prueba fue sobre una base de Compose, no sobre la de Railway.

### 5.3 Verificación

```bash
psql "$DATABASE_PUBLIC_URL" -c "select code, is_active from products order by code;"
psql "$DATABASE_PUBLIC_URL" -c "select version_num from alembic_version;"
psql "$DATABASE_PUBLIC_URL" -c "select count(*) from users;"    # igual que antes del despliegue
```

Esperado: los tres productos `*_3D` activos, los productos viejos inactivos, la misma cantidad de usuarios que antes y la misma versión de Alembic. (Los nombres de columna son los del esquema de
[`phase1/schema.sql`](../phase1/schema.sql); si una consulta falla por un nombre, ajústala al esquema.)

### 5.4 Cómo volver atrás

1. Si el fallo es de código: en el historial de despliegues del backend vuelve al despliegue anterior (la opción exacta del panel es *sin verificar*; si no la ves, vuelve a desplegar la rama o el commit anterior).
   La migración no cambia el esquema, así que el código anterior sigue funcionando con la base actual.
2. Si el fallo es de datos: restaura el respaldo en una base nueva y compara antes de reemplazar nada.
   ```bash
   pg_restore --no-owner --dbname="<url-de-una-base-vacia>" marketplace-<fecha>.dump
   ```
3. Para volver a `TEMP_PDF_STORE=directory` haría falta volver a montar un volumen compartido, que Railway no permite entre servicios. No hay vuelta atrás a ese modo en Railway.

## 6. Bucket

### 6.1 Creación

En el lienzo del proyecto: botón de crear, *Bucket*, elige la región (no se puede cambiar después) y un nombre visible. El nombre S3 real lleva un sufijo con un hash: úsalo desde `BUCKET`.
En la pestaña *Credentials* del bucket están `ENDPOINT`, `BUCKET`, `ACCESS_KEY_ID`, `SECRET_ACCESS_KEY` y `REGION` (`auto`), y se indica el estilo de URL del bucket (virtual-hosted o *path*).
Los buckets son privados: no hay buckets públicos. Cada entorno de Railway tiene su propio bucket y sus propias claves.

### 6.2 CORS (visor 3D)

El visor descarga el GLB con `fetch` directo desde el bucket (URL prefirmada), así que el bucket debe responder al origen del frontend. La documentación de Railway muestra cómo configurar CORS
con `put-bucket-cors` del AWS CLI contra el endpoint del bucket (su ejemplo es para subir desde el navegador, con `PUT` y `POST`). Para el visor hacen falta `GET` y `HEAD`.

```bash
export AWS_ACCESS_KEY_ID='<ACCESS_KEY_ID del bucket>'          # secreto
export AWS_SECRET_ACCESS_KEY='<SECRET_ACCESS_KEY del bucket>'  # secreto
export BUCKET='<BUCKET del bucket>'
export ENDPOINT='<ENDPOINT del bucket>'                        # EJEMPLO de formato: https://t3.storageapi.dev
export FRONTEND_ORIGIN='https://<dominio-publico-del-frontend>'   # sin barra final

aws s3api put-bucket-cors --bucket "$BUCKET" --endpoint-url "$ENDPOINT" --cors-configuration '{
  "CORSRules": [{
    "AllowedHeaders": ["*"],
    "AllowedMethods": ["GET", "HEAD"],
    "AllowedOrigins": ["'"$FRONTEND_ORIGIN"'"],
    "ExposeHeaders": ["Date"],
    "MaxAgeSeconds": 3000
  }]
}'
aws s3api get-bucket-cors --bucket "$BUCKET" --endpoint-url "$ENDPOINT"
```

(`ExposeHeaders: Date` deja que el visor corrija la diferencia de reloj; está registrado como deuda técnica del backend.) Compruébalo con una URL prefirmada real (sección 9, punto 6).

**Decisión pendiente si Railway rechaza `put-bucket-cors`** (o lo acepta y luego no responde con las cabeceras): no hay un plan decidido. Las opciones son (a) servir el GLB a través del backend (consume *egress* del servicio y **no está implementado**),
(b) pedir soporte a Railway, (c) desplegar el visor sin 3D (el PDF del correo sigue funcionando). Decidid antes de activar `CATALOG_ENABLED`. Esto nunca se pudo comprobar localmente, porque MinIO no implementa CORS por bucket (aquí se configura por servidor).

### 6.3 Política de claves

Railway documenta una sola pareja de credenciales por bucket y no documenta claves de solo lectura ni limitadas a un prefijo (*sin verificar* en el panel). Consecuencias:

- El backend y los dos workers **necesitan escribir** en `tmp/` (poner, leer, borrar, listar y copiar) y leer `catalog/`. Una clave de solo lectura haría fallar todas las cotizaciones con `TEMP_PDF_ACCESS_DENIED`.
- Si el bucket solo tiene una clave, esa misma clave también escribiría en `catalog/`. El código del backend no escribe ni borra nada bajo `catalog/` (solo lee; la limpieza solo borra objetos `tmp/<32 hex>.pdf`), pero nada en Railway lo impide.
- CI (el constructor del catálogo) usa los mismos cinco valores como secretos de GitHub.
- Si Railway permitiera claves con permisos, la política mínima probada en la prueba local (MinIO, política `app-runtime` de `compose/docker-compose.catalog.yml`) es: leer `catalog/*`; leer, escribir y borrar `tmp/*`; listar solo con prefijo `tmp/`.
- `TEMP_PDF_S3_BUCKET` (un bucket aparte para `tmp/`) usa **el mismo endpoint y la misma clave**: no sirve para separar permisos mientras las claves sean por bucket.

### 6.4 Limpieza de `tmp/` (sin regla de ciclo de vida)

El backend borra el PDF temporal cuando la cotización llega a `SENT` (con enlace de descarga, cuando caduca el enlace) y hace un barrido cada hora de objetos `tmp/<32 hex>.pdf` más viejos que `CAD_PDF_RETENTION_HOURS` (24 h).
El README del backend sugiere además una regla de ciclo de vida que borre `tmp/` a los 2 días; **Railway no soporta configuración de ciclo de vida del bucket**, así que esa red de seguridad adicional no existe. Revisa de vez en cuando:

```bash
aws s3 ls "s3://$BUCKET/tmp/" --endpoint-url "$ENDPOINT"     # debe estar casi vacío
```

### 6.5 `S3_ADDRESSING_STYLE`

- Railway documenta que los buckets nuevos usan **virtual-hosted** (`https://<bucket>.<host>/<clave>`) y los antiguos pueden requerir **path** (`https://<host>/<bucket>/<clave>`). La pestaña *Credentials* dice cuál.
- `auto` deja decidir a botocore. Con un `S3_ENDPOINT` personalizado, botocore usa *path*: se comprobó contra MinIO, **no** contra Railway.
- Empieza con el valor de la pestaña *Credentials*: `virtual` si dice virtual-hosted, `path` si dice path. Usa `auto` solo si lo habéis probado. Pasa a `virtual` si con `auto` aparecen
  `CATALOG_ACCESS_DENIED`, `CATALOG_MISCONFIGURED` o `TEMP_PDF_MISCONFIGURED` con credenciales correctas, o si una URL prefirmada del GLB no se descarga.
- Cambiar el valor requiere redesplegar los tres servicios del backend. El estilo afecta también a las URL prefirmadas.

## 7. Catálogo

1. **Fuentes.** Sube los 15 archivos STEP de las cajas musicales a `sources/cajas_musicales/` del bucket (los nombres como están en la carpeta `planos/cajas_musicales`, por ejemplo `Caja_v2_Abanico_Grande_200x140x105.step`):
   ```bash
   # con las variables AWS_* , BUCKET y ENDPOINT de la sección 6.2
   aws configure set default.s3.addressing_style virtual     # si el bucket usa virtual-hosted
   aws s3 cp planos/cajas_musicales/ "s3://$BUCKET/sources/cajas_musicales/" --recursive --endpoint-url "$ENDPOINT"
   aws s3 ls "s3://$BUCKET/sources/cajas_musicales/" --endpoint-url "$ENDPOINT" | wc -l   # 15
   ```
2. **Secretos en GitHub** (repo `marketplace-cad-worker`, *Settings* > *Secrets and variables* > *Actions*, o con `gh`):
   ```bash
   gh secret set S3_ENDPOINT          --repo computacion-grafica-2026-2s/marketplace-cad-worker --body "$ENDPOINT"
   gh secret set S3_BUCKET            --repo computacion-grafica-2026-2s/marketplace-cad-worker --body "$BUCKET"
   gh secret set S3_ACCESS_KEY_ID     --repo computacion-grafica-2026-2s/marketplace-cad-worker --body "$AWS_ACCESS_KEY_ID"
   gh secret set S3_SECRET_ACCESS_KEY --repo computacion-grafica-2026-2s/marketplace-cad-worker --body "$AWS_SECRET_ACCESS_KEY"
   gh secret set S3_REGION            --repo computacion-grafica-2026-2s/marketplace-cad-worker --body "auto"
   ```
3. **Ejecutar el flujo `catalog.yml`** (manual). Construye 69 modelos (15 + 36 + 18) y los sube; el CI tarda de 5 a 9 minutos (más la descarga de fuentes):
   ```bash
   gh workflow run catalog.yml --repo computacion-grafica-2026-2s/marketplace-cad-worker -f groups=all
   gh run watch --repo computacion-grafica-2026-2s/marketplace-cad-worker
   ```
4. **Comprobar** `catalog/current.json` y el manifiesto:
   ```bash
   aws s3 cp "s3://$BUCKET/catalog/current.json" - --endpoint-url "$ENDPOINT"
   # {"schema_version": 1, "version": "<AAAAMMDDTHHMMSSZ>-<sha7>", "manifest": "catalog/<version>/manifest.json"}
   aws s3 cp "s3://$BUCKET/catalog/<version>/manifest.json" - --endpoint-url "$ENDPOINT" | python3 -c "import json,sys; print(len(json.load(sys.stdin)['models']))"   # 69
   ```
   `catalog/current.json` se escribe al final de la subida: si existe, la versión está completa.

## 8. Orden de operaciones

Hazlo en este orden. Elige un momento sin cotizaciones en curso para los pasos 6 a 8: al cambiar `TEMP_PDF_STORE` de `directory` a `s3`, una cotización cuyo PDF estaba en el disco local terminaría `FAILED` con `EMAIL_PDF_MISSING`.

1. **Respaldo** de la base (sección 5.1). No sigas sin un archivo `.dump` leíble.
2. **Bucket**: crearlo (6.1), copiar las credenciales y configurar CORS (6.2). Si el CORS falla, anota la decisión pendiente y sigue (el visor no funcionará hasta resolverla).
3. **Fuentes y secretos de GitHub** (sección 7, puntos 1 y 2).
4. **Catálogo**: ejecutar `catalog.yml` y comprobar `catalog/current.json` (sección 7, puntos 3 y 4). Es independiente del despliegue y puede hacerse ya.
5. **Brevo**: cuenta, remitente verificado, clave API y bloqueo de IPs desactivado (sección 4). Envía una prueba desde Brevo si quieres validar el remitente.
6. **Variables compartidas** (3.2): crea `PROXY_SECRET`; conserva `APP_SECRET_KEY` y `CAD_WORKER_API_KEY` si ya existen.
7. **Backend**: aplica todas las variables de 3.3 con `CATALOG_ENABLED=false` y `CATALOG_REQUIRED_TEMPLATES` vacía, `TEMP_PDF_STORE=s3`, `EMAIL_PROVIDER=brevo`. Configura el *pre-deploy command* y despliega. El *pre-deploy* migra y siembra.
   Mira el log del despliegue: debe terminar sin error y mostrar `Seed complete (APP_ENV=development).`. Verifica la base (5.3).
8. **`quotation-worker`, `email-worker` y `mock-cad-worker`**: crea o actualiza con las variables de 3.3 y 3.4 y los comandos de la sección 2. Sin *pre-deploy*.
9. **Frontend**: borra `NEXT_PUBLIC_API_BASE_URL`; define `BACKEND_INTERNAL_URL` y `PROXY_SHARED_SECRET`; **construye de nuevo** el servicio (no basta reiniciar).
10. **Verificación parcial** (sección 9, puntos 1 a 3 y 5): sesión tras recargar, IP detrás del proxy y una cotización de dron. Si algo falla, corrige antes de seguir.
11. **Activar el catálogo.** Solo cuando `catalog/current.json` existe y el CORS del bucket está resuelto: en los tres servicios del backend define `CATALOG_ENABLED=true` y
    `CATALOG_REQUIRED_TEMPLATES=music-box,exterior-study,interior-study`, y vuelve a desplegar los tres. Con `CATALOG_REQUIRED_TEMPLATES` activo, un bucket sin publicar hace fallar la cotización a tiempo en lugar de enviar un PDF sin modelo.
12. **Verificación completa** (sección 9). Retira el dominio público del backend (9, punto 4).

## 9. Lista de verificación posterior

Sustituye `<frontend>` por el dominio público del frontend.

1. **Sesión tras recargar.** Inicia sesión por la interfaz, recarga la página (F5): debes seguir con sesión. En las herramientas del navegador (pestaña de red), `POST /api/v1/auth/refresh` responde 200 y la
   cookie `refresh_token` aparece para el dominio del **frontend**, con `Path=/api/v1/auth`, `HttpOnly` y `SameSite=Lax`. Si se pierde la sesión, revisa que borraste `NEXT_PUBLIC_API_BASE_URL` y reconstruiste el frontend.
2. **La IP del cliente no se puede falsear.** Envía `X-Real-IP` falso a la URL pública del frontend; los límites del backend no deben usarlo:
   ```bash
   # 6 registros desde tu IP real con X-Real-IP distinto: el 6.º debe dar 429 (5 por hora y por IP real). EJEMPLO de correos.
   for i in 1 2 3 4 5 6; do
     curl -s -o /dev/null -w "%{http_code}\n" -X POST "https://<frontend>/api/v1/auth/register" \
       -H 'Content-Type: application/json' -H "X-Real-IP: 9.9.9.$i" \
       -d "{\"name\":\"Prueba\",\"email\":\"prueba-$RANDOM-$i@example.com\",\"password\":\"clave-de-prueba-123\"}"
   done
   ```
   Esperado: `201` cinco veces y `429` la sexta, sea cual sea `X-Real-IP`. Esto consume tu cupo de registro por una hora y crea usuarios de prueba (bórralos de la base si molestan).
   Si da `201` seis veces o `429` desde la primera para cualquiera, mira el paso 10 (sección 10): puede faltar el secreto en uno de los dos lados.
   En el log del frontend no debe aparecer `api-proxy: PROXY_SHARED_SECRET is not set`.
3. **Cotización de dron con el worker mock.** Crea una cotización de `DRONE_CHASSIS`: debe llegar a `SENT` y el correo debe traer un PDF.
4. **Retirar el dominio público del backend.** Mientras exista, quien conozca el secreto del proxy puede enviarle `X-Forwarded-For` falsos (la prueba local lo demostró), y las rutas del backend quedan expuestas sin pasar por el proxy.
   Elimina el dominio público del servicio `backend` (o déjalo sin uso). Comprueba que `https://<frontend>/api/v1/health` sigue respondiendo 200 y que la URL pública antigua del backend ya no responde.
5. **Una cotización por producto** (caja musical, mesa de exterior y escritorio de interior) con el correo recibido: PDF adjunto con la anotación 3D (se abre con Adobe Acrobat Reader de escritorio) y la sección «Cómo ver el modelo 3D».
   Revisa también la carpeta de spam. El PDF no debe pasar de 3,5 MB.
6. **El visor carga el GLB sin error de CORS.** Abre un producto con modelo con las herramientas del navegador abiertas: la petición al bucket debe terminar en 200 y la consola no debe mostrar errores de CORS. Prueba también por línea de comandos:
   ```bash
   # URL prefirmada: cópiala de la respuesta de POST /api/v1/products/<id>/model (campo glb_url). Es temporal; no la pegues en tickets.
   curl -s -o /dev/null -D - -H "Origin: https://<frontend>" "<glb_url>" | grep -i -E '^(HTTP|access-control)'
   curl -s -o /dev/null -D - -H "Origin: https://otro-sitio.example" "<glb_url>" | grep -i -E '^(HTTP|access-control)'   # sin allow-origin
   ```
7. **`tmp/` se limpia.** Tras las cotizaciones, `aws s3 ls "s3://$BUCKET/tmp/" --endpoint-url "$ENDPOINT"` debe quedar vacío en uno o dos minutos.

## 10. Fallos esperados y qué log mirar

| Síntoma | Causa probable | Dónde mirar |
|---|---|---|
| `502 UPSTREAM_NOT_CONFIGURED` en todo `/api/v1/*` | Falta `BACKEND_INTERNAL_URL` en el frontend | Log del `frontend` |
| `502 UPSTREAM_UNAVAILABLE` | URL privada mal escrita (nombre del servicio, puerto), backend caído, o red privada solo IPv6 y backend en IPv4 (*sin verificar*; arranca el backend con `--host ::`) | Log del `frontend`; prueba la URL desde otro servicio |
| La sesión se pierde al recargar | El frontend sigue llamando a otro origen (variable de compilación vieja) o la cookie no llega | Pestaña de red del navegador: ¿a qué host va `/auth/refresh`? |
| `429` en el registro o el inicio de sesión para todos los usuarios | `TRUSTED_PROXY_SECRET` ausente o distinto en el backend: el backend ignora `X-Forwarded-For` y todos comparten la IP del frontend. La prueba local lo reprodujo: el 6.º registro, incluso de otra IP, recibe 429 | Variables del `backend` y del `frontend`; el frontend solo avisa si **su** secreto falta |
| Backend no arranca: error citando `TRUSTED_PROXY_SECRET` | Menos de 16 caracteres (32 en `production`) | Log del despliegue del backend |
| Backend no arranca citando `EMAIL_API_KEY` o `S3_…` | Falta una variable obligatoria (los tres servicios del backend validan todo) | Log del despliegue |
| La cotización termina `FAILED` con `CATALOG_NOT_PUBLISHED` | `CATALOG_REQUIRED_TEMPLATES` activo y no existe `catalog/current.json` en el bucket (¿bucket equivocado?) | `quotation-worker` |
| `FAILED` con `CATALOG_ACCESS_DENIED` | Clave del bucket incorrecta o sin permisos. En la prueba local falló en unos segundos, sin reintentos | `quotation-worker`, `backend` |
| `FAILED` con `CATALOG_MISCONFIGURED` o `TEMP_PDF_MISCONFIGURED` | Endpoint o bucket mal escritos, o estilo de URL equivocado (`S3_ADDRESSING_STYLE`) | `quotation-worker` |
| `FAILED` con `MODEL_NOT_FOUND` | La combinación no está en el manifiesto (catálogo desincronizado con los productos) | `quotation-worker` |
| `FAILED` con `EMAIL_DELIVERY_FAILED` | `EMAIL_FROM` no verificado en Brevo, clave API inválida o IP bloqueada por Brevo | `email-worker` |
| `FAILED` con `EMAIL_PDF_MISSING` | El PDF temporal no estaba (cambio de `TEMP_PDF_STORE` con cotizaciones en curso, o servicios con bucket distinto) | `email-worker` |
| El correo llega a spam | Sin dominio propio autenticado (sección 4) | Bandeja de spam |
| El visor 3D no carga y la consola dice CORS | El bucket no tiene la regla de CORS para el origen exacto del frontend | Consola del navegador (sección 6.2) |

Los logs de los servicios están en el panel de cada servicio (despliegues y registros; el nombre exacto de la pestaña es *sin verificar*). El backend y los workers no registran claves, URL prefirmadas ni secretos (comprobado en la prueba local).

## 11. Lo que no se pudo verificar

- Todo el comportamiento real de Railway: panel, *pre-deploy*, referencias, red privada, límites del plan Free.
- CORS del bucket de Railway, estilo de URL real, claves con permisos acotados y la vida máxima de las URL prefirmadas.
- Brevo con una cuenta real: adjuntos de este tamaño, entrega en bandeja y bloqueo de IPs.
- Apertura del PDF 3D en Acrobat (tarea T8).
- La base de datos real: el seed y la migración se probaron sobre una base nueva de Compose.
