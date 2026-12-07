# ADR-003: Brevo HTTP API for email in deployed environments

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Project team
- **Amends:** [ADR-002](0002-email-sender-interface.md) (the part that sends staging and production email over SMTP)

## Context

[ADR-002](0002-email-sender-interface.md) puts email behind an `EmailSender` interface with an SMTP first implementation and says that an HTTP API sender can be added later without changing business code.

The backend is deployed on Railway on the Free plan. Railway disables outbound SMTP (ports 25, 465 and 587) on its Free, Trial and Hobby plans and tells those plans to use a transactional email service with an HTTPS API ([Railway docs](https://docs.railway.com/networking/outbound-networking)). Any SMTP relay therefore fails from the deployed backend with connection errors.

The expected volume is a demo and a class: a few quotations and orders per day. The team owns no domain for the sender address.

## Decision

- Use Brevo through its HTTP API: `BrevoEmailSender` (`app/infrastructure/email/brevo.py` in the backend, merged in backend PR #14), selected with `EMAIL_PROVIDER=brevo` and `EMAIL_API_KEY`. It posts to `https://api.brevo.com/v3/smtp/email`.
- Keep `EMAIL_PROVIDER=smtp` (the default) for local development with Mailpit. Business code does not change.
- Use the Brevo free plan: 300 emails a day.
- `EMAIL_FROM` must be a sender verified in the Brevo account.
- Failure classification mirrors the SMTP sender: timeouts, connection errors, HTTP 429 and 5xx are retryable. Other 4xx are permanent. The API key, the response body and the recipient are never logged.
- With Brevo the effective attachment limit is capped at 3,500,000 bytes (`Settings.email_attachment_limit_bytes`), because Brevo rejects a transactional attachment of 4 MB or more. Larger PDFs go as a signed download link, as [ADR-002](0002-email-sender-interface.md) already provides.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Resend HTTP API | 40 MB attachments, recommended by Railway | Without a verified domain it only delivers to the Resend account's own address, so it cannot serve customers until the team has a domain. Free plan: 100 emails a day. A sender was written and then dropped (backend PR #15, closed) |
| SMTP relay on Railway Pro | No new code | Paid plan only to get SMTP |
| Amazon SES | Lowest cost at volume, 40 MB messages | AWS account, production access request, more setup |
| Postmark | Strong deliverability | Free plan is 100 emails a month |
| SendGrid | Known name | Free plan retired in May 2025 |

Resend remains a good option once the team has a verified domain: adding it again is one more `EmailSender`, selected by configuration.

## Consequences

- **Deliverability without a domain.** Domains of free email services (for example `gmail.com`) cannot be authenticated in Brevo. With no authenticated domain, Brevo may send from its own domain (`brevosend.com`) and the message is more likely to land in spam. Not tested by the team. A domain with SPF, DKIM and DMARC remains the fix, as ADR-002 already states.
- A sender address must be verified in Brevo before the API accepts it. An unverified sender gets a 4xx, which is a permanent failure and makes the quotation fail with `EMAIL_DELIVERY_FAILED`.
- As in ADR-002, acceptance by the provider is not proof of inbox delivery. Delivery and bounce webhooks are not implemented.
