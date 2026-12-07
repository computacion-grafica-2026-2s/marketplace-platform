# ADR-003: Resend HTTP API for email in deployed environments

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Project team
- **Amends:** [ADR-002](0002-email-sender-interface.md) (the part that sends staging and production email over SMTP)

## Context

[ADR-002](0002-email-sender-interface.md) puts email behind an `EmailSender` interface with an SMTP first implementation and says that an HTTP API sender can be added later without changing business code.

The backend is deployed on Railway on the Free plan. Railway disables outbound SMTP (ports 25, 465 and 587) on its Free, Trial and Hobby plans and tells those plans to use a transactional email service with an HTTPS API ([Railway docs](https://docs.railway.com/networking/outbound-networking)). Any SMTP relay (Brevo, SES SMTP, Gmail) therefore fails from the deployed backend with connection errors.

The expected volume is a demo and a class: a few quotations and orders per day. The team owns no domain for the sender address.

## Decision

- Add `ResendEmailSender` (`app/infrastructure/email/resend.py` in the backend), selected with `EMAIL_PROVIDER=resend` and `EMAIL_API_KEY`. It posts to `https://api.resend.com/emails`.
- Keep `EMAIL_PROVIDER=smtp` for local development (Mailpit) and `EMAIL_PROVIDER=brevo` as an existing alternative. Business code is unchanged.
- Use the Resend free plan: 3,000 emails a month and 100 a day.
- Failure classification mirrors the SMTP sender: timeouts, connection errors, HTTP 429 and 5xx are retryable. Other 4xx are permanent. `SendResult.error` carries the status and, only when it is one of Resend's documented names, the error name. The response message, the recipient and the key are never logged.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Brevo HTTP API (already implemented as `BrevoEmailSender`) | 300 emails a day on the free plan, a single verified sender is enough | 4 MB limit per transactional attachment, so most PDFs would go as a download link |
| SMTP relay on Railway Pro | No new code | Paid plan only for SMTP |
| Amazon SES | Lowest cost at volume, 40 MB messages | AWS account, production access request, more setup |
| Postmark | Strong deliverability | Free plan is 100 emails a month |
| SendGrid | Known name | Free plan retired in May 2025 |

## Consequences

- **A verified domain is required to email customers.** Without one, Resend only sends from `onboarding@resend.dev` and only to the address of the Resend account. Any other recipient gets a 403 and the quotation fails with `EMAIL_DELIVERY_FAILED`. Until the team has a domain, the deployed demo works only for a user registered with the Resend account's own address. A domain also needs SPF and DKIM records (and DMARC), as ADR-002 already states.
- The free plan stops at 100 emails a day (429 `daily_quota_exceeded`, reset at 00:00 UTC). A burst of demo traffic can exhaust it. Quotations then fail after the job retries. A paid Resend plan removes the daily limit.
- Attachments up to 40 MB are accepted, so `EMAIL_MAX_ATTACHMENT_BYTES` keeps its 10 MB default.
- As in ADR-002, acceptance by the provider is not proof of inbox delivery. Delivery and bounce webhooks are not implemented.
- Idempotency: the sender does not send Resend's `Idempotency-Key` header, because `EmailMessage` has no stable key. Delivery stays at least once, as documented for the email job.
