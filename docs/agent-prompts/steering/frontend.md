---
inclusion: always
---

# marketplace-frontend rules

This repository is the Next.js (App Router) and TypeScript frontend. The design lives in the platform repository (`marketplace-platform`, docs/). If a design document and the code disagree, stop and ask.

## Fixed decisions
- The frontend consumes the backend OpenAPI contract through generated TypeScript types. Do not hand-write API types that the contract provides.
- No business rules in the browser: never compute prices, durations, delivery dates or stock. Display what the API returns.
- Money and quantities are decimal strings from the API. Never use floating-point arithmetic on them. Format them through the single shared formatter.
- Everything product-specific (parameters, options, limits) comes from the API. Never hardcode a product or a parameter.
- Quotation status uses REST polling (every 3 seconds, backing off to 10). No WebSockets or SSE.
- The confirmation page shows a read-only preview first and confirms only after an explicit button click. It never confirms on load.

## Security
- Access token in memory only (no localStorage). The refresh token is an HttpOnly cookie set by the backend.
- Only browser-safe values use the `NEXT_PUBLIC_` prefix. Never put secrets in frontend variables.
- Never log or report tokens (including the confirmation token in the URL). Use `Referrer-Policy: no-referrer` on the confirmation route.
- Escape user-provided values. No `dangerouslySetInnerHTML` with user data.

## Visual identity and quality
- Minimalist: off-white and white backgrounds, neutral palette, clear typography, generous whitespace, subtle borders and shadows, product-focused imagery, responsive layouts, accessible components (labels, focus states, keyboard).
- Tests with every task. Run lint, `tsc --noEmit`, unit tests and build before finishing.
- Work on a branch and open a pull request. Do not push directly to `main`.
