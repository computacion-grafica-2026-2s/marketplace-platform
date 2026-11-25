# Platform Prompts (`marketplace-platform`)

Open `marketplace_proj` (the `marketplace-platform` repository) as the workspace. Common rules: [README](README.md). Steering file: [`steering/platform.md`](steering/platform.md).

---

## P1. Platform CI

**Mode:** Vibe. **Attach:** `docs/phase4/01-repositories-and-operations.md` (section 6), `docs/phase1/schema.sql`, `docs/phase3/openapi-draft.yaml`, `docs/phase3/cad-contract/`, `compose/docker-compose.yml`. **Can run any time.**

```text
Add GitHub Actions workflows to marketplace-platform (.github/workflows/) that run on pull requests and pushes to main:
1. Markdown link check for relative links in docs/ and README.md, and a script that fails if any relative link is broken.
2. Mermaid render check: extract every mermaid block from docs/**/*.md and render it with @mermaid-js/mermaid-cli, failing on syntax errors.
3. schema.sql applied to an empty PostgreSQL 16 service container with ON_ERROR_STOP.
4. OpenAPI draft lint (Redocly or Spectral) and JSON Schema check of docs/phase3/cad-contract/*.schema.json plus validation of examples.json (valid examples accepted, invalid rejected), using jsonschema Draft 2020-12.
5. "docker compose config" for compose/docker-compose.yml with the env files created from env-examples/*.example inside the workflow.
6. A check that no tracked file matches *.env except *.env.example.
Keep scripts in scripts/ so they can be run locally, and document them in the README.
Acceptance criteria: all jobs pass on main; deliberately breaking a link, a Mermaid block, schema.sql or an example makes the right job fail (show evidence in the pull request description). Report any Mermaid block that fails to render and fix the doc.
```

---

## P2. Integration smoke test

**Mode:** Vibe. **Attach:** `compose/docker-compose.yml`, `docs/phase4/01-repositories-and-operations.md`, `docs/99-review-risks-roadmap.md`. **Needs:** the backend, frontend and mock worker repositories built and cloned as siblings.

```text
Make the local stack work end to end and add a smoke test.

1. Run "docker compose -f compose/docker-compose.yml up --build" with the env files created from env-examples/. Fix compose/docker-compose.yml, the env examples or the platform docs wherever they disagree with the real repositories (service names, commands, ports, volume paths, build contexts, healthchecks). Keep the build contexts pointing at the sibling folders. Do not change application repositories from this session: open issues in them instead.
2. Add scripts/smoke_test.py (httpx) that against the running stack: registers a user, logs in, validates and submits a quotation for INTERIOR_STUDY, polls status until SENT, reads the email from the Mailpit HTTP API (http://localhost:8025/api/v1/messages), extracts the confirm link and token, checks that the PDF attachment is present, calls GET /confirmations/{token} and verifies stock did not change, confirms with POST, verifies the order and that reserved_quantity increased by the quoted requirement, and repeats the POST to verify idempotency.
3. Add a second scenario where the mock worker fails with MOCK_CAD_FAIL_MODE=permanent and the quotation ends FAILED with a safe message.
4. Add a GitHub Actions workflow "integration" (manual trigger and release-candidate tags) that checks out the four repositories as siblings, starts the stack, runs the smoke test and uploads logs on failure.
5. Update docs/phase4/01-repositories-and-operations.md section 4 with the verified startup steps and remove the "not brought up yet" validation note.

Acceptance criteria: a fresh clone following the README reaches a successful smoke test; the CI integration workflow is green; docs match reality.
```
