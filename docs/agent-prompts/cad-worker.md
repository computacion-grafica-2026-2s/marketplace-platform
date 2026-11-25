# CAD Worker Prompts (`marketplace-cad-worker`)

Open `marketplace-cad-worker` as the workspace. Paths are relative to the platform repo (`marketplace_proj/`). Common rules: [README](README.md). Steering file to install first: [`steering/cad-worker.md`](steering/cad-worker.md).

---

## C1. Mock CAD worker

**Mode:** Vibe. **Attach:** `docs/phase3/03-cad-and-email-contracts.md`, `docs/phase3/cad-contract/` (all files), `docs/phase3/openapi-draft.yaml` (internal-cad paths), `env-examples/cad-worker.env.example`. **Needs:** B6 running.

```text
Build the mock CAD worker in Python. It implements the CAD contract so that backend and frontend work and CI run without Autodesk Inventor. It must be structured so a real Inventor executor can later replace only the "executor" part.

First: copy docs/agent-prompts/steering/cad-worker.md from the platform repo into .kiro/steering/ in this repo.

Build:
1. Package with these parts: contract (models and JSON Schema validation using the schema files copied into contract/schemas/ with a note naming the backend tag or commit they came from), client (HTTP client for POST /internal/cad/jobs/claim and /internal/cad/jobs/{id}/result with bearer auth, timeouts, retries on connection errors), executor interface (Protocol with one method taking a validated job and returning a result plus PDF bytes), mock_executor, and a main loop (poll every POLL_INTERVAL_SECONDS, claim, execute, upload, repeat; graceful shutdown on SIGTERM).
2. Mock executor behavior: validate the job payload against cad-job.schema.json; resolve template_id ONLY against MOCK_TEMPLATE_ALLOWLIST (unknown id returns UNKNOWN_TEMPLATE, never touches the filesystem with request data); simulate work with MOCK_CAD_DELAY_SECONDS; generate a ONE-PAGE placeholder PDF (reportlab or similar) listing the product code, template id and version, every received parameter name and value, the job and quotation ids and the banner "MOCK, NOT A TECHNICAL DRAWING"; compute size and sha256 and build a result validated against cad-result.schema.json.
3. Failure injection by MOCK_CAD_FAIL_MODE: none, retryable (TIMEOUT, retryable true), permanent (INVALID_GEOMETRY, retryable false), random:<p>, slow.
4. Idempotency: the same idempotency_key returns the same result without a second PDF.
5. Safety: refuse jobs whose contract MAJOR version is unsupported; never write outside a per-job temporary directory that is removed afterwards; never log parameter values at INFO level beyond ids.
6. .env.example from env-examples/cad-worker.env.example, Dockerfile (used by the platform compose file as "python -m mock_worker"), README, GitHub Actions workflow (ruff, mypy, pytest).

Acceptance criteria (tests):
- Contract tests: the examples in docs/phase3/cad-contract/examples.json behave as expected (valid accepted, invalid rejected) when copied into this repo's tests.
- Every fail mode produces the right result shape and retryable flag.
- The PDF text contains every submitted parameter value (extract text in the test).
- Unknown template id is rejected without file access (test with a path-like id).
- Idempotent re-execution.
- The loop test with a fake backend (httpx MockTransport or a small test server): claim, execute, upload, 204 handling, upload failure retry.

Out of scope: any Inventor or COM code (prompt C2).
Open a pull request into main when done.
```

---

## C2. Real Inventor worker (later, needs Windows and Inventor)

**Mode:** Spec. **Attach:** `docs/phase3/03-cad-and-email-contracts.md` (section 3 checklist), all `docs/phase3/cad-contract/` files, a description of your Inventor version, licence and sample templates. **Needs:** C1 done, a Windows machine with Autodesk Inventor, one real parametric template.

```text
Run the Inventor feasibility spike first, then implement the real executor.

Phase A, spike (report before building the full worker):
Using ONE representative product and its real template, prove on Windows: open a COPY of the template, set named parameters from the CAD job, rebuild, detect rebuild failure, check geometry validity, update the drawing, export a PDF whose content matches the parameters, recover from an Inventor hang or crash (timeout, kill, restart), and clean the per-job work directory while leaving the canonical template byte-identical (checksum before and after). Try both Python with COM (pywin32) and C# with the Inventor API unless one is clearly unsuitable. Report: Inventor version, licensing and unattended-automation constraints, failure modes seen, timings, and a recommendation (language and structure). STOP and wait for approval before Phase B.

Phase B, after approval:
Implement the real executor behind the same Executor interface and contract used by the mock worker, with: a template allowlist read from local configuration mapping template_id and version to a file (never from the job), per-job isolated working copy, hard timeout with process cleanup, mapping of failures to the contract error categories (UNKNOWN_TEMPLATE, INVALID_PARAMETER, MODEL_REBUILD_FAILED, INVALID_GEOMETRY, DRAWING_UPDATE_FAILED, EXPORT_FAILED, INVENTOR_UNAVAILABLE, TIMEOUT), safe messages without paths or licence data, run as a Windows service under a dedicated low-privilege account, configuration for machine paths through environment or a config file (nothing hardcoded).

Acceptance criteria: the real executor passes the same contract tests as the mock; a test that the canonical template is unchanged after success and after failure; an integration test run only on the controlled Windows runner or manually; documented install and recovery runbook in the README.
```
