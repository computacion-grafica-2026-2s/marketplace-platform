# Phase 3c: CAD Job Contract, Mock Worker and Email Sender

> **Note (ADR-004).** [ADR-004](../adr/0004-prebuilt-3d-catalog.md) replaces the plan of generating each quotation PDF with a real Inventor worker on Windows. Products that have a model in the prebuilt 3D catalog get their PDF 3D from the catalog ([contract](../phase5/01-model-catalog-contract.md)), and no CAD job is created for them. **Still valid in this document:** the CAD job contract (section 1, schemas in `cad-contract/`), the mock worker (section 2) and the email sender (section 4), which remain the path for products that have no prebuilt model. **Replaced:** section 3, the checklist for a real Inventor worker, which is no longer planned.

Schemas: [`cad-contract/`](cad-contract/) (JSON Schema draft 2020-12). Examples and negative cases: [`examples.json`](cad-contract/examples.json). All example values are placeholders. Every example was validated against its schema (4 valid and 7 invalid cases behave as expected).

## 1. CAD contract

### Transport decision

The Windows worker talks to the backend through the **internal HTTP API** (`/internal/cad/jobs/claim`, `/internal/cad/jobs/{id}/result`), not directly to PostgreSQL. Reasons: the worker needs no database credentials, PostgreSQL stays off any network the worker sits on, and the PDF upload uses the same channel. The backend claim endpoint runs the `FOR UPDATE SKIP LOCKED` claim for `worker_type = 'CAD'` jobs on the worker's behalf. The source plan allows a direct database connection over a private network. This design prefers the narrower HTTP surface and keeps the choice open (it is an ADR candidate). The queue semantics are identical either way.

### Flow

```mermaid
sequenceDiagram
    participant W as CAD worker (mock or real)
    participant API as Backend internal API
    participant DB as PostgreSQL
    loop poll every few seconds
        W->>API: POST /internal/cad/jobs/claim {worker_id, supported_contract_versions}
        API->>DB: claim GENERATE_CAD_PDF (SKIP LOCKED), status PROCESSING
        API-->>W: 200 cad-job payload, or 204 none
    end
    W->>W: resolve template_id in local allowlist, copy template to isolated work dir
    W->>W: set parameters, rebuild model, validate geometry, update drawing, export PDF
    W->>API: POST /internal/cad/jobs/{id}/result (result JSON + pdf part)
    API->>DB: verify sha256 and size, store PDF in temp dir, job SUCCEEDED, quotation SENDING_EMAIL, enqueue email job
    API-->>W: 200
    W->>W: delete work dir
```

### Job payload (`cad-job.schema.json`)

| Field | Purpose |
|---|---|
| `contract_version` | `MAJOR.MINOR`. The worker refuses a job whose major version it does not support |
| `job_id`, `quotation_id`, `idempotency_key`, `correlation_id` | Identity and idempotency. Re-delivery of the same job must give the same outcome |
| `product.code`, `template_id`, `template_version` | Logical template reference taken from `products` |
| `parameters[]` | Validated values with the Inventor parameter name already mapped by the backend |
| `output.format` | `PDF` only. Optional `drawing_template_id` and `max_size_bytes` |

Trust rules: the payload carries **no filesystem paths** and no prices. The worker maps `template_id` to a file through **its own configured allowlist** and rejects unknown ids (`UNKNOWN_TEMPLATE`). It always works on a **copy** of the template in a per-job directory and never modifies the canonical template.

### Result (`cad-result.schema.json`)

| Field | Purpose |
|---|---|
| `success` | Boolean. If true, `pdf` is required and `error` is forbidden. If false, `error` is required and `pdf` is forbidden |
| `pdf` | `size_bytes`, `sha256`, optional `page_count`. The bytes travel as the `pdf` multipart part |
| `error.category` | `UNKNOWN_TEMPLATE`, `INVALID_PARAMETER`, `MODEL_REBUILD_FAILED`, `INVALID_GEOMETRY`, `DRAWING_UPDATE_FAILED`, `EXPORT_FAILED`, `INVENTOR_UNAVAILABLE`, `TIMEOUT`, `INTERNAL` |
| `error.message` | Safe diagnostic text. No paths, user names or licence data |
| `error.retryable` | `INVENTOR_UNAVAILABLE`, `TIMEOUT`, `EXPORT_FAILED` are normally retryable. `UNKNOWN_TEMPLATE`, `INVALID_PARAMETER`, `INVALID_GEOMETRY`, `MODEL_REBUILD_FAILED` are not |
| `metadata` | Worker id and version, Inventor version, start and finish timestamps |

The backend verifies size and SHA-256 before accepting the PDF, enforces a maximum size, and stores it under a random name (`^[a-f0-9]{32}\.pdf$`) in `CAD_TEMP_DIRECTORY`. Submitting a second result for the same job is idempotent: the same result returns 200, a conflicting one returns 409 `CAD_RESULT_CONFLICT`.

### Temporary PDF lifecycle

1. Stored in the backend temp directory with a random name. Never web-served, never in a public path.
2. Referenced from the job `result` (`temp_pdf_ref`), not from a permanent table.
3. Deleted right after the provider accepts the email, and by `CLEANUP_TEMP_PDF` as a safety net.
4. If sending keeps failing, it is retained until `pdf_retention_until` (default 24 hours after generation, configurable). A scheduled cleanup removes files older than the retention timeout regardless of job state, including orphans.
5. Quotation snapshots do not need the PDF: if it expired before the email was sent, the quotation moves to `FAILED` and the customer can request a new quotation.

## 2. Mock CAD worker

Purpose: let backend and frontend development and CI run without Inventor (A-11). It implements the same contract, so swapping in the real worker changes configuration only.

| Aspect | Behavior |
|---|---|
| Repo and location | In `marketplace-cad-worker` as a `mock` mode (and as a container in the platform Compose file) |
| Processing | Claims jobs through the same internal API. Validates the payload against `cad-job.schema.json`. Checks `template_id` against a small configured allowlist |
| Output | Generates a **placeholder PDF** (one page listing the product code, the received parameters and a "MOCK, NOT A TECHNICAL DRAWING" banner) so tests can verify the PDF corresponds to the submitted configuration |
| Delay | `MOCK_CAD_DELAY_SECONDS` (default 2) to exercise status polling |
| Failure injection | Controlled by environment or by a reserved parameter value in dev: `MOCK_CAD_FAIL_MODE` = `none`, `retryable` (`TIMEOUT`), `permanent` (`INVALID_GEOMETRY`), `random:<p>`, `slow` |
| Idempotency | The same `idempotency_key` produces the same result without a second PDF |

## 3. Later spike: real Inventor worker checklist

> **Replaced by [ADR-004](../adr/0004-prebuilt-3d-catalog.md).** Kept for history. A real Inventor worker is no longer planned.

Not part of this release (A-11). Before implementation, one representative product must pass this proof of concept:

- [ ] Choose Python with COM or C# with the native Inventor API (decide only after the PoC).
- [ ] Record supported Inventor version, licensing terms and whether unattended automation is allowed.
- [ ] Open a template **copy**, set named parameters, rebuild, detect failure, verify geometry.
- [ ] Update the drawing and export a PDF, matching the parameter values.
- [ ] Worker recovery after an Inventor crash or hang (timeout, process kill, restart).
- [ ] Clean per-job work directories. Canonical templates untouched (checksum check).
- [ ] Run as a Windows service or scheduled process with a dedicated low-privilege account.
- [ ] Pass the same contract tests as the mock worker.

## 4. Email: `EmailSender` interface and job

Decision record: [ADR-002](../adr/0002-email-sender-interface.md).

### Interface (in `backend/app/infrastructure/email/`)

```python
# Illustrative design contract, not implementation code.
class EmailMessage:
    to: str
    subject: str
    text_body: str
    html_body: str
    attachments: list[Attachment]        # filename, content bytes, mime type
    headers: dict[str, str]

class SendResult:
    accepted: bool
    provider_message_id: str | None
    retryable: bool                      # transient failure (timeout, 4xx SMTP) vs permanent (5xx, bad recipient)
    error: str | None                    # safe text

class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> SendResult: ...
```

| Implementation | Where used |
|---|---|
| `SmtpEmailSender` (STARTTLS, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USERNAME`, `EMAIL_PASSWORD`, `EMAIL_FROM`) | Local development (Mailpit) and any host that allows outbound SMTP |
| `FakeEmailSender` (records messages in memory, can simulate failures) | Automated tests |
| `BrevoEmailSender` (HTTP API, `EMAIL_PROVIDER=brevo`, `EMAIL_API_KEY`, [ADR-003](../adr/0003-brevo-http-api-in-production.md)) | Deployed environments where SMTP is blocked (Railway Free) |
| Other provider-API sender (SES, Resend, Postmark) | Future, behind the same interface |

### `SEND_QUOTATION_EMAIL` job

Payload: [`send-quotation-email-job.schema.json`](cad-contract/send-quotation-email-job.schema.json). Handler steps (idempotent):

1. Load the quotation snapshot. If status is already `SENT`, stop (duplicate run).
2. In a short transaction: revoke any live confirmation token, create a new one (hash stored), keep the raw token in memory.
3. Render the template from the snapshot (not from live master data).
4. Choose delivery mode: attach the PDF if its size is within `EMAIL_MAX_ATTACHMENT_BYTES` (A-10), otherwise create a short-lived signed download link.
5. Call `EmailSender.send` (outside any database transaction). Insert an `email_logs` row (`PENDING`, then `ACCEPTED` or `FAILED`).
6. On acceptance: quotation `SENT`, `sent_at`, enqueue `CLEANUP_TEMP_PDF` and delete the PDF.
7. On a retryable failure: job returns to `PENDING` with backoff, PDF retained. On a permanent failure or exhausted attempts: job `DEAD`, quotation `FAILED`.

### Email content (template)

- Subject: `Your quotation {short_id} for {product_name}`.
- Product and configuration summary (from the snapshot).
- Price and the customer-visible breakdown (which lines are visible is a business decision).
- Stage breakdown and the **estimated** delivery date (or "estimate unavailable"), with a disclaimer that transport time is an approximation.
- Expiration date and time, with the time zone.
- The **Confirm order** button linking to `APP_BASE_URL/confirm/{token}`. The link opens the frontend preview page, and the order is confirmed only by the explicit button there, so mail scanners that follow the link cannot confirm.
- The PDF attachment (or download link), and a plain-text alternative body.
- No sensitive data beyond what the customer submitted, and the raw token is never logged.

### Operations notes

- A real sender domain needs **SPF and DKIM** records (and DMARC). A single verified sender address is enough for a demo (Brevo, SES sandbox, Gmail SMTP).
- `ACCEPTED` means the provider took the message. It is not proof of inbox delivery or reading.
- Rate limit sends per recipient to avoid abuse of the quotation endpoint as an email relay.
- Local development: Mailpit in Compose (SMTP on 1025, web UI on 8025).
