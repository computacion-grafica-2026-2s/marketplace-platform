---
inclusion: always
---

# marketplace-cad-worker rules

This repository holds the CAD worker: a mock mode for development and CI, and later a real Autodesk Inventor executor on Windows. The contract and design live in the platform repository (`marketplace-platform`, docs/phase3/). If a design document and the code disagree, stop and ask.

## Fixed decisions
- The worker talks to the backend only through the internal HTTP API (`/internal/cad/jobs/claim` and `/internal/cad/jobs/{id}/result`) using a bearer credential. It never connects to PostgreSQL.
- The job and result formats are the versioned JSON Schemas in the contract. Validate every job and every result against them. Refuse an unsupported MAJOR contract version.
- The backend owns the contract schemas. Keep a copy with a note naming the backend tag or commit it came from.
- Keep one `Executor` interface. Mock and real executors differ only behind it.

## Safety
- Never trust paths from the job. Resolve `template_id` only through the worker's own allowlist configuration.
- Always work on an isolated per-job copy of a template and delete the working directory afterwards. Never modify a canonical template.
- Error messages in results are safe diagnostics: no file paths, user names or licence data. Use the contract error categories.
- Do not log parameter values beyond ids at INFO level. No secrets in code or logs. Only `*.example` env files are committed.
- Machine-specific paths (Inventor templates, work directories) come from configuration, never from code.
- Do not write real Inventor/COM code until the feasibility spike (prompt C2, phase A) is approved.

## Quality
- Tests with every task, including contract tests using the platform examples. Run ruff, mypy and pytest before finishing.
- Work on a branch and open a pull request. Do not push directly to `main`.
