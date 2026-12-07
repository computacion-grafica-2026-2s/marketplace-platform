# ADR-002: SMTP behind an `EmailSender` interface

- **Status:** Accepted (the SMTP-in-production part is amended by [ADR-003](0003-resend-http-api-in-production.md))
- **Date:** 2026-11-25
- **Deciders:** Project owner

## Context

The system must email the quotation, the PDF and a confirm link. The provider is an open business rule (A-09). Running our own mail server leads to deliverability problems, so an external service is used.

## Decision

- Define an `EmailSender` interface in `backend/app/infrastructure/email/`.
- The first implementation sends through SMTP using `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USERNAME`, `EMAIL_PASSWORD`, `EMAIL_FROM`. Any SMTP relay works (Brevo, SES SMTP, Mailgun, Gmail for a demo).
- Local development uses Mailpit in Docker Compose. Tests use a fake sender.
- A provider HTTP API sender can be added later without changing business code.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Provider HTTP API from day one | Delivery webhooks, richer message IDs | Ties code to one vendor |
| Own SMTP server | No third party | Spam filtering, IP reputation, operations burden |

## Consequences

- Switching provider changes configuration only.
- A real sender domain requires SPF and DKIM DNS records.
- SMTP acceptance is not proof of inbox delivery. `email_logs` records acceptance only.
