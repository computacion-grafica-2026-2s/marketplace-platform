# Fase 6a: Modelos de la base de datos y por qué existen así

Este documento explica las 21 tablas de la base de datos de Nexora (más `alembic_version`, que crea Alembic). Está escrito para quien llega nuevo y necesita responder "¿por qué esta columna?" sin leer el código.

**Fuentes.** El diseño original: [ERD base](../phase1/01-erd-core.md), [BOM, operaciones y DAG](../phase1/02-bom-operations-dag.md), [cotizaciones, pedidos y jobs](../phase1/03-quotations-orders-jobs.md), [máquinas de estado](../phase1/04-state-machines.md), [`schema.sql`](../phase1/schema.sql), [fase 2](../phase2/01-requirements-and-pricing.md), [fase 3](../phase3/01-backend-architecture.md), los [ADR](../adr/0001-postgresql-only-modular-monolith.md), el [registro de supuestos](../00-assumptions.md) y el [glosario](../01-glossary-and-conventions.md). El código real: los modelos SQLAlchemy y la migración `0001_initial_schema.py` de `marketplace-backend` (BE), y `scripts/seed.py`. Estado leído: BE en `main`, commit `e2773bf` (PR #25).

## Cómo leer las razones

Cada tabla indica de dónde sale su razón de ser:

- **Documentada:** la dice un documento (se cita) o un comentario del código (se cita el archivo).
- **Inferida:** no hay texto que la declare. Es la explicación más probable a partir de la forma del esquema. Está marcada como *(inferida)* y puede ser incorrecta.
- **Deuda o ambigüedad:** algo que el equipo debería revisar. Está marcada como *(deuda)*.

## Resumen: lo que hay que saber antes de las tablas

1. **Una sola migración.** El BE tiene solo `0001_initial_schema.py`. Su propio texto dice que reproduce `docs/phase1/schema.sql` sin `BEGIN/COMMIT` y que mantiene los mismos nombres de restricciones, índices y triggers. Comparé las líneas normalizadas (sin comentarios ni espacios) de la migración y de `schema.sql`: la única diferencia es el `COMMIT` final de `schema.sql`. No hay ninguna diferencia estructural entre el diseño y la base real. Los modelos SQLAlchemy declaran esos mismos nombres de restricciones (por ejemplo `material_prices_material_id_effective_from_key`).
2. **Reglas en la base, no solo en el código.** Estados válidos (`CHECK ... IN (...)`), cantidades no negativas, `reserved <= on_hand`, una orden por cotización, snapshots inmutables (triggers). Razón documentada: "Valid statuses: CHECK on every status column" en [`phase1/03`](../phase1/03-quotations-orders-jobs.md) y "Last line of defense against over-reservation" en [`phase2/03`](../phase2/03-confirmation-and-reservation.md).
3. **Un solo almacén, PostgreSQL.** Todo, incluida la cola de trabajos, vive en PostgreSQL ([ADR-001](../adr/0001-postgresql-only-modular-monolith.md)).
4. **Dinero y cantidades con `NUMERIC`.** Nunca coma flotante ([checklist de `phase1/01`](../phase1/01-erd-core.md)). Todas las fechas son `TIMESTAMPTZ`.
5. **Identificadores `UUID`** generados por la base (`gen_random_uuid()`).
6. **Módulos dueños de tablas.** Cada tabla pertenece a un módulo del monolito ([arquitectura](../phase3/01-backend-architecture.md)). La tabla de la sección siguiente indica el módulo y el archivo.

## Mapa de las 21 tablas

| # | Tabla | Módulo (archivo en el BE) | Para qué sirve, en una línea |
|---|---|---|---|
| 1 | `users` | users (`app/modules/users/models.py`) | Cuentas de clientes y administradores |
| 2 | `refresh_tokens` | authentication (`app/modules/authentication/models.py`) | Sesiones renovables, solo con hash |
| 3 | `products` | products (`app/modules/products/models.py`) | Catálogo: productos vendibles y componentes |
| 4 | `product_parameters` | products | Opciones configurables de cada producto |
| 5 | `product_components` | production (`app/modules/production/models.py`) | Qué componentes lleva un producto y cuántos |
| 6 | `production_operations` | production | Pasos de fabricación, ensamblaje, empaque y transporte |
| 7 | `operation_dependencies` | production | Aristas del DAG entre operaciones |
| 8 | `operation_component_inputs` | production | "Esta operación necesita un componente terminado" |
| 9 | `operation_materials` | production | Material que consume cada operación (fórmula) |
| 10 | `materials` | materials (`app/modules/materials/models.py`) | Materiales y su existencia |
| 11 | `material_prices` | materials | Historial de precios con vigencia |
| 12 | `pricing_parameters` | materials | Tarifas, margen, impuestos (historial con vigencia) |
| 13 | `transport_rates` | materials | Duración y precio de envío por destino |
| 14 | `inventory_reservations` | inventory (`app/modules/inventory/models.py`) | Material apartado por un pedido |
| 15 | `quotations` | quotations (`app/modules/quotations/models.py`) | La cotización con sus copias congeladas |
| 16 | `quotation_materials` | quotations | Materiales de una cotización, copiados |
| 17 | `confirmation_tokens` | orders (`app/modules/orders/models.py`) | Enlaces de confirmación, solo hash |
| 18 | `orders` | orders | Pedido confirmado, uno por cotización |
| 19 | `jobs` | infraestructura (`app/infrastructure/job_queue/models.py`) | Cola de trabajos en PostgreSQL |
| 20 | `email_logs` | notifications (`app/modules/notifications/models.py`) | Un registro por intento de envío de correo |
| 21 | `admin_audit_log` | materials | Bitácora de cambios hechos por administradores |

Verificación del conteo (ejecutar en la raíz de `marketplace-backend`; debe imprimir 21):

```sh
grep -rhc '__tablename__ = ' app/modules/*/models.py app/infrastructure/job_queue/models.py | paste -sd+ | bc
```

## Diagramas de relaciones

El esquema completo es ilegible en un solo diagrama, así que se divide en cuatro. Todas las claves foráneas son de la migración real. La cardinalidad `o|` marca una relación opcional (columna nula).

### 1. Identidad y catálogo

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "sesiones (CASCADE)"
    products ||--o{ product_parameters : "opciones (CASCADE)"
    products ||--o{ product_components : "padre (CASCADE)"
    products |o--o{ product_components : "componente reutilizable (RESTRICT, nulo si interno)"
```

### 2. Procedimiento de producción (BOM y DAG)

```mermaid
erDiagram
    products ||--o{ production_operations : "dueño (CASCADE)"
    product_components |o--o{ production_operations : "operación de componente interno (CASCADE)"
    production_operations ||--o{ operation_dependencies : "predecesora (CASCADE)"
    production_operations ||--o{ operation_dependencies : "sucesora (CASCADE)"
    production_operations ||--o{ operation_component_inputs : "requiere (CASCADE)"
    product_components ||--o{ operation_component_inputs : "componente terminado (CASCADE)"
    production_operations ||--o{ operation_materials : "consume (CASCADE)"
    materials ||--o{ operation_materials : "usado por (RESTRICT)"
```

### 3. Datos maestros de precios, existencias y reservas

```mermaid
erDiagram
    materials ||--o{ material_prices : "historial (RESTRICT)"
    users ||--o{ material_prices : "created_by (RESTRICT)"
    users ||--o{ pricing_parameters : "created_by (RESTRICT)"
    users ||--o{ admin_audit_log : "actor (RESTRICT)"
    orders ||--o{ inventory_reservations : "aparta (RESTRICT)"
    materials ||--o{ inventory_reservations : "apartado (RESTRICT)"
```

`transport_rates` no tiene claves foráneas: se consulta por país y región.

### 4. Cotizaciones, pedidos, trabajos y correos

```mermaid
erDiagram
    users ||--o{ quotations : "solicita (RESTRICT)"
    products ||--o{ quotations : "producto cotizado (RESTRICT)"
    quotations ||--o{ quotation_materials : "copia de materiales (CASCADE)"
    materials ||--o{ quotation_materials : "referencia (RESTRICT)"
    quotations ||--o{ confirmation_tokens : "enlaces (CASCADE)"
    quotations ||--o| orders : "se convierte en (UNIQUE, RESTRICT)"
    users ||--o{ orders : "realiza (RESTRICT)"
    quotations |o--o{ jobs : "procesamiento (CASCADE)"
    orders |o--o{ jobs : "seguimiento (CASCADE)"
    quotations |o--o{ email_logs : "sobre (SET NULL)"
    orders |o--o{ email_logs : "sobre (SET NULL)"
    jobs |o--o{ email_logs : "intentos (SET NULL)"
```

Regla general de borrado (documentada en el checklist de [`phase1/01`](../phase1/01-erd-core.md)): `CASCADE` para hijos que pertenecen al padre, `RESTRICT` para datos maestros referenciados. Las excepciones son `email_logs` (`SET NULL`, para conservar el rastro del correo aunque desaparezca la cotización, *inferida*) y `jobs` (`CASCADE`).

## Tablas de identidad

### `users`

- **Propósito.** Cuentas de clientes (`CUSTOMER`) y administradores (`ADMIN`). Cada cotización, pedido, precio y entrada de auditoría apunta a un usuario.
- **Columnas.** `email` y `password_hash` no nulos. `password_hash` guarda un hash (Argon2id o bcrypt según [`phase1/01`](../phase1/01-erd-core.md)), nunca la contraseña. `role` con `CHECK IN ('CUSTOMER','ADMIN')`, por defecto `CUSTOMER`. `is_active` es una desactivación suave. `updated_at` lo mantiene un trigger.
- **Restricciones.** Índice único `ux_users_email_lower` sobre `lower(email)`: el correo es único sin distinguir mayúsculas.
- **Razón (documentada).** "Login and delivery address" y "Soft disable" en `phase1/01`. Cotizaciones, pedidos, precios y auditoría referencian al usuario con `RESTRICT`, así que en la práctica se desactiva en vez de borrarse *(inferida)*.
- **Razón (inferida).** El índice sobre `lower(email)` evita cuentas duplicadas como `Ana@x.com` y `ana@x.com`.
- **Seed.** Solo en `development` y `test`, y solo si están definidas `SEED_ADMIN_EMAIL` y `SEED_ADMIN_PASSWORD`. Nunca modifica un administrador existente (`scripts/seed.py`, `_seed_admin`). Además el seed crea un usuario "System (PLACEHOLDER seed author)" inactivo, con un hash inutilizable, solo para firmar como `created_by` los precios y parámetros sembrados cuando no hay administrador (`_author`). *(deuda)* Ese usuario no aparece en el diseño de `phase1`.

### `refresh_tokens`

- **Propósito.** Permite renovar la sesión sin pedir la contraseña, y revocarla.
- **Columnas.** `token_hash BYTEA` único: SHA-256 del token. El token en claro solo existe en la cookie del cliente. `family_id` agrupa los tokens de un mismo inicio de sesión. `used_at` y `revoked_at` se llenan al rotar o cerrar sesión.
- **Restricciones.** `CHECK (expires_at > created_at)`. Índices en `user_id` y `family_id`. `user_id` con `ON DELETE CASCADE`.
- **Razón (documentada).** Comentario del modelo: "Only the SHA-256 hash of a refresh token is stored. A reused (already replaced) token revokes its whole family." Si alguien presenta un token ya rotado, se asume robo y se revoca toda la familia. Con solo el hash, una filtración de la base no permite iniciar sesión.

## Catálogo

### `products`

- **Propósito.** El catálogo. Un producto `SELLABLE` aparece en el panel y se cotiza. Un producto `COMPONENT` es un subproducto reutilizable (por ejemplo una silla) que no se compra solo.
- **Columnas.** `code` único y estable (por ejemplo `MUSIC_BOX_3D`). `product_type` con `CHECK IN ('SELLABLE','COMPONENT')`. `inventor_template_id` e `inventor_template_version` identifican la plantilla del modelo 3D. `is_active` oculta productos sin borrarlos.
- **Restricciones.** `CHECK (product_type = 'COMPONENT' OR inventor_template_id IS NOT NULL)`: todo producto vendible tiene plantilla.
- **Razón (documentada).** `inventor_template_id` es un "logical template id resolved by the CAD worker allowlist. Never a path" (comentario del modelo y `phase1/01`). Guardar un identificador lógico y no una ruta evita que un dato de la base se convierta en una ruta de archivo.
- **Con el catálogo 3D.** [ADR-004](../adr/0004-prebuilt-3d-catalog.md) decide "un producto por plantilla" y reutiliza esa misma columna: `template_id` vale `music-box`, `exterior-study`, `interior-study` o `drone-chassis`. El nombre de la columna dice "inventor" por herencia del diseño original con Autodesk Inventor *(deuda de nombre)*.
- **Retiro.** El seed no borra los productos de versiones anteriores: los marca `is_active = false` (`RETIRED_PRODUCT_CODES`). Razón documentada en el código: "They are kept (quotations may reference them) but hidden from the public endpoints". Las cotizaciones los referencian con `RESTRICT`.

### `product_parameters`

- **Propósito.** Define qué puede elegir el cliente de cada producto, para que el formulario del frontend, la validación del backend y las fórmulas partan de la misma definición.
- **Columnas.** `name` es la clave estable usada en el JSON de configuración y en las fórmulas, con `CHECK (name ~ '^[a-z][a-z0-9_]*$')`. `display_name` es la etiqueta. `inventor_parameter_name` es el nombre del parámetro en el modelo 3D ("mapping defined once, here"). `data_type` con `CHECK IN ('NUMBER','INTEGER','ENUM','BOOLEAN')`. `default_value` y `options` son `JSONB`. `min_value`, `max_value`, `step_value` son `NUMERIC(18,4)`.
- **Restricciones.** Único `(product_id, name)`. `min <= max`. `step > 0`. Si es `ENUM`, `options` debe ser un arreglo JSON. Solo `NUMBER` e `INTEGER` pueden tener mínimo, máximo y paso. `ON DELETE CASCADE` desde `products`: los parámetros mueren con el producto.
- **Cómo se modelan los parámetros ENUM con modelo 3D.** Documentado en `phase1/01` y [ADR-004](../adr/0004-prebuilt-3d-catalog.md):
  1. El parámetro tiene `data_type = 'ENUM'` y `options = [{"value": "...", "label": "..."}]`. El `value` es lo que se guarda en la cotización y lo que usa el manifiesto del catálogo 3D. Comentario del seed: "The option values are strings and exactly those of the 3D catalog manifest".
  2. ADR-004 declara: "Customer options are ENUM parameters of the product" y "A combination without an entry is an explicit error". El catálogo es finito (15 cajas musicales, 36 combinaciones de mesa exterior). Por eso no hay medidas libres: cada opción nueva multiplica las combinaciones.
  3. En las fórmulas, cada opción es un booleano `p.<parámetro>_<opción>` (verdadero solo para la elegida). Es lo que usan `condition_expr` y `quantity_formula`, por ejemplo `condition_expr = 'p.tamano_pequeno'` y `0.03 * p.tamano_pequeno + 0.05 * p.tamano_mediano`. Fuente: comentario de `app/modules/production/domain/formula.py` (el parámetro `p.<parámetro>` solo no es un valor). *(deuda)* Esta regla no está en la gramática de [`phase1/02`](../phase1/02-bom-operations-dag.md), que solo habla de `p.<nombre>`. El diseño no refleja el código aquí.
  4. El precio por opción se obtiene con esas fórmulas: el seed pone una operación por opción (por ejemplo "Corte y fresado (pequeña)") con `condition_expr` que la activa.
- **Seed.** Se crea completo la primera vez. Si ya existe, el seed solo actualiza `inventor_parameter_name` y agrega opciones ENUM nuevas al final (`_merge_missing_options`). Etiquetas, orden, valores por defecto y límites no se tocan, salvo con `--refresh-parameters`.

## Procedimiento de producción: BOM y DAG

Pregunta de fondo: ¿por qué un grafo y no una lista de pasos? Documentado en [`phase1/02`](../phase1/02-bom-operations-dag.md) y [`phase2/02`](../phase2/02-scheduling-engine.md): la fecha de entrega sale de la ruta crítica del grafo (operaciones en paralelo no se suman), no de la suma de duraciones. Sumar daría una fecha demasiado lejana cuando dos pasos pueden hacerse a la vez. Las duraciones por etapa de `quotations` se "derivan del grafo, no se suman" (`phase1/03`).

### `product_components`

- **Propósito.** Declara qué componentes lleva un producto y cuántas copias.
- **Columnas.** `parent_product_id` (`CASCADE`). `component_product_id` (`RESTRICT`) es nulo cuando el componente es **interno** (existe solo dentro de ese padre). Si no es nulo, apunta a un producto `COMPONENT` **reutilizable**. `quantity_formula` (por defecto `'1'`) es una expresión restringida.
- **Restricciones.** Único `(parent_product_id, name)`. `CHECK (component_product_id IS NULL OR component_product_id <> parent_product_id)`: un producto no se contiene a sí mismo directamente. La regla V7 (sin ciclos indirectos) la valida el código, no la base.
- **Razón (documentada).** "Ownership rule (no duplicated BOM source)": un componente reutilizable es un producto con sus propias operaciones y materiales. La multiplicidad multiplica la demanda de material, **no** la duración (D-02 en [supuestos](../00-assumptions.md)): la capacidad de manufactura no tiene límite en la primera versión.
- **Estado actual.** El `CATALOG` del seed vigente no declara componentes (no hay `ComponentSpec` en uso), así que esta tabla y `operation_component_inputs` quedan vacías con el seed actual. Los códigos retirados `TABLE` y `CHAIR` en `RETIRED_PRODUCT_CODES` sugieren que seeds anteriores sí las llenaron *(inferida)*. Verificado leyendo `scripts/seed.py`.

### `production_operations`

- **Propósito.** Un paso del procedimiento: fabricar, ensamblar, empacar, transportar.
- **Columnas.** `product_id` es el dueño (`CASCADE`). `product_component_id` solo se llena para operaciones de un componente interno. `operation_type` con `CHECK IN ('FABRICATION','ASSEMBLY','PACKAGING','TRANSPORTATION')`. `duration_source` con `CHECK IN ('FIXED','TRANSPORT_RATE')`. `duration_days NUMERIC(8,2)` admite nulo. `condition_expr` es una condición booleana opcional. `sequence_hint` es "Presentation only, never used for scheduling" (comentario del modelo).
- **Restricciones.** `duration_days >= 0`. `CHECK (duration_source <> 'TRANSPORT_RATE' OR (operation_type = 'TRANSPORTATION' AND duration_days IS NULL))`: solo el transporte toma su duración de `transport_rates`.
- **Razones (documentadas).**
  - `duration_days` nulo significa **desconocida, nunca cero** (D-01 y comentario del código). Una duración desconocida vuelve `UNAVAILABLE` el estimado de entrega en lugar de inventar una fecha.
  - No existe el tipo `PROCUREMENT` (compras). Se genera por cotización según el faltante y el tiempo de entrega del material (D-03): depende de las existencias del momento. `phase1/02` dice que esto "differs from the source plan's list ... and is deliberate".
  - `condition_expr` decide si la operación aplica a esa configuración. Una operación omitida se quita del grafo y sus aristas se reconectan.

### `operation_dependencies`

- **Propósito.** Las aristas del DAG: la operación predecesora debe terminar antes que la sucesora.
- **Restricciones.** Único `(predecessor, successor)`. `CHECK (predecessor <> successor)`: sin auto-aristas (regla V1). Ambas claves con `CASCADE`: borrar una operación borra sus aristas. Índice en `successor_operation_id`.
- **Razón (documentada).** Los ciclos más largos (V2) los detecta el validador con el algoritmo de Kahn al guardar el procedimiento y al cotizar; la base solo cubre el caso trivial porque un CHECK no puede recorrer un grafo.

### `operation_component_inputs`

- **Propósito.** Expresa "esta operación necesita que un componente completo esté terminado" sin enlazar operaciones de productos distintos.
- **Restricciones.** Único `(operation_id, product_component_id)`, ambas `CASCADE`.
- **Razón (documentada).** La regla V4 prohíbe aristas directas entre productos. Esta tabla las reemplaza: significa "todas las operaciones terminales del producto del componente deben terminar primero" (`phase1/02`). Docstring del modelo: "An operation may require a whole component to be finished (all its terminal operations)".

### `operation_materials`

- **Propósito.** Qué material consume una operación y cuánto.
- **Columnas.** `quantity_formula` (no nula) en la unidad del material, para **una** unidad del componente dueño.
- **Restricciones.** Único `(operation_id, material_id)`. `material_id` con `RESTRICT` (no se borra un material en uso).
- **Razón (documentada).** "A material appears in the BOM only through an operation. Product-level material totals are always derived, never stored." Evita tener dos listas de materiales que se desincronizan. Los materiales del producto salen de sumar `fórmula × multiplicidad del componente` por operación activa ([`phase2/01`](../phase2/01-requirements-and-pricing.md)).
- **Por qué fórmulas y no números fijos.** Documentado: la cantidad depende de la configuración (por ejemplo madera por tamaño). Las fórmulas usan un lenguaje restringido con un analizador propio, nunca `eval` (`phase1/02`).

## Datos maestros: materiales, precios, tarifas

### `materials`

- **Propósito.** El material y su existencia física.
- **Columnas.** `code` único. `unit` unidad de medida de cantidades y precios. `on_hand_quantity` existencia física. `reserved_quantity` cantidad apartada por pedidos activos. `procurement_lead_time_days NUMERIC(8,2)` nulo si se desconoce ("NULL = unknown lead time (never treated as zero)").
- **Restricciones.** `on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`, plazo `>= 0` o nulo.
- **Razón del contador `reserved_quantity` (documentada).** "A maintained counter so that the confirmation transaction can lock one row per material and check availability. Reservation rows remain the audit source." Disponible = `on_hand - reserved`. Existe una consulta de conciliación: `reserved_quantity` debe ser igual a la suma de reservas `ACTIVE` del material (`phase1/01`, `phase2/03`).
- **Un solo almacén (A-05).** Las cantidades están directamente en `materials`. Una futura tabla `inventory_locations` las sacaría de aquí.
- **Seed.** El seed crea el material con su existencia y plazo la primera vez. Si ya existe, **no toca existencias ni nombres** (ver sección del seed).

### `material_prices`

- **Propósito.** Historial de precios por material con fecha de vigencia.
- **Columnas.** `unit_price NUMERIC(18,4) >= 0`. `currency CHAR(3)` con `CHECK ~ '^[A-Z]{3}$'`. `effective_from TIMESTAMPTZ`. `created_by` (usuario, `RESTRICT`). `note`.
- **Restricciones.** Único `(material_id, effective_from)`. Índice `(material_id, effective_from DESC)`.
- **Razón (documentada).** Solo se inserta, nunca se actualiza. El precio vigente es la fila con mayor `effective_from <= now()`. Así una cotización puede explicarse con el precio que existía entonces, y quien cambió el precio queda registrado. La cotización además copia el precio usado en `quotation_materials.unit_price`.
- **Seed.** Usa `INSERT ... ON CONFLICT DO NOTHING` con vigencia `2000-01-01` y marca `PLACEHOLDER price`: nunca reemplaza un precio que ya existe.

### `pricing_parameters`

- **Propósito.** Parámetros clave/valor de la fórmula de precio: tarifas por día de mano de obra, gastos generales, margen, impuestos.
- **Columnas.** `key` (por ejemplo `labor_rate_per_day.FABRICATION`), `value NUMERIC(18,6)`, `unit`, `description`, `effective_from`, `created_by`.
- **Restricciones.** Único `(key, effective_from)`. Índice `(key, effective_from DESC)`.
- **Razón (documentada).** Mismo patrón solo-inserción con vigencia que `material_prices`. Supuesto A-03: el negocio no ha dado valores, así que "No values invented" y la estructura existe con parámetros de valor cero. *(diferencia)* El diseño decía valor 0 para todos; el seed real pone tarifas de mano de obra de ejemplo (20, 20 y 10 USD por día) y deja en 0 gastos generales, margen e impuestos. Todos están marcados `PLACEHOLDER`.

### `transport_rates`

- **Propósito.** Cuánto tarda y cuánto cuesta enviar a un destino.
- **Columnas.** `country_code CHAR(2)` (`^[A-Z]{2}$`). `region_code` opcional. `duration_days` y `price` pueden ser nulos ("NULL = unknown, which yields 'estimate unavailable'"). `currency`. `is_active`.
- **Restricciones.** Índice único `ux_transport_rates_dest` sobre `(country_code, COALESCE(region_code, ''))`. El `COALESCE` es necesario porque en PostgreSQL varios `NULL` no chocan en un índice único, y sin él se podrían repetir tarifas por país *(inferida)*.
- **Razón (documentada, A-07).** Tabla mantenida por el administrador. Orden de búsqueda: país y región exactos, luego país por defecto, luego "estimado no disponible". Una fila faltante nunca se interpreta como 0 días.
- **Seed.** Una sola fila: `CO` sin región (3 días, 15.00 USD), solo si no existe. *(diferencia)* `phase1/03` hablaba de "destinos de ejemplo".

## Cotizaciones y pedidos

### `quotations`

- **Propósito.** La cotización que se entrega al cliente: qué configuró, cuánto cuesta, cuándo llegaría y hasta cuándo vale.
- **Columnas de entrada.** `configuration` (`JSONB`, valores normalizados y validados), `destination` (`JSONB`), `destination_country_code` y `destination_region_code` (llaves de búsqueda de transporte).
- **Columnas de copia congelada (snapshots).** `production_schedule_snapshot`, `pricing_snapshot`, `assumptions_snapshot`, todos `JSONB` nulos hasta calcular.
- **Columnas derivadas.** `procurement_duration`, `fabrication_duration`, `assembly_duration`, `packaging_duration`, `transportation_duration`, `estimated_total_duration` (días hábiles, `NUMERIC(8,2)`), `estimate_status` (`PENDING`, `AVAILABLE`, `UNAVAILABLE`), `estimated_delivery_date`, `total_price`, `currency`, `validity_days`, `expires_at`, `failure_reason`, `sent_at`, `completed_at`.
- **Restricciones.** `status` con 10 valores. `total_price >= 0`. `validity_days > 0`. `expires_at > created_at`. Si `estimate_status = 'AVAILABLE'`, `estimated_delivery_date` no puede ser nulo. Índices: `(user_id, created_at DESC)` para el historial, `status`, `product_id` y el parcial `ix_quotations_expiry_open (expires_at) WHERE status IN ('SENT','SENDING_EMAIL')`, que acelera el barrido de expiración.
- **Por qué se copian datos en los snapshots (documentado).**
  - Principio de `phase2/01`: la calculación "copies what it used into the snapshots". `pricing_snapshot` guarda líneas, cada parámetro con su `effective_from`, cada precio de material, moneda y redondeo. `production_schedule_snapshot` guarda el grafo expandido, duraciones, ES/EF, ruta crítica, calendario y desconocidos. `assumptions_snapshot` guarda días de validez, calendario laboral, banderas de política (A-06, A-08) y valores de respaldo.
  - Motivo: los precios, existencias, tarifas y supuestos cambian después. Si la cotización leyera los datos vivos, el precio ofrecido al cliente cambiaría solo, y al confirmar el cliente "is accepting the quoted offer" (`phase2/03`): no se recalcula nada. El snapshot hace que la cotización sea reproducible y auditable.
  - Los precios y la cantidad requerida salen del snapshot; **solo las existencias se vuelven a leer en vivo** al confirmar.
- **Inmutabilidad (documentada y verificada en la migración).** El trigger `trg_quotations_snapshot_guard` rechaza cambios en `configuration`, `destination`, los tres snapshots, `total_price`, `currency`, `expires_at` y `estimated_delivery_date` cuando el estado anterior es `GENERATING_CAD`, `GENERATING_PDF`, `SENDING_EMAIL`, `SENT`, `ACCEPTED` o `EXPIRED`. El cálculo escribe todo mientras el estado es `CALCULATING`. Comentario del modelo: "Snapshot columns are immutable once the status passes CALCULATING".
- **Por qué hay columnas derivadas (documentada).** Las duraciones por etapa se guardan como columnas, además del snapshot, porque el correo y las listas las muestran directamente ("Derived summary columns"). *(inferida)* también evita abrir el JSON para listar.
- **Estados.** Ver la sección [Estados de cotización y pedido](#estados-de-cotización-y-pedido).
- **No se guarda el PDF.** Los PDF son temporales: "`quotation_documents` is intentionally absent" (`phase1/03`).

### `quotation_materials`

- **Propósito.** Una fila por material de una cotización, con lo que se usó en el cálculo.
- **Columnas de copia.** `material_code`, `material_name`, `unit`, `unit_price` copian los valores del momento. `required_quantity` es la demanda agregada. `stock_available_quantity` es la existencia asumida al cotizar. `planned_stock_quantity` es `min(required, available)`. `missing_quantity` es el faltante. `procurement_lead_time_days` y `subtotal`.
- **Restricciones.** Único `(quotation_id, material_id)`. Todas las cantidades `>= 0`. `CHECK (planned_stock_quantity + missing_quantity = required_quantity)`. `quotation_id` con `CASCADE`, `material_id` con `RESTRICT`.
- **Razón (documentada).** Existe aparte de `pricing_snapshot` para poder **consultar y unir** por material al confirmar (se bloquean los materiales por id y se verifica la existencia) sin interpretar JSON *(inferida para la parte de consulta)*. Las cifras de existencia son informativas: "The informational stock numbers never change stock".
- **Inmutabilidad.** El trigger `trg_quotation_materials_guard` (antes de `UPDATE` o `DELETE`) rechaza el cambio si la cotización no está en `PENDING` ni `CALCULATING`.
- *(deuda)* El trigger no cubre `INSERT`: una fila nueva podría agregarse a una cotización ya enviada. *(deuda)* `phase1/03` dice en un lugar "immutable after `SENT`" y en otro "once the quotation leaves `PENDING`/`CALCULATING`". El trigger real implementa la segunda.

### `confirmation_tokens`

- **Propósito.** El enlace de confirmación que llega por correo. Pasar de `SENT` a `ACCEPTED` exige un token válido.
- **Columnas.** `token_hash BYTEA` único. `expires_at`. `used_at`. `revoked_at`. `last_outcome` con `CHECK IN ('CONFIRMED','REJECTED_EXPIRED','REJECTED_STOCK','REJECTED_STATUS')`.
- **Por qué solo el hash (documentada).** Comentario del modelo y de `app/modules/orders/tokens.py`: el token es de 32 bytes aleatorios (256 bits, URL-safe). "The raw token only appears in the email." Solo se guarda `SHA-256(token)`. Con el hash de un token tan aleatorio no se puede reconstruir el enlace, así que una filtración de la base no da acceso a confirmar pedidos. La búsqueda hashea el token presentado y consulta el índice único, de modo que la aplicación no compara secretos.
- **Por qué el índice único parcial (documentada).** `ux_confirmation_tokens_live` es único sobre `(quotation_id) WHERE revoked_at IS NULL`: "At most one live token per quotation". Cuando se reenvía el correo se revoca el token vigente y se emite uno nuevo (`revoke_and_issue`). Así un enlace viejo reenviado deja de servir y nunca hay dos enlaces válidos para la misma cotización. La base lo garantiza aunque dos procesos reintenten a la vez.
- **Observación (inferida).** Un token usado conserva `revoked_at = NULL` (solo se llena `used_at`), así que sigue ocupando el lugar del token vivo. Es coherente porque una cotización `ACCEPTED` ya no emite tokens nuevos.
- **`last_outcome` (documentada).** Registra el último intento, porque tras un rechazo no existe pedido (política A-06) y de otro modo no quedaría rastro.
- **`expires_at` (D-06).** Vence igual que la cotización. Cada confirmación además comprueba `expires_at` de la cotización: el barrido solo ordena estados.
- **GET y POST.** La vista previa (GET) no cambia nada, para que los escáneres de correo que abren enlaces no reserven existencias ([`phase2/03`](../phase2/03-confirmation-and-reservation.md)). El POST exige además la sesión del dueño de la cotización (D-09). El código lo cumple: `confirmation.confirm` recibe `user_id` y trata una cotización ajena como token desconocido.

### `orders`

- **Propósito.** El pedido creado al confirmar una cotización.
- **Columnas.** `quotation_id` único (`RESTRICT`), `user_id`, `status` con `CHECK IN ('CONFIRMED','RESERVATION_FAILED','IN_PRODUCTION','COMPLETED','CANCELLED')`, `confirmed_at`, `cancelled_at`, `completed_at`.
- **Razón del `UNIQUE (quotation_id)` (documentada).** Comentario del modelo: "unique: idempotency guard (one order per quotation)". Si el cliente hace doble clic o dos procesos confirman a la vez, la base impide el segundo pedido, y el segundo intento devuelve el pedido existente.
- **Índices.** `(user_id, created_at DESC)` para el historial del cliente, y `status` para el panel del administrador.
- **`RESERVATION_FAILED`.** El estado existe en el CHECK pero ningún camino del código lo usa (ver [diferencias](#diferencias-entre-el-diseño-original-y-el-código)).

## Existencias reservadas

### `inventory_reservations`

- **Propósito.** El material apartado por un pedido, una fila por material.
- **Columnas.** `order_id` y `material_id` (`RESTRICT`), `quantity NUMERIC(18,4) > 0`, `status` con `CHECK IN ('ACTIVE','RELEASED','CONSUMED','EXPIRED')`, `reserved_at`, `released_at`, `consumed_at`.
- **Restricciones e índices.** Único `(order_id, material_id)`. Índice parcial `ix_reservations_material_active (material_id) WHERE status = 'ACTIVE'`, que hace barata la conciliación contra `materials.reserved_quantity`.
- **Por qué es una tabla aparte (documentada en parte).**
  - `phase1/01`: el contador `materials.reserved_quantity` sirve para bloquear una fila por material y verificar disponibilidad, pero "Reservation rows remain the audit source". El contador dice cuánto hay apartado; las filas dicen **por qué pedido** y en qué estado.
  - Sin la tabla no se podría devolver el material de un pedido concreto al cancelarlo (`RELEASED`) ni consumirlo al completarlo (`CONSUMED`). El pedido y sus reservas tienen ciclos de vida distintos y la cantidad es por material.
  - La conciliación (`reserved_quantity = SUM(ACTIVE)`) detecta errores del contador.
- **Se crea solo dentro de la transacción de confirmación**, junto con la actualización de `materials.reserved_quantity` y el pedido (todo o nada, ver [`phase2/03`](../phase2/03-confirmation-and-reservation.md)).
- **`EXPIRED`.** Permitido por el CHECK pero reservado para una política futura de vencimiento. El código no lo entra (ver diferencias).

## Cola de trabajos y correos

### `jobs`

- **Propósito.** La cola de trabajos en segundo plano: calcular la cotización, generar el PDF, enviar correos, limpiar archivos temporales, expirar cotizaciones.
- **Columnas.** `job_type` con 6 valores (`CALCULATE_QUOTATION`, `GENERATE_CAD_PDF`, `SEND_QUOTATION_EMAIL`, `CLEANUP_TEMP_PDF`, `EXPIRE_QUOTATIONS`, `SEND_ORDER_CONFIRMATION_EMAIL`). `worker_type` `BACKEND` o `CAD`. `status` (`PENDING`, `PROCESSING`, `SUCCEEDED`, `FAILED`, `DEAD`). `idempotency_key` único. `payload` y `result` `JSONB`. `attempts`, `max_attempts` (por defecto 5), `available_at`, `locked_at`, `locked_by`, `last_error`, `completed_at`. `quotation_id` y `order_id` opcionales (`CASCADE`).
- **Restricciones.** `attempts >= 0`, `max_attempts > 0`, `CHECK (status <> 'PROCESSING' OR (locked_at IS NOT NULL AND locked_by IS NOT NULL))`: un trabajo en proceso siempre tiene dueño.
- **Índices.** `ix_jobs_claim (worker_type, available_at) WHERE status = 'PENDING'` para tomar el siguiente trabajo. `ix_jobs_stuck (locked_at) WHERE status = 'PROCESSING'` para recuperar trabajos atascados.
- **Por qué la cola vive en PostgreSQL (documentada, [ADR-001](../adr/0001-postgresql-only-modular-monolith.md)).** "No Redis, RabbitMQ, Kafka or second database." La tabla da reclamo atómico (`FOR UPDATE SKIP LOCKED`), reintentos y auditoría "in the same transaction as business data". Consecuencia: crear una cotización y su primer trabajo, o un pedido y su correo, son una sola transacción (patrón outbox). Costo aceptado: el rendimiento de la cola lo limita PostgreSQL, "sufficient for a four-product quotation workload".
- **Por qué `idempotency_key` único (documentada).** Por ejemplo `calc:{quotation_id}:{run}` o `order-email:{order.id}`. Encolar dos veces es inofensivo y una recalculación usa otra clave.
- **Por qué `worker_type` (documentada).** Los workers reclaman solo su tipo; el de CAD corre en otro proceso.
- **Reintentos.** Backoff exponencial con jitter, con política por tipo de trabajo (`app/infrastructure/job_queue/policy.py`; por ejemplo 3 intentos para calcular y 6 para correos). El tiempo de bloqueo es 10 minutos, 30 para CAD. `enqueue` escribe `max_attempts` desde esa política, así que el valor por defecto 5 de la columna solo se usaría en un `INSERT` que no pase por `enqueue`. El encolado usa `ON CONFLICT DO NOTHING` sobre `idempotency_key`.

### `email_logs`

- **Propósito.** Un registro por intento de envío de correo.
- **Columnas.** `recipient`, `message_type` (`QUOTATION` o `ORDER_CONFIRMATION`), `delivery_mode` (`ATTACHMENT` o `DOWNLOAD_LINK`), `status` (`PENDING`, `ACCEPTED`, `FAILED`), `attempt > 0`, `provider_message_id`, `accepted_at`, `error_details`. `quotation_id`, `order_id` y `job_id` opcionales con `ON DELETE SET NULL`.
- **Razones (documentadas).**
  - Una fila `PENDING` se escribe antes de llamar al proveedor y se marca `ACCEPTED` o `FAILED` después (docstring de `app/modules/notifications/repository.py`). La llamada al proveedor ocurre fuera de una transacción de base de datos.
  - `ACCEPTED` significa que el proveedor aceptó el mensaje, "not proof of inbox delivery".
  - `delivery_mode` registra si el PDF fue adjunto o por enlace de descarga (A-10: límite de adjunto).
  - `error_details` es texto corto y seguro (máximo 500 caracteres): "no secrets or personal data". El destinatario puede estar en la tabla pero no debe aparecer en logs de aplicación.
- **Razón (inferida).** Sirve para soporte ("¿le llegó el correo a esta persona?") y para evitar reenviar un correo ya aceptado (`find_accepted` existe en el repositorio).

### `admin_audit_log`

- **Propósito.** Bitácora de cambios hechos por administradores.
- **Columnas.** `actor_user_id` (`RESTRICT`), `action`, `entity_type`, `entity_id` (texto), `before_value` y `after_value` (`JSONB`), `created_at`.
- **Índice.** `ix_audit_entity (entity_type, entity_id, created_at DESC)` para ver el historial de una entidad.
- **Razón (documentada).** [`phase3/04`](../phase3/04-reliability-and-security-policy.md): "Every admin write inserts an `admin_audit_log` row with before and after values". Se escribe en la misma transacción que el cambio (docstring de `app/modules/materials/audit.py`: "Append-only, in the caller's transaction"), así que no puede existir el cambio sin su rastro ni al revés.
- **Qué registra hoy (código).** Cambios de precios de materiales, parámetros de precio, tarifas de transporte, existencias (`STOCK_ADJUSTED`), productos, parámetros, componentes y operaciones, estado de pedidos (`ORDER_STATUS_CHANGED`), recálculo de cotizaciones (`QUOTATION_RECALCULATION_REQUESTED`) y reintento de trabajos (`JOB_RETRIED`).
- **`entity_id` es `TEXT` (inferida).** Probablemente para admitir entidades cuya clave no sea un UUID. No hay comentario que lo explique.
- **Por qué vive en el módulo `materials` (documentada).** [`phase3/01`](../phase3/01-backend-architecture.md) asigna `admin_audit_log` a `materials`, aunque otros módulos escriben en ella a través de `materials.audit`.

## Estados de cotización y pedido

El diseño está en [`phase1/04-state-machines.md`](../phase1/04-state-machines.md). Comparé los diagramas con el código.

| Entidad | Valores en el CHECK | ¿Coincide el código con el diseño? |
|---|---|---|
| Cotización | `PENDING`, `CALCULATING`, `GENERATING_CAD`, `GENERATING_PDF`, `SENDING_EMAIL`, `SENT`, `ACCEPTED`, `EXPIRED`, `FAILED`, `REQUIRES_REVIEW` | **Sí.** `app/modules/quotations/state_machine.py` tiene `TRANSITIONS` con exactamente las flechas del diagrama (incluidas `SENDING_EMAIL → EXPIRED` y `REQUIRES_REVIEW → CALCULATING`). Terminales: `ACCEPTED`, `EXPIRED`, `FAILED`. Cualquier otro cambio lanza `IllegalTransitionError`. |
| Pedido | `CONFIRMED`, `RESERVATION_FAILED`, `IN_PRODUCTION`, `COMPLETED`, `CANCELLED` | **Parcial.** `CONFIRMED → IN_PRODUCTION/CANCELLED` y `IN_PRODUCTION → COMPLETED/CANCELLED` coinciden (`app/modules/orders/admin.py`). Las flechas desde `RESERVATION_FAILED` del diagrama (`→ CANCELLED`, `→ CONFIRMED`) **no** están implementadas: en el código `RESERVATION_FAILED` no tiene salidas, porque la política de revisión no está implementada. |
| Reserva | `ACTIVE`, `RELEASED`, `CONSUMED`, `EXPIRED` | **Parcial.** `ACTIVE → RELEASED` (cancelar) y `ACTIVE → CONSUMED` (completar) están en el código. `EXPIRED` no se usa, igual que dice el diseño ("allowed by the schema but not used in the first release"). |
| Trabajo | `PENDING`, `PROCESSING`, `SUCCEEDED`, `FAILED`, `DEAD` | **No comprobado transición por transición.** Verifiqué que existen el reclamo con `SKIP LOCKED`, la recuperación de atascados y la política de reintentos, y que los valores del CHECK coinciden con el diagrama. |

## Qué llena el seed y qué llena el usuario o el sistema

El seed (`python -m scripts.seed`) es idempotente. Los datos de referencia (productos y parámetros) se cargan en cualquier entorno. Los datos de muestra solo en `development` y `test` (`SAMPLE_DATA_ENVIRONMENTS`); en otro entorno `seed_sample_data` lanza `SeedError`. Todo valor sembrado está marcado `PLACEHOLDER`.

| Tabla | ¿Quién la llena? | Detalle |
|---|---|---|
| `users` | Seed (solo dev/test), usuarios | Administrador de ejemplo si hay `SEED_ADMIN_*`; usuario "System" inactivo como autor. Los clientes se registran por la API |
| `refresh_tokens` | Sistema | Al iniciar sesión y rotar |
| `products` | **Seed** (todos los entornos) | 6 productos vendibles. Los 11 códigos antiguos se marcan inactivos |
| `product_parameters` | **Seed** (todos los entornos) | Ver política de no pisar abajo. Edita también el administrador |
| `product_components` | Seed (hoy vacío), administrador | El `CATALOG` vigente no declara componentes |
| `production_operations` | Seed (dev/test), administrador | Un procedimiento por producto vendible |
| `operation_dependencies` | Seed (dev/test), administrador | |
| `operation_component_inputs` | Seed (dev/test, hoy sin uso), administrador | |
| `operation_materials` | Seed (dev/test), administrador | |
| `materials` | Seed (dev/test), administrador | 24 materiales de ejemplo con existencia y plazo |
| `material_prices` | Seed (dev/test), administrador | Un precio por material, vigente desde 2000-01-01 |
| `pricing_parameters` | Seed (dev/test), administrador | 6 parámetros |
| `transport_rates` | Seed (dev/test), administrador | Solo `CO` |
| `inventory_reservations` | Sistema | Al confirmar un pedido y al cambiar su estado |
| `quotations` | Cliente (crea), sistema (calcula) | |
| `quotation_materials` | Sistema | Durante el cálculo |
| `confirmation_tokens` | Sistema | Al preparar el correo de la cotización |
| `orders` | Cliente (confirma), administrador (estado) | |
| `jobs` | Sistema | |
| `email_logs` | Sistema | Un registro por intento |
| `admin_audit_log` | Sistema, al escribir un administrador | |

### Por qué el seed no pisa precios ni existencias

Razón documentada en el encabezado de `scripts/seed.py` (PR #25 del BE, "Seed no pisa decisiones del equipo"): "Stock, prices, rates and parameters are created when missing and never overwritten (they belong to the admin once they exist)". El seed corre en cada despliegue. Si pisara los valores, cada despliegue borraría los precios y existencias que el equipo corrigió por la API de administración. La política concreta:

| Dato | Si no existe | Si ya existe |
|---|---|---|
| Producto | Se crea completo | Solo sigue al seed `product_type`, `inventor_template_id` e `inventor_template_version` (ligan la fila con el modelo 3D). `name`, `description`, `category` e `is_active` son del equipo y no se tocan (salvo el retiro) |
| Parámetro | Se crea completo | Solo `inventor_parameter_name` y las opciones ENUM nuevas. Todo lo demás queda, salvo `--refresh-parameters` |
| Material | Se crea con existencia y plazo | No se toca |
| Precio y parámetro de precio | `INSERT ... ON CONFLICT DO NOTHING` | No se reemplazan |
| Tarifa `CO` | Se crea | No se toca |
| Administrador | Se crea si hay variables | Nunca se modifica |
| Operaciones, dependencias y fórmulas | Se crean | **Siguen al seed**: se actualizan y se borran las listadas como obsoletas (`STALE_*`, `LEGACY_OPERATION_NAMES`) |

*(deuda)* Esa última fila es una excepción a la regla de no pisar: si el administrador edita una operación del seed por la API, el siguiente seed puede revertirla. El encabezado del seed lo declara ("Operations and their links follow the seed values like the catalog does"), pero el equipo debería decidirlo conscientemente.

## Diferencias entre el diseño original y el código

Lo que sigue lo verifiqué leyendo el código y los documentos; no es una lista exhaustiva de todo el BE.

1. **Esquema y migración idénticos.** Sin diferencias de estructura entre `schema.sql` y `0001_initial_schema.py` (solo `BEGIN/COMMIT` y la envoltura de Python).
2. **Sin datos de referencia en la migración.** `phase1/03` dice que los datos de referencia (estados, roles, tipos de operación) "are part of migrations". La migración no tiene ningún `INSERT`; esos valores viven en los `CHECK`.
3. **Seed distinto del descrito.** `phase1/03` describe 4 productos vendibles más componentes, parámetros de precio en 0 y tarifas de "destinos de ejemplo", y el administrador solo en desarrollo. El seed real tiene 6 productos 3D, ningún componente, tarifas de mano de obra distintas de 0, una sola tarifa (`CO`), y el administrador en `development` y `test`.
4. **Usuario "System".** El seed crea un usuario inactivo como autor de precios. El diseño no lo menciona.
5. **ENUM como booleanos en fórmulas.** `p.<parámetro>_<opción>` está en el código (`formula.py`) y no en la gramática de [`phase1/02`](../phase1/02-bom-operations-dag.md).
6. **Estados sin uso.** Pedido `RESERVATION_FAILED` y reserva `EXPIRED` están en los CHECK pero ningún código los alcanza (D-07 y el diseño ya lo anticipaban). El diseño dibuja salidas de `RESERVATION_FAILED` que el código no tiene.
7. **Inmutabilidad de `quotation_materials`.** El texto de `phase1/03` es ambiguo (después de `SENT` o al salir de `PENDING/CALCULATING`). El trigger implementa lo segundo y no cubre `INSERT`.
8. **Nombre `inventor_*`.** Las columnas siguen llamándose "inventor" aunque [ADR-004](../adr/0004-prebuilt-3d-catalog.md) dejó de usar Inventor para los productos con catálogo.
9. **Datos retirados.** Los productos antiguos del seed (`TABLE`, `CHAIR`, `MUSIC_BOX`, etc.) siguen en las bases ya sembradas, inactivos. Con ellos permanecen sus parámetros, componentes y operaciones.

## Qué no comprobé

- No ejecuté el BE ni una base de datos para este documento: todo sale de la lectura del código, de la migración y de los documentos.
- No verifiqué una a una las transiciones de `jobs` ni el contenido exacto de los tres snapshots más allá del código de `snapshots.py` y de `phase2`.
- No verifiqué la regla V7 (ciclos entre componentes) ni el resto del validador del DAG.
- Los conteos del seed (6 productos, 24 materiales, 6 parámetros de precio) vienen de `grep` y de la lectura de `scripts/seed.py` en el commit `e2773bf`.

## Glosario breve

| Término | Significado |
|---|---|
| BOM | Lista de materiales. Aquí no se guarda aparte: se deriva de `operation_materials` |
| DAG | Grafo dirigido sin ciclos de operaciones. Define el orden y la ruta crítica |
| Ruta crítica | La cadena de operaciones que fija la duración total de la entrega |
| Snapshot | Copia congelada de datos usados en una cotización |
| Token de confirmación | Secreto aleatorio del enlace del correo. Solo se guarda su hash SHA-256 |
| Índice único parcial | Índice único que solo cubre las filas que cumplen una condición (por ejemplo `revoked_at IS NULL`) |
| Idempotente | Repetir la operación produce el mismo resultado sin efectos duplicados |
| Outbox | Escribir el dato y el trabajo que lo sigue en la misma transacción |
| `SKIP LOCKED` | Modo de bloqueo que permite a varios workers tomar trabajos distintos sin esperarse |
| Vigencia (`effective_from`) | Fecha desde la que vale un precio o parámetro. El vigente es el de mayor fecha pasada |
| Placeholder | Valor de ejemplo que el negocio debe reemplazar ([supuestos](../00-assumptions.md)) |
| ENUM (parámetro) | Parámetro con una lista cerrada de opciones; permite un catálogo 3D finito |
| Día hábil | Día de lunes a viernes sin festivos (A-04). Las duraciones se miden en días hábiles |

Más términos en el [glosario general](../01-glossary-and-conventions.md).
