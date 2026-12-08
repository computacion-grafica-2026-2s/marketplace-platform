# ADR-004: Prebuilt 3D model catalog in a Railway Bucket

- **Status:** Accepted (the product-per-template mapping is a working decision that the owner may still veto)
- **Date:** 2026-12-08
- **Deciders:** Project team
- **Amends:** the CAD flow of [`docs/phase3/03-cad-and-email-contracts.md`](../phase3/03-cad-and-email-contracts.md) (real Inventor worker). The CAD job contract stays valid for products without a prebuilt model.
- **Contract:** [`docs/phase5/01-model-catalog-contract.md`](../phase5/01-model-catalog-contract.md)

## Context

The first design assumed a Windows machine with Autodesk Inventor generating one PDF per quotation (A-11). The team has no working unattended Inventor automation and no Windows host running it, and the deployed backend runs on the Railway Free plan.

The product catalog is finite. The music box has 15 fixed STEP files. The exterior furniture macro has 36 combinations. Customers choose options, not free dimensions.

A spike (`marketplace-cad-worker/spikes/pdf3d/INFORME.md`, cad-worker PR #2) produced a 3D PDF on Linux from STEP files and from build123d code, with no Inventor. Measured on an 8-core laptop: all 15 boxes and the procedural table became PDFs under 273 KB (U3D, tolerance 0.1 mm), about 11.5 s for the heaviest one, about 0.9 GB of RAM per process. The same chain also ran in a Docker image without GPU or network. A team member opened U3D and PRC files in Adobe Acrobat Reader for desktop: the 3D, named views and part tree worked, and both formats looked the same. Acrobat showed the yellow bar that disables 3D content until the user trusts the document.

## Decision

- Generate the whole 3D catalog **at build time** (CI or a laptop) with a `catalog-builder` in `marketplace-cad-worker`, from parametric generators written in code (build123d) and from fixed STEP files. Production never generates models and never runs CAD software.
- Store the output in a private **Railway Bucket** (S3-compatible), under versioned prefixes with a `manifest.json` and an atomic `catalog/current.json` pointer. Layout, manifest schema and lookup rules are in the [contract](../phase5/01-model-catalog-contract.md).
- For each combination produce a **PDF 3D** (U3D, tolerance 0.1 mm, no decimation) for the email, a **GLB** for a Three.js viewer on the web, and a JPEG poster.
- The backend looks the combination up in the manifest by `(template_id, parameters)`, downloads the PDF to a temporary directory to attach it, and returns a presigned URL of the GLB to the frontend.
- One product per template. Customer options are ENUM parameters of the product. This mapping is a working decision that the owner may veto.
- A **combination without an entry is an explicit error**. The backend decides which path a quotation takes.
- The mock CAD worker and the CAD job contract stay, for products that have no prebuilt model.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Inventor on a Windows host (original design) | Reuses the existing macro and Inventor templates as they are | Needs a licensed Windows machine running unattended. Unattended automation was never verified, and COM stability was already the top risk (R1). Not reproducible in CI |
| On-demand generation in production | Supports free-form parameters | Needs the CAD stack (OCP, VTK, converters, about 0.9 GB per process) in the runtime. A quotation waits 10 to 25 s. Failure modes in the customer path |
| PRC instead of U3D | Closer to engineering formats | The spike measured PRC at about twice the size of U3D (574 KB against 271 KB for Llamas Grande, 0.1 mm). The PRC writer is LGPL-3.0 and needs an extra native binary. Both looked the same in Acrobat. Kept only as a fallback sharing about 90% of the code |
| Railway volume for the files | No new service | A Railway volume is mounted on one service (from Railway's documentation, not rechecked). The builder runs in CI, outside Railway, so it could not write to it without an extra upload endpoint. Availability on the Free plan not verified |
| External S3 (AWS S3, Cloudflare R2, etc.) | Mature, more features | An extra account and billing method outside Railway. Not needed if the Railway Bucket works |

## Consequences

**Easier**

- No CAD software at runtime. The backend only reads a manifest and files.
- Quotation latency does not depend on model generation.
- Every published model has been built and checked before customers see it.
- Another group (drones) delivers STEP files and gets the same PDF and viewer, see [02-model-delivery-spec.md](../phase5/02-model-delivery-spec.md).

**Harder or to revisit**

- **Free-form parameters** (for example any width in mm) would need on-demand generation again, or a very large catalog. Every new option multiplies the combinations. This design assumes only ENUM options.
- Every catalog change needs a build, an upload and a version switch. Old versions must be cleaned up by hand.
- The backend and the manifest must stay in sync: the seed products must list exactly the combinations of the manifest. A test must compare both.
- The mock worker is kept, so there are two paths in the backend for generating a quotation PDF.
- Acrobat disables 3D by default. Browsers, phones and macOS Preview only show the poster. The email text should say it.

**Risks of the bucket (all pending verification)**

- **CORS:** the web viewer downloads the GLB straight from the bucket with a presigned URL, so the bucket needs a CORS rule for the frontend origin. Whether Railway Buckets allow configuring CORS has not been verified.
- **Keys:** the S3 credentials (`S3_*` variables) are secrets in Railway and in GitHub Actions. Whether a key can be limited to one bucket or to read-only has not been verified.
- **Free plan:** storage, egress and Bucket availability limits on the Free plan have not been verified. Estimated volume is small (36 + 15 models, a few MB each), but the number comes from the spike sizes and not from Railway.
- **Presigned URLs:** support in Railway Buckets and the maximum lifetime have not been verified.
- **Brevo:** that Brevo accepts a PDF of this size was not tested (the spike sent no email). The limit used is the one in [ADR-003](0003-brevo-http-api-in-production.md).
- **Acrobat:** only one person on one Acrobat version checked the PDFs. Steps 11 to 14 of the spike checklist (page 2, browsers, printing, downloaded attachment) have no recorded result.
