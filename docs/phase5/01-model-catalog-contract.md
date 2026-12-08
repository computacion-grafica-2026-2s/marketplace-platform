# Phase 5a: 3D Model Catalog Contract (v1)

Common contract for the backend, the catalog builder (`marketplace-cad-worker`), the frontend and any group that delivers models. Decision record: [ADR-004](../adr/0004-prebuilt-3d-catalog.md). Schema: [`catalog-manifest.schema.json`](catalog-manifest.schema.json) (JSON Schema draft 2020-12). Examples and negative cases: [`catalog-manifest.examples.json`](catalog-manifest.examples.json). What a modeling group must deliver: [02-model-delivery-spec.md](02-model-delivery-spec.md) (Spanish guide: [03-guia-entrega-modelos-grupos.md](03-guia-entrega-modelos-grupos.md)).

If this document conflicts with the real code, do not change either silently: record the conflict in the pull request and follow the most conservative option.

## 1. Overview

All 3D models are generated **ahead of time, at build time** (CI or a laptop), not when a quotation is created. Production never generates models and never runs CAD software. There is no Inventor and no Windows anywhere in this flow.

```mermaid
flowchart LR
    G["Parametric generators (code)<br/>and fixed STEP files"] --> B["catalog-builder (CI)"]
    B --> O["Per combination: PDF 3D (U3D),<br/>GLB, poster JPEG, metadata"]
    O --> S[("Railway Bucket (S3, private)<br/>versioned, with manifest.json")]
    S --> BE["Backend: looks up the combination<br/>in the manifest"]
    BE -->|"downloads PDF to a temp dir"| M["Quotation email<br/>(PDF 3D attached)"]
    BE -->|"presigned GLB URL"| F["Frontend: Three.js viewer"]
```

The PDF 3D (opened in Adobe Acrobat Reader for desktop) is the email deliverable. The GLB is an addition for the web viewer (configurator preview, quotation detail, order confirmation).

## 2. Bucket layout

```
catalog/current.json                                   pointer to the active version
catalog/<version>/manifest.json
catalog/<version>/<group>/<key>.pdf
catalog/<version>/<group>/<key>.glb
catalog/<version>/<group>/<key>.jpg                    poster
```

| Item | Rule |
|---|---|
| `<version>` | `YYYYMMDDTHHMMSSZ-<sha7>`: UTC time and the first 7 characters of the commit. Immutable |
| `<group>` | `cajas_musicales`, `muebles_exterior`, `muebles_interior`, `chasis_drones` |
| `<key>` | Text in `[a-z0-9-]` that identifies the combination, for example `rectangular-6-abierta-madera` |
| `catalog/current.json` | Written **last** in an upload, so the version switch is atomic: `{"schema_version": 1, "version": "<version>", "manifest": "catalog/<version>/manifest.json"}` |
| Retention | Keep at least the last 3 versions. Cleanup is manual or a separate task |

Because `current.json` is written last, a failed upload leaves the previous version active.

## 3. `manifest.json` (schema_version 1)

```json
{
  "schema_version": 1,
  "version": "20261208T153000Z-ab12cd3",
  "generated_at": "2026-12-08T15:30:00Z",
  "generator": {"name": "catalog-builder", "git_sha": "ab12cd3"},
  "models": [
    {
      "group": "muebles_exterior",
      "template_id": "exterior-study",
      "parameters": {"forma": "rectangular", "capacidad": "6", "sombrilla": "abierta", "acabado": "madera"},
      "key": "rectangular-6-abierta-madera",
      "pdf":    {"path": "catalog/20261208T153000Z-ab12cd3/muebles_exterior/rectangular-6-abierta-madera.pdf", "size_bytes": 184330, "sha256": "..."},
      "glb":    {"path": "catalog/20261208T153000Z-ab12cd3/muebles_exterior/rectangular-6-abierta-madera.glb", "size_bytes": 912000, "sha256": "..."},
      "poster": {"path": "catalog/20261208T153000Z-ab12cd3/muebles_exterior/rectangular-6-abierta-madera.jpg", "size_bytes": 41000, "sha256": "..."},
      "parts": [{"name": "Base_Mesa", "label": "Base de la mesa"}],
      "triangles": 22012
    }
  ]
}
```

Field rules:

- `parts[].name` is the node name in the GLB and in the PDF (only `[A-Za-z0-9_-]`). `label` is the Spanish text for the interface.
- All `path` values are relative to the bucket root. `size_bytes` and `sha256` describe the uploaded bytes.
- Size budget: each PDF must be smaller than 3.5 MB (3,500,000 bytes, because it is attached through Brevo, see [ADR-003](../adr/0003-brevo-http-api-in-production.md)). The backend hard limit is 10 MB. GLB target: smaller than 3 MB (a target, not enforced by the schema).
- The schema enforces the structure of each entry, `schema_version` equal to 1, the PDF size limit and the path shape. It cannot check that every path carries the same `<version>` as the top-level `version`, that `key` is unique, or that `(template_id, parameters)` is unique. The builder and the backend tests must check those three.

### GLB conventions

The GLB follows the glTF 2.0 specification so that any viewer shows it at the right size and orientation:

- **Units: meters.** The builder converts the CAD millimeters with a factor of `0.001`. The input STEP and the generators stay in millimeters ([section 6](#6-common-rules)).
- **Up axis: +Y.** CAD models use +Z up, so the builder maps a CAD point `(x, y, z)` to `(x * 0.001, z * 0.001, -y * 0.001)` (a proper rotation: face orientation is kept).
- **Nodes.** One node per part, named exactly as in `parts[].name`. At most 2 levels below the root (root, sub-assembly, part). One PBR material per part with the part color.
- `asset.extras.units` states `"m"` and `asset.extras.source_units` states `"mm"` for traceability.
- The viewer frames the model from its bounding box, so it does not depend on the scale. The conventions above matter for other tools (AR, DCC, glTF validators).

## 4. Lookup rules

- The backend looks a model up by `(template_id, parameters)` with **exact equality**.
- Every value in `parameters` is a **string**: ENUM options by their `value`, and numbers as canonical decimal strings (`"1200"`, not `1200` and not `"1200.0"`).
- Every valid combination of the catalog has exactly one entry.
- A combination with no entry is an explicit error: the backend answers that the product has no model. It never makes one up and never falls back to another combination. (Products that have no 3D model at all follow the mock worker path, see [ADR-004](../adr/0004-prebuilt-3d-catalog.md).)

## 5. Products and parameters

One product per template. The options a customer picks are ENUM parameters of the product. Templates keep their current ids (`music-box`, `exterior-study`, `interior-study`, `drone-chassis`). Renaming them is naming debt. This mapping is a working decision that the product owner may veto.

| Group / category | `template_id` | Product | Parameters (name: `value` options) | Combinations |
|---|---|---|---|---|
| `cajas_musicales` / CAJA_MUSICAL | `music-box` | Music box | `diseno`: abanico, floral, llamas, mandala, rombos. `tamano`: pequeno (110x80x65 mm), mediano (150x110x85), grande (200x140x105) | 15 (fixed STEP files) |
| `muebles_exterior` / MUEBLE_EXTERIOR | `exterior-study` | Table with benches and parasol | `forma`: rectangular, hexagonal. `capacidad`: 4, 6, 8. `sombrilla`: ninguna, abierta, cerrada. `acabado`: madera, acero | 36 |
| `muebles_interior` / MUEBLE_INTERIOR | `interior-study` | To be defined (builder task T3) | To be defined | To be defined |
| `chasis_drones` / CHASIS_DRON | `drone-chassis` | Delivered by another student group | To be defined | To be defined |

In the original Inventor macro the parasol state only applies when there is a parasol. It is modeled as **one** parameter `sombrilla` with three values, to avoid conditional parameters.

## 6. Common rules

- Model units are **millimeters** in STEP files and generators. (The Inventor macro used centimeters: convert.) The published GLB is in meters, see [GLB conventions](#glb-conventions).
- Part names use only `[A-Za-z0-9_-]`. Each part has an RGB color.
- Interface text is in Spanish. Code and comments are in English.
- No secrets in the repository. Bucket credentials come from environment variables with fixed names for everyone: `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION` (see [`env-examples/backend.env.example`](../../env-examples/backend.env.example)).
- Generated outputs (STEP, PDF, GLB, posters) are not committed to any repository, except tiny test fixtures (smaller than 200 KB, listed explicitly).
- Tests make no real network calls: S3 and the browser are simulated.
- Work goes through branches and pull requests. Nobody merges their own pull request.

## 7. Versioning of this contract

The manifest carries `schema_version`. A change that breaks readers raises it to 2, and the backend must refuse a manifest whose version it does not know. The v1 schema sets `additionalProperties: false`, so any new field, even an optional one, requires updating the schema in this repository first.
