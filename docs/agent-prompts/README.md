# Agent Prompts for Implementation

Ready-to-paste prompts for building the platform, one **new Kiro session per prompt**. They follow the backlog in [`../99-review-risks-roadmap.md`](../99-review-risks-roadmap.md) section 3.

Files:

| File | Repository | Prompts |
|---|---|---|
| [`backend.md`](backend.md) | `marketplace-backend` | B1 to B9 |
| [`frontend.md`](frontend.md) | `marketplace-frontend` | F1 to F5 |
| [`cad-worker.md`](cad-worker.md) | `marketplace-cad-worker` | C1 (mock), C2 (real Inventor, later) |
| [`platform.md`](platform.md) | `marketplace-platform` | P1 (CI), P2 (integration) |
| [`steering/`](steering/) | all | One steering file per repository. Copy it into that repository's `.kiro/steering/` in the first session |

## Before you start

1. Clone the four repos in the **same parent folder** as `marketplace_proj` (the Compose build paths depend on it):

   ```text
   comp_grafica/
   ├── marketplace_proj/           (marketplace-platform)
   ├── marketplace-backend/
   ├── marketplace-frontend/
   └── marketplace-cad-worker/
   ```

   ```bash
   cd ~/programming/2026-2s/comp_grafica
   gh repo clone computacion-grafica-2026-2s/marketplace-backend
   gh repo clone computacion-grafica-2026-2s/marketplace-frontend
   gh repo clone computacion-grafica-2026-2s/marketplace-cad-worker
   ```

2. Open each repository as the workspace of its own Kiro session. The prompts say which platform docs to attach. Attach them by path from `marketplace_proj/docs/...`, or copy the needed files into the session.
3. Resolve or accept the open decisions in the [approval checklist](../99-review-risks-roadmap.md). The prompts assume the defaults in [`../00-assumptions.md`](../00-assumptions.md).

## Order and dependencies

| Step | Prompt | Needs first | Mode |
|---|---|---|---|
| 1 | B1 Foundation | none | Spec |
| 2 | F1 Frontend foundation | B1 (OpenAPI available) | Vibe |
| 3 | B2 Authentication | B1 | Spec |
| 4 | B3 Catalog and configuration | B2 | Spec |
| 5 | B4 Planning engine (pure domain code) | B1 (can run in parallel with B2, B3) | Spec |
| 6 | B5 Quotation workflow and job queue | B3, B4 | Spec |
| 7 | B6 CAD coordination endpoints | B5 | Spec |
| 8 | C1 Mock CAD worker | B6 | Vibe |
| 9 | B7 Email | B5, B6 | Spec |
| 10 | F2 Catalog and configurator | B3, F1 | Vibe |
| 11 | F3 Quotation flow | B5, B7, F2 | Vibe |
| 12 | B8 Orders and confirmation | B7 | Spec |
| 13 | F4 Confirmation and orders UI | B8, F3 | Vibe |
| 14 | B9 Admin API | B3, B8 | Spec |
| 15 | F5 Admin UI | B9, F1 | Vibe |
| 16 | P1 Platform CI, P2 integration smoke test | all above | Vibe |
| later | C2 Real Inventor worker | C1 and a Windows machine with Inventor | Spec |

Steps can run in parallel across repositories when their dependencies are done. For example, B4 can run alongside B2 and B3, and F1 can start as soon as B1 exposes its OpenAPI document.

Use **Spec** mode for the larger domain pieces (the requirements and acceptance criteria already exist in the docs, so the spec mostly formalizes them). Use **Vibe** for scaffolding and UI tasks. Keep the agent in **supervised** mode for B1, B5 and B8 (migration, queue, reservation transaction).

## Rules that apply to every prompt

These are also in the steering files:

- PostgreSQL is the only datastore (no Redis, no other broker or database).
- Never reserve inventory at quotation time. Only the confirmation transaction does.
- Do not invent prices, formulas, lead times, product parameters or drawing rules. Use the placeholder data from the docs and keep it labeled `PLACEHOLDER`.
- Quotation snapshots are immutable after calculation.
- Do not persist PDFs permanently.
- Every handler and endpoint named in the docs as idempotent must be idempotent, and tested.
- Tests are part of every task, not a follow-up. Use the case tables in the docs.
- The backend repo owns the database schema and the contract schemas. Other repos consume them.
- Secrets never go in code, logs or committed files. Only `*.example` env files are committed.
- Work on a feature branch and open a pull request into `main`. Do not push directly to `main` after the first foundation commit.
- If a doc is unclear or two docs disagree, stop and ask. Do not guess. Record the answer as an ADR or an assumptions entry in the platform repo.

## Definition of done for every prompt

1. All acceptance criteria met, with tests that fail without the change.
2. Linters, type checks and the full test suite pass locally.
3. README or docs updated for anything new a developer must know.
4. A short summary lists what was built, what was deliberately left out, and any open question.
