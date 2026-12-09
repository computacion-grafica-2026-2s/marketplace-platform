# Guía de despliegue en Railway

Guía para que el equipo despliegue la plataforma en el panel de Railway con la arquitectura que quedó después de T10 (PDF temporal en el
bucket), T11a (proxy de mismo origen en el frontend) y T11b (IP del cliente detrás del proxy). Se probó de punta a punta en Docker Compose
(MinIO en lugar del bucket de Railway, Mailpit en lugar de Brevo): ver [`docs/phase5/04-local-run.md`](../phase5/04-local-run.md). **No** se
ejecutó nada en Railway antes del 9 de diciembre de 2026. Ese día se siguió esta guía en el proyecto real (plan Free) y lo comprobado lleva la marca
*verificado en Railway*; el resumen, los comandos de la CLI que funcionaron y las diferencias con lo supuesto están en la sección 12. Todo lo demás que dependa del panel o del
comportamiento real de Railway, Brevo o el bucket sigue marcado como *sin verificar*.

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
| **Tope de recursos por proyecto en el plan Free** (*verificado en Railway*) | Con cinco servicios (`backend`, `frontend`, `quotation-worker`, mock CAD y `Postgres`) más el bucket, Railway rechazó crear un sexto con `Free plan resource provision limit exceeded. Please upgrade to provision more resources!`. **No se puede crear `email-worker` como servicio aparte**: usa la variante de la sección 2.1 o pasa a un plan de pago. |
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

**Cómo cambiar estas opciones sin el panel** (*verificado en Railway*): la CLI 5.80 no tiene un comando para el *pre-deploy* ni para el *start command*, pero la API GraphQL sí
(`railway api`). Con `variables.json` = `{"serviceId": "<id del servicio>", "environmentId": "<id del entorno>", "input": {"preDeployCommand": ["sh -c '…'"]}}`:

```bash
railway api 'mutation($serviceId: String!, $environmentId: String, $input: ServiceInstanceUpdateInput!) { serviceInstanceUpdate(serviceId: $serviceId, environmentId: $environmentId, input: $input) }' --variables @variables.json
```

`preDeployCommand` es una lista de cadenas (una sola, con todo el comando); `startCommand` es una cadena. Los identificadores salen de `railway service list` y `railway status --json`.
**El cambio solo se aplica en el despliegue siguiente y `railway redeploy` a secas no lo recoge**: reutiliza la configuración del despliegue anterior. Usa `railway redeploy -s <servicio> -y --from-source`
(*verificado en Railway*: con `redeploy` a secas el seed no corrió; con `--from-source` sí, y el log mostró `Seed complete (APP_ENV=development).`).

**El *pre-deploy* sin `sh -c` no se ejecutó** (*verificado en Railway*). En la primera ejecución el servicio ya tenía `alembic upgrade head && /opt/venv/bin/python -m scripts.seed` escrito sin `sh -c`
y el seed nunca corrió, aunque el despliegue figuraba como correcto. Escríbelo siempre con `sh -c '…'`.

### 2.1 Variante para el plan Free: un solo servicio con los dos workers

Como el plan Free no permite un sexto servicio (sección 1.2), el worker de cotización y el de correo pueden compartir servicio (*verificado en Railway*). En `quotation-worker` usa este *start command*:

```text
bash -c 'trap "kill 0" TERM INT; python -m app.workers.email_worker & python -m app.workers.quotation_worker & wait -n; kill 0; exit 1'
```

- Los dos procesos arrancan en paralelo. Si uno termina, `wait -n` lo detecta, `kill 0` detiene al otro y el contenedor sale con código 1, de modo que Railway lo reinicia (`ON_FAILURE`). Sin esto, un worker muerto pasaría inadvertido.
- `bash` existe en la imagen (`python:3.14-slim`, Debian). `trap` reenvía la señal de parada a los dos procesos.
- Memoria medida: unos 107 MB por proceso, unos 215 MB en total. Cabe en el plan Free con menos margen que dos servicios.
- Variables: el servicio ya tiene todo lo que valida el worker de correo (las tres tablas 3.3 se aplican igual), no hay variables nuevas.
- Contras: los logs de los dos workers se mezclan y un fallo grave de uno reinicia al otro. Si más adelante hay un plan de pago, crea `email-worker` con `python -m app.workers.email_worker` y vuelve el comando original (`python -m app.workers.quotation_worker`).
- **La primera vez que arranca el worker de correo procesa la cola acumulada**: en el despliegue real había 8 jobs de correo de cotizaciones viejas y los 8 terminaron `FAILED` con `EMAIL_PDF_MISSING` (sus PDF estaban en el disco local, sección 10). Si hay cotizaciones antiguas sin enviar, ese es el resultado esperado.

Los cuatro servicios de Python escuchan o consultan por la **red privada**. Si el frontend responde `502 UPSTREAM_UNAVAILABLE` con `BACKEND_INTERNAL_URL`
bien escrita, revisa la sección 10: Railway documenta que la red privada de algunos entornos es solo IPv6 y `uvicorn --host 0.0.0.0` solo escucha IPv4.
*Verificado en Railway*: en este entorno la red privada funcionó con `--host 0.0.0.0` (el frontend llegó al backend por `http://marketplace-backend.railway.internal:8000`), así que
`--host ::` no hizo falta. Solo sería necesario en un entorno donde falle.

**Nombres reales de los servicios.** En el despliegue existente los servicios se llamaban `marketplace-backend`, `marketplace-frontend`, `quotation-worker` y `marketplace-cad-worker`, no como en las tablas.
Adapta todas las referencias `${{marketplace-backend.…}}` y la URL privada (`marketplace-backend.railway.internal:8000`) en lugar de renombrar los servicios.

## 3. Variables por servicio

### 3.1 Referencias de Railway que se usan

| Para | Referencia | Notas |
|---|---|---|
| Usuario, clave, host, puerto y base de Postgres | `${{Postgres.PGUSER}}`, `${{Postgres.PGPASSWORD}}`, `${{Postgres.PGHOST}}`, `${{Postgres.PGPORT}}`, `${{Postgres.PGDATABASE}}` | Se arma `DATABASE_URL`: el backend exige el prefijo `postgresql+psycopg://`, y la variable `DATABASE_URL` que ya publica Railway tiene otro prefijo (`postgresql://`), así que **no** sirve tal cual. En un despliegue que ya existe, comprueba antes si `DATABASE_URL` ya empieza por `postgresql+psycopg://` (en el despliegue real ya era así y se conservó). |
| Bucket | `${{Bucket.ENDPOINT}}`, `${{Bucket.BUCKET}}`, `${{Bucket.ACCESS_KEY_ID}}`, `${{Bucket.SECRET_ACCESS_KEY}}`, `${{Bucket.REGION}}` | `Bucket` es el nombre que le des al servicio del bucket en el lienzo. Usa `BUCKET` (nombre S3 real, con sufijo), **no** `RAILWAY_BUCKET_NAME`. *Verificado en Railway*: `${{Bucket.ENDPOINT}}` se resuelve a `https://t3.storageapi.dev`, aunque `railway variable list -s Bucket` responda `Service 'Bucket' not found` (la CLI no trata el bucket como servicio; las referencias sí funcionan). |
| Dominio público del frontend | `${{frontend.RAILWAY_PUBLIC_DOMAIN}}` | Solo el host, sin `https://`. |
| Variables compartidas del proyecto | `${{shared.NOMBRE}}` | Se definen en la configuración del proyecto (*Shared Variables*) y se referencian desde cada servicio (*sin verificar* el nombre exacto del menú). **La CLI 5.80 no las ofrece** (*verificado en Railway*). Alternativa que funcionó sin panel: crear la variable una vez en un servicio y referenciarla desde los demás, por ejemplo `TRUSTED_PROXY_SECRET` en `marketplace-backend` y `PROXY_SHARED_SECRET=${{marketplace-backend.TRUSTED_PROXY_SECRET}}` en el frontend (así nunca divergen); lo mismo con `EMAIL_API_KEY` en el worker. |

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
| `S3_ADDRESSING_STYLE` | `virtual` (verificado: el bucket creado informó `urlStyle: virtual-host`; ver 6.5) | R | ✔ | ✔ | ✔ | `auto`, `virtual` o `path` |
| `CATALOG_ENABLED` | `false` al principio; `true` en el paso 11 del orden de operaciones | R | ✔ | ✔ | ✔ | Los tres con el mismo valor |
| `CATALOG_REQUIRED_TEMPLATES` | vacía al principio; `music-box,exterior-study,interior-study` junto con `CATALOG_ENABLED=true` | R | ✔ | ✔ | ✔ | Con el catálogo activo, un bucket sin `catalog/current.json` hace fallar la cotización (`CATALOG_NOT_PUBLISHED`) en lugar de usar el worker mock |
| `CATALOG_MANIFEST_TTL_SECONDS` | no la definas (60) | R | opcional | opcional | opcional | |
| `CATALOG_URL_TTL_SECONDS` | no la definas (900) | R | opcional | – | – | Vida de las URL prefirmadas del GLB |
| `TRUSTED_PROXY_SECRET` | `${{shared.PROXY_SECRET}}` | S, C | ✔ | – | – | Solo el backend atiende HTTP. En Compose se pasa a los tres por simplicidad |
| `DOWNLOAD_LINK_TTL_MINUTES` | no la definas (60) | R | – | – | opcional | Vida del enlace cuando el PDF no cabe como adjunto |
| `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | solo si quieres un administrador de ejemplo; la clave necesita 12 caracteres o más | S | opcional | – | – | El seed solo crea el administrador en `development` y `test` |

**Despliegues anteriores a esta guía.** Un servicio creado con el código viejo puede traer variables de SMTP (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USERNAME`, `EMAIL_PASSWORD`, `EMAIL_USE_STARTTLS`) y `CORS_ALLOWED_ORIGINS`.
Con `EMAIL_PROVIDER=brevo` las de SMTP no se usan y `CORS_ALLOWED_ORIGINS` es opcional; son inertes y se pueden dejar o borrar (en el despliegue real se dejaron). `EMAIL_FROM` con un dominio `.invalid` debe cambiarse por el remitente verificado en Brevo.
Se comprobó que `Nombre <correo@dominio>` (con el espacio antes de `<`) lo interpreta el backend (`email.utils.parseaddr`).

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

*Verificado en Railway*:

- Con la CLI: `railway variable set BACKEND_INTERNAL_URL=… PROXY_SHARED_SECRET='${{marketplace-backend.TRUSTED_PROXY_SECRET}}' --skip-deploys -s marketplace-frontend`, luego `railway variable delete NEXT_PUBLIC_API_BASE_URL -s marketplace-frontend`
  (**este comando no tiene `--skip-deploys` y puede lanzar un despliegue**) y por último `railway redeploy -s marketplace-frontend -y --from-source` para reconstruir.
- Tras reconstruir, el JavaScript del navegador ya no contenía la URL pública del backend (se descargaron los archivos de `/_next/static/` del inicio y se buscó el dominio del backend: 0 coincidencias), y `GET https://<frontend>/api/v1/health` respondió 200 por la red privada.
- **El puerto del frontend es 8080, no 3000**: Railway inyecta `PORT` y Next escucha ahí (el dominio público apuntaba a `targetPort 8080`). No cambies el puerto del dominio.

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

**Por CLI** (*verificado en Railway*, CLI 5.80). El acceso público es un *proxy TCP*; no hace falta el panel:

```bash
railway tcp-proxy create --port 5432 -s Postgres --json     # devuelve host y puerto públicos (p. ej. <algo>.proxy.rlwy.net:<puerto>) y un id
# …pg_dump, consultas…
railway tcp-proxy delete <id> -s Postgres --yes             # cerrar
railway tcp-proxy list -s Postgres --json                   # {"proxies": []} = cerrado
```

- Con el proxy abierto, la `DATABASE_PUBLIC_URL` del panel no es imprescindible: arma `PGHOST` y `PGPORT` con el host y puerto del proxy y toma `PGUSER`, `PGPASSWORD` y `PGDATABASE` de las variables del servicio `Postgres`
  (`railway variable list -s Postgres --json`), exportándolas **solo al proceso** que ejecuta `pg_dump` o `psql`, sin imprimirlas ni guardarlas. Usa `PGSSLMODE=require`.
- La versión del servidor sale de la imagen: `railway status --json` mostró `ghcr.io/railwayapp-templates/postgres-ssl:18`, y `select version()` confirmó 18.7. Un `pg_dump` 18.x local sirvió sin contenedor.
- Tras el respaldo, anota los conteos de todas las tablas (usuarios, cotizaciones, jobs, materiales, precios, parámetros, productos): sirven para comparar después del seed.
- El proxy no es lo mismo que la conexión por SSH (`railway connect --ssh`, `railway ssh`): esas rutas piden registrar una clave en la cuenta de Railway, y no se usaron.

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

*Verificado en Railway* (base real con productos del código anterior): antes del seed había 14 productos activos y ninguno `*_3D`; después, 17 productos con los tres `*_3D` activos y
los viejos inactivos (los `DRONE_CHASSIS*` siguen activos: no están en `RETIRED_PRODUCT_CODES`). `alembic_version` siguió en `0001`. Usuarios, cotizaciones y pedidos no cambiaron;
`materials` pasó de 3 a 24, `material_prices` de 3 a 24, `production_operations` de 38 a 76 y `product_parameters` de 31 a 40 (los datos de ejemplo de los productos nuevos, esperado).

**Comprueba que el seed corrió de verdad.** En la primera ejecución real el despliegue figuraba como correcto y el seed no se había ejecutado (el *pre-deploy* estaba escrito sin `sh -c`, sección 2).
Cuando el *pre-deploy* corre, sus líneas salen en `railway logs <id-del-despliegue> -s <servicio>` justo antes del primer `Starting Container` (en el despliegue real: `Seed complete (APP_ENV=development).` y
`SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD are not both set: no admin created`). Si no aparecen, el seed no corrió, aunque el despliegue figure como correcto. Confírmalo además con la consulta de productos de abajo.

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

**Por CLI** (*verificado en Railway*, CLI 5.80): no hace falta el panel.

```bash
railway bucket create Bucket -r iad --json     # regiones: sjc, iad, ams, sin (no se puede cambiar después). Pon la misma región que los servicios (iad en el despliegue real)
railway bucket info -b Bucket --json           # nombre, región, objetos y tamaño
railway bucket credentials -b Bucket --json    # incluye las claves: no lo imprimas ni lo pegues en ningún sitio
```

La respuesta de `credentials` trae `accessKeyId`, `secretAccessKey`, `bucketName` (el nombre S3 real, p. ej. `bucket-<hash>`), `endpoint` (`https://t3.storageapi.dev`), `region` (`auto`) y `urlStyle` (`virtual-host`).
El servicio se llama `Bucket` solo porque se lo diste: las referencias `${{Bucket.ENDPOINT}}` funcionan, pero `railway variable list -s Bucket` no lo encuentra (sección 3.1).
Para usarlas con la AWS CLI sin escribirlas en ningún archivo, léelas en un script que las ponga en el entorno del proceso hijo (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `BUCKET`, `ENDPOINT`).
`aws` 1.x se instaló con `pipx install awscli` (en Arch no hace falta tocar paquetes del sistema). Para el estilo virtual, un archivo de configuración aparte (`AWS_CONFIG_FILE`) con `s3 = addressing_style = virtual` evita editar `~/.aws/config`.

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

***Verificado en Railway*: Railway acepta `put-bucket-cors` con `GET` y `HEAD` y responde las cabeceras, así que la decisión pendiente de abajo no se aplicó.** Con un objeto de prueba y `aws s3 presign`:

- `GET` con `Origin` igual al del frontend: `200` y `Access-Control-Allow-Origin` con ese origen (más `Allow-Methods: GET,HEAD`, `Expose-Headers: Date`, `Max-Age: 3000`).
- `GET` con otro origen: `200` sin cabeceras `Access-Control-*`.
- Preflight `OPTIONS` con el origen correcto: `200` con las cabeceras.
- `HEAD` con la misma URL prefirmada: `403`. No es CORS: la firma es de `GET`. No uses `HEAD` para probar.
- El navegador real (visor 3D de la caja, la mesa y el escritorio) cargó el GLB sin error de CORS.

La regla depende del origen exacto del frontend: si cambia el dominio, repite `put-bucket-cors`.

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
- *Verificado en Railway*: el bucket nuevo informó `urlStyle: virtual-host`; con `S3_ADDRESSING_STYLE=virtual` las cotizaciones, el PDF temporal y el visor funcionaron. Además, con la AWS CLI en estilo `path` el bucket también
  aceptó escribir, listar y borrar. Por eso el constructor del catálogo (que no fija el estilo y usa el valor de botocore para un endpoint propio, `path`) funcionó sin cambios.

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

   *Verificado en Railway* (primera ejecución con secretos reales, 9 de diciembre de 2026): el flujo terminó en verde a la primera (se lanzó a las 22:02 UTC y el manifiesto lleva la hora 22:04:28 UTC; el resto fue la subida), con todos sus pasos correctos.
   `current.json` apuntó a la versión `20261209T220428Z-9211a13`; el manifiesto tiene 69 modelos (`music-box` 15, `exterior-study` 36, `interior-study` 18); hay 209 objetos bajo `catalog/` (69 × 3 archivos más manifiesto y puntero) y 42,8 MB en total.
   El PDF 3D más grande pesó 280 439 bytes, muy por debajo del tope de 3,5 MB del correo. En el punto 2, `gh secret set` recibió los valores por entrada estándar (`printf '%s' "$VALOR" | gh secret set NOMBRE --repo …`), sin imprimirlos.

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

Notas de la primera ejecución real (*verificado en Railway*):

- **Paso 0, antes de nada: inspecciona.** Un proyecto desplegado desde el código anterior puede estar enlazado al repo con despliegue automático desde `main`: al fusionar los PR, los servicios ya se habían redesplegado con código nuevo y variables viejas y siguieron en línea (los valores por defecto cubrían lo que faltaba). Revisa `railway status --json` (repo, rama, commit, dominios), las variables por nombre y longitud, los logs y el *pre-deploy* actual antes de cambiar nada.
- **Paso 1, respaldo.** Haz los conteos de referencia antes de que corra un seed (sección 5.1).
- **Pasos 6 a 9, variables.** Aplícalas con `railway variable set … --skip-deploys` en todos los servicios y redespliega **una vez por servicio** con `railway redeploy -s <servicio> -y --from-source`. Un `redeploy` a secas no recoge cambios de configuración del servicio (sección 2).
  Orden: backend primero (migración y seed), luego los workers y por último el frontend.
- **Paso 8, plan Free.** No se puede crear `email-worker` como servicio aparte: usa la variante de la sección 2.1. Si `serviceCreate` o `railway add` fallan con `Free plan resource provision limit exceeded`, es ese límite.
- **Servicios nuevos desde la CLI.** `railway add -s <nombre> -r <repo> -v CLAVE=valor` se vuelve interactivo y se cuelga o falla en un entorno sin terminal. La alternativa que funciona sin panel es la mutación GraphQL `serviceCreate` con `railway api` (en el plan Free fue rechazada por el límite anterior, así que no se llegó a comprobar que cree el servicio).
- **Paso 11, activar el catálogo.** Se hizo con `railway variable set CATALOG_ENABLED=true CATALOG_REQUIRED_TEMPLATES=music-box,exterior-study,interior-study --skip-deploys` en el backend y en el servicio de workers, y `--from-source` en ambos. Los dos arrancaron sin errores.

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
   **Cuenta los registros previos de tu IP en la última hora**: si ya habías creado una cuenta desde la misma IP, solo verás cuatro `201` y el `429` llegará en el quinto intento. En la ejecución real salió
   `201 201 201 201 429 429` (1 registro previo + 4 = 5 por hora), que prueba lo mismo: el límite sigue a la IP real y no a la cabecera falsa.
   Si da `201` seis veces o `429` desde la primera para cualquiera, mira el paso 10 (sección 10): puede faltar el secreto en uno de los dos lados.
   En el log del frontend no debe aparecer `api-proxy: PROXY_SHARED_SECRET is not set`.
3. **Cotización de dron con el worker mock.** Crea una cotización de `DRONE_CHASSIS`: debe llegar a `SENT` y el correo debe traer un PDF.
4. **Retirar el dominio público del backend.** Mientras exista, quien conozca el secreto del proxy puede enviarle `X-Forwarded-For` falsos (la prueba local lo demostró), y las rutas del backend quedan expuestas sin pasar por el proxy.
   Elimina el dominio público del servicio `backend` (o déjalo sin uso). Comprueba que `https://<frontend>/api/v1/health` sigue respondiendo 200 y que la URL pública antigua del backend ya no responde.
   *Verificado en Railway*: `railway domain list -s <backend> --json` da el id; `railway domain delete <id> -s <backend> -y` lo retira; después `domain list` devuelve `{"domains": []}`, el dominio antiguo responde `404` (la respuesta del borde de
   Railway) y `https://<frontend>/api/v1/health` sigue en 200. Haz lo mismo con cualquier worker que tenga dominio público sin motivo (en el despliegue real lo tenía `quotation-worker`).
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
| `Free plan resource provision limit exceeded` al crear un servicio (*verificado en Railway*) | El plan Free no admite más servicios en el proyecto (sección 1.2) | Respuesta de `railway api` o del panel. Usa la sección 2.1 |
| El *pre-deploy* no corrió: no hay productos `*_3D` y el despliegue figura como correcto (*verificado en Railway*) | *Pre-deploy* escrito sin `sh -c`, o `railway redeploy` sin `--from-source` tras cambiarlo | `railway logs <id-del-despliegue>` sin la línea `Seed complete`; consulta de productos (5.3). Corrige con `sh -c '…'` y `railway redeploy -y --from-source` |
| Al arrancar por primera vez el worker de correo fallan varios jobs con `EMAIL_PDF_MISSING` (*verificado en Railway*) | Cotizaciones antiguas cuyo PDF estaba en disco local; ahora `TEMP_PDF_STORE=s3` | Log del worker (`job failed, not retryable`) y `jobs`/`quotations` en la base. Esperado; no se reintenta |
| `railway variable list -s Bucket` responde `Service 'Bucket' not found` | La CLI no trata el bucket como servicio | No es un fallo: `${{Bucket.…}}` sí se resuelve (sección 3.1) |
| El visor 3D no carga y la consola dice CORS | El bucket no tiene la regla de CORS para el origen exacto del frontend | Consola del navegador (sección 6.2) |

Los logs de los servicios están en el panel de cada servicio (despliegues y registros; el nombre exacto de la pestaña es *sin verificar*). El backend y los workers no registran claves, URL prefirmadas ni secretos (comprobado en la prueba local).

## 11. Lo que sigue sin verificar

Comprobado en Railway el 9 de diciembre de 2026 (secciones marcadas arriba): *pre-deploy* y seed sobre la base real, referencias, red privada, límite de servicios del plan Free, CORS del bucket, estilo de URL,
catálogo con secretos reales, proxy del frontend, límite por IP, retirada de dominios y correo con Brevo (cotización y confirmación de pedido aceptadas por Brevo y recibidas por el usuario).

Sigue sin verificar:

- Apertura del PDF 3D en Acrobat de escritorio y la barra amarilla (tarea T8). El usuario confirmó que las cotizaciones y los correos de los tres productos con modelo funcionan, pero no dijo si abrió el PDF en Acrobat ni si el 3D funcionó allí.
- Entrega en bandeja frente a spam: el remitente fue una cuenta de Gmail, que Brevo no puede autenticar.
- Claves del bucket con permisos acotados (Railway sigue documentando una sola pareja por bucket) y la vida máxima de las URL prefirmadas (se usó el valor por defecto de 900 s).
- Un envío con adjunto cercano a 3,5 MB (los PDF reales pesaron como máximo 280 439 bytes).
- Un entorno con red privada solo IPv6 (en el verificado funcionó IPv4).
- `serviceCreate` por GraphQL con éxito (se rechazó por el límite del plan Free).

## 12. Registro de la primera ejecución real y comandos de la CLI

Fecha: 9 de diciembre de 2026. Plan Free, proyecto con cuatro servicios de código y Postgres 18 (volumen de 500 MB, 119 MB usados). CLI de Railway 5.80.0 (`npm i -g @railway/cli`).
La autenticación (`railway login`) la hace el usuario en su terminal; las claves de Brevo y del bucket no se imprimen ni se guardan en archivos del repositorio.

### 12.1 Qué hay que saber de la CLI

| Necesidad | Comando que funcionó | Cuidado |
|---|---|---|
| Enlazar proyecto | `railway link -p <id> -e production -w <workspace>` | Hay que dar `-w` si hay varios workspaces. `railway list --json` da los ids |
| Estado completo | `railway status --json` | Trae repo, rama, commit, *pre-deploy*, comando de arranque, dominios, volúmenes. La CLI solo muestra la configuración del último despliegue |
| Variables | `railway variable list -s <servicio> --json` | **Incluye los valores sin ocultar.** Procésalo con un script que solo imprima nombres y longitudes |
| Fijar variables | `railway variable set A=b C=d --skip-deploys -s <servicio>`; un secreto por stdin: `printf %s "$X" \| railway variable set NOMBRE --stdin --skip-deploys -s <servicio>` | Una referencia con `${{…}}` va entre comillas simples en la shell |
| Borrar variable | `railway variable delete NOMBRE -s <servicio>` | No tiene `--skip-deploys`; puede lanzar un despliegue |
| Redesplegar | `railway redeploy -s <servicio> -y --from-source` | Sin `--from-source` reutiliza la configuración anterior |
| Logs | `railway logs -s <servicio> --lines N`, `railway logs <id-despliegue> -s <servicio>` (`-b` para el build) | `--lines` más grande de lo permitido da `Error in limit` |
| Despliegues | `railway deployment list -s <servicio>` | |
| Dominios | `railway domain list -s <servicio> --json`, `railway domain delete <id> -s <servicio> -y` | |
| Proxy TCP de la base | `railway tcp-proxy create --port 5432 -s Postgres --json`, `… delete <id> -s Postgres --yes`, `… list` | Cierra el proxy al terminar |
| Bucket | `railway bucket create`, `info`, `credentials` | Ver 6.1 |
| *Pre-deploy*, *start command*, crear servicios | `railway api` con mutaciones GraphQL (`serviceInstanceUpdate`, `serviceCreate`) | `railway api describe <nombre>` muestra el esquema. Ver sección 2 |
| Métricas | `railway metrics -s <servicio>` | En el servicio de workers: 107 MB con un proceso |

Las ejecuciones largas de `git`, `gh`, `railway logs`, `pg_dump` y `curl` conviene lanzarlas en segundo plano con la salida a un archivo, por si la shell se cuelga.

### 12.2 Cuenta de administrador

- El seed crea el administrador **solo** si `SEED_ADMIN_EMAIL` y `SEED_ADMIN_PASSWORD` están definidas, y solo en `development` y `test`. **Nunca modifica una cuenta existente** (`admin user already exists: left unchanged`).
- En el despliegue real no había esas variables en Railway: el log decía `no admin created`, pero la base ya tenía un administrador de despliegues anteriores (`role = ADMIN`, creado el 5 de diciembre). Para saber si hay uno:
  `select email, role, is_active from users where role = 'ADMIN';`.
- La contraseña no se puede consultar en ningún sitio: la base solo guarda un hash Argon2id (parámetros por defecto de `argon2-cffi`, `app/modules/authentication/passwords.py`). Si se pierde, hay que restablecerla.
- **Restablecer la contraseña** (*verificado en Railway*): genera una clave aleatoria de 12 caracteres o más, calcula su hash con `argon2.PasswordHasher().hash(clave)` (por ejemplo `uv run --with argon2-cffi python3 script.py`) y ejecuta,
  con el proxy TCP de la base abierto y dentro de una transacción, `update users set password_hash = '<hash>', updated_at = now() where lower(email) = '<correo>' and role = 'ADMIN';` (debe dar `UPDATE 1`). Pasa el SQL por un archivo temporal con permisos 600 que borras al terminar;
  guarda la clave nueva en un archivo fuera de los repositorios (permisos 600) y entrégala por ese medio, no por chat. Comprueba el resultado con un inicio de sesión real por el frontend (`POST /api/v1/auth/login`: 200 con la clave nueva, 401 con una incorrecta) y cierra el proxy.
- Alternativa que no toca la base a mano: borrar el administrador viejo y definir `SEED_ADMIN_EMAIL` y `SEED_ADMIN_PASSWORD` (12 caracteres o más) para que el seed lo cree en el siguiente despliegue; la clave quedaría en las variables de Railway, así que quítalas después.
  No se probó.
