# Phase 5b: Model Delivery Specification

What a modeling group must deliver so that its models enter the 3D catalog ([contract](01-model-catalog-contract.md), [ADR-004](../adr/0004-prebuilt-3d-catalog.md)). A shorter Spanish guide for the groups is [03-guia-entrega-modelos-grupos.md](03-guia-entrega-modelos-grupos.md).

Numeric limits come from the PDF 3D spike report (`marketplace-cad-worker/spikes/pdf3d/INFORME.md`, sections 5 and 6, run on an 8-core laptop with 17 GB of RAM). They are **measured values or limits chosen from measured values**, not guarantees for any model. Where a limit goes beyond what was measured, the text says so.

## 1. File format

| Item | Requirement |
|---|---|
| Format | STEP AP214 or AP242 (`.step` or `.stp`). The spike read 15 AP214 files written by OCC 7.9 with colors and names. AP242 was **not tested** in the spike. It uses the same reader (OpenCASCADE XCAF), so it is expected to work, and the first AP242 delivery must go through the check in section 6 |
| Units | Millimeters. The STEP header must declare millimeters. Do not scale models: a model in meters or inches is rejected |
| Content | One assembly per file: one product variant, with all its parts in the assembled position. B-rep solids, not meshes |
| Origin and axes | Origin at the center of the base, +Z up. Not enforced by the builder yet, but the viewer cameras assume it (not yet verified) |
| Unused geometry | Remove construction sketches, planes, hidden bodies and anything not part of the product |

## 2. Assembly structure

- Hierarchy of at most **2 levels** below the root assembly: root, then optional sub-assemblies, then parts. The spike keeps one sub-assembly level under the root (for example the 6 `Taburete_n` groups of the table). Deeper levels are **flattened** to that level, so do not rely on a deeper tree being preserved.
- Every part has a **unique name** within the file. Allowed characters: `A-Z`, `a-z`, `0-9`, `_`, `-`. No spaces, accents or `ñ`. The U3D writer would replace other characters with `_` and could create duplicate names, so the check rejects them instead.
- Names must be meaningful (`Base_Mesa`, `Tapa_bisagra`, `Brazo_1`), because they appear in the model tree of the PDF and the web viewer, and the builder maps them to Spanish labels.
- Repeated parts (screws, arms) may be instances of one definition. Each instance is meshed and stored separately, so many instances raise the triangle count.
- Hide or delete parts the customer should never see.

## 3. Colors

- Every part has an RGB color in the STEP file, set on the part. The spike read colors from the part level. Colors defined only on individual faces are **not guaranteed** to be preserved (not tested).
- A part without a color is exported with a default gray.
- Use flat colors. Textures, transparency, reflection and material libraries are not carried over.

## 4. Complexity limits

| Item | Recommended | Hard limit | What was measured |
|---|---|---|---|
| STEP file size | up to 10 MB | 15 MB | 15 files from 2 to 14 MB, all processed |
| Triangles at tolerance 0.1 mm | up to 60,000 | 100,000 | 39,428 (Llamas Grande, 14 MB STEP): PDF 271 KB. 137,566 at 0.01 mm: PDF 833 KB |
| PDF size (U3D) | under 1 MB | under 3.5 MB (3,500,000 bytes) | Largest PDF of the 15 boxes: 273 KB at 0.1 mm |
| Parts (leaf solids) | up to 50 | 100 | 44 parts (hexagonal table), 4 parts (boxes). **Above 44 was not measured** |
| Hierarchy | 2 levels | 2 levels | 1 sub-assembly level |
| Processing time per model | under 15 s | 60 s | 11.5 s (Llamas Grande, U3D, 0.1 mm, includes 4.5 s of startup). 24.3 s at 0.01 mm (137,566 triangles) |
| Memory per process | | | About 0.8 to 0.9 GB. It fits a CI runner |

Reasons and consequences:

- The builder meshes with a linear tolerance of 0.05 to 0.1 mm and does **not** decimate. Detail that needs a finer mesh makes the model heavier. In the spike, the grooves of Llamas Grande started to look faceted at 0.5 mm.
- A model that exceeds a hard limit is not rejected automatically. It goes back to the group with a request to simplify (fewer small fillets, no threads, no knurling, no engraved text, simpler screws).
- Threads, tiny fillets and text engraving are the usual cause of heavy meshes. Model screws as plain cylinders.
- The limits for the GLB (target under 3 MB) were **not measured** in the spike, which only covered the PDF. They are checked when the builder is first run on a delivery.
- The 3.5 MB PDF limit exists because the PDF is attached by Brevo, which rejects attachments of 4 MB or more.

## 5. File naming

- One STEP file per product variant. The file name is the variant **key**: `<key>.step`.
- The key uses only lowercase letters, digits and hyphens (`[a-z0-9-]+`). It becomes the `key` in the manifest, so it is also the name of the generated PDF, GLB and poster.
- The key is built from the product and the values of its parameters, in a fixed order that the group states in `parametros.csv`.
- Each delivery includes a `parametros.csv` (UTF-8, comma separated) with one row per STEP file: the `key` column, then one column per parameter holding the parameter value. Parameter names and values use `[a-z0-9_]` for names and `[a-z0-9-]` for values, for example `diseno` or `cuatro-brazos`.

Example for a drone chassis (names and parameters are illustrative; the real parameters of `drone-chassis` are not defined yet):

```
chasis-x450-cuatro-brazos.step
chasis-x450-seis-brazos.step
parametros.csv
```

```
key,modelo,brazos
chasis-x450-cuatro-brazos,x450,cuatro-brazos
chasis-x450-seis-brazos,x450,seis-brazos
```

This naming convention is a proposal of this document. The `parametros.csv` format has to be confirmed with the owner of the catalog builder (task T4) before the first delivery.

## 6. How a delivery is tested

The check is the same chain the production build runs: STEP, then meshing per part, then U3D, then a PDF 3D that is verified structurally.

1. **File check:** the file name matches `[a-z0-9-]+\.(step|stp)`, it is listed in `parametros.csv`, and it opens as a STEP assembly in millimeters.
2. **Structure check:** every part name matches `[A-Za-z0-9_-]+`, names are unique, there are at most 2 hierarchy levels, and every part has a color.
3. **Build:** the file is converted to a PDF 3D with tolerance 0.1 mm and no decimation. The conversion must finish within the time limit and stay under the triangle limit.
4. **PDF verification:** the PDF is smaller than 3.5 MB and passes the structural check (3D annotation, U3D content, named views, part tree, poster).
5. **Visual review:** a person opens the PDF in Adobe Acrobat Reader for desktop and the GLB in the web viewer, and compares them with the group's own render: orientation, colors, part tree, no missing or inverted faces.

Until the catalog builder (task T4) has a delivery command, steps 3 and 4 are run with the spike tool in `marketplace-cad-worker/spikes/pdf3d/`:

```sh
uv run pdf3d build chasis-x450-cuatro-brazos.step -o out/chasis.pdf -f u3d --tol 0.1
uv run pdf3d verify out/chasis.pdf --max-mb 3.5
```

Steps 1 and 2 have no automated tool yet. They are manual until the builder includes them. Step 5 is always manual.

## 7. Not verified

- AP242 files, and STEP files with colors only on faces.
- Assemblies with more than 44 parts or more than one sub-assembly level.
- GLB size and viewer behavior with real drone chassis.
- The check commands for steps 1 and 2.
