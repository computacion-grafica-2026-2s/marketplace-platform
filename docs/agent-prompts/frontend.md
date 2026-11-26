# Frontend Prompts (`marketplace-frontend`)

Open `marketplace-frontend` as the workspace. Paths are relative to the platform repo (`marketplace_proj/`). Common rules: [README](README.md). Steering file to install first: [`steering/frontend.md`](steering/frontend.md).

The frontend never contains business rules (price, schedule, stock). It renders what the API returns.

---

## F1. Foundation and authentication

**Mode:** Vibe. **Attach:** `docs/phase3/openapi-draft.yaml`, `docs/phase3/02-api-summary.md`, `docs/phase4/01-repositories-and-operations.md`, `env-examples/frontend.env.example`. **Needs:** B1 running (OpenAPI available).

```text
Create the Next.js (App Router) + TypeScript foundation of marketplace-frontend.

First: copy docs/agent-prompts/steering/frontend.md from the platform repo into .kiro/steering/ in this repo.

Build:
1. Next.js with strict TypeScript, ESLint, Prettier, Vitest and React Testing Library, Playwright set up but with one smoke test only.
2. Generated API client and types from the backend OpenAPI document (openapi-typescript or equivalent). Add an npm script "api:generate" reading the URL from an env variable or a local file, and a CI step that fails on drift. Until the backend is running, use docs/phase3/openapi-draft.yaml as the source and document the switch.
3. API layer in src/lib/api: one typed fetch wrapper that attaches the access token, refreshes it once on 401, handles the error envelope {"error": {"code","message","correlation_id","details"}}, and never logs tokens. Money and quantities are decimal strings: never convert them to floating point for arithmetic. Display them only through one formatter.
4. Auth pages: register, login, logout, and a protected-route mechanism. Keep the access token in memory (not localStorage). The refresh token is an HttpOnly cookie managed by the backend.
5. App shell: header with navigation, responsive layout, the visual identity: off-white and white backgrounds, a neutral palette, clear typography, generous whitespace, subtle borders and shadows, product-focused imagery. Create design tokens (CSS variables or Tailwind theme) and 4 or 5 base components (Button, Input, Card, Alert, Spinner) with accessible labels and keyboard support.
6. .env.example with NEXT_PUBLIC_API_BASE_URL only. Only browser-safe values use NEXT_PUBLIC_. Dockerfile and a GitHub Actions workflow: lint, tsc --noEmit, tests, build.
7. README.

Acceptance criteria: register and login work against the running backend (Playwright or manual steps documented), unauthenticated users are redirected from protected pages, API errors render the message and correlation id, lint, type-check, tests and build pass, a unit test proves the decimal-string formatter never produces floating-point artifacts (for example 0.1 + 0.2 style values).

Out of scope: product pages, quotations, admin.
Open a pull request into main when done.
```

---

## F2. Catalog and configurator

**Mode:** Vibe. **Attach:** `docs/phase1/01-erd-core.md` (parameter type system), `docs/phase3/openapi-draft.yaml` (products paths). **Needs:** B3, F1.

```text
Build the product dashboard and the parameter-driven configurator.

Scope:
0. Backend contract notes (already implemented in marketplace-backend): in parameter definitions and in normalized configurations every NUMBER and INTEGER value, and min_value, max_value, step_value and default_value, are canonical DECIMAL STRINGS such as "1200" or "12.5". Booleans are booleans and ENUM values are strings. Never convert them with Number() for arithmetic. For limits and steps use a decimal-safe approach (string comparison helpers or a small decimal library), and send numeric values back as strings. Parameter definitions do not include inventor_parameter_name. Product endpoints return 404 for unknown, inactive or COMPONENT products. The per-parameter error codes are REQUIRED, OUT_OF_RANGE, NOT_IN_STEP, NOT_INTEGER, INVALID_OPTION, WRONG_TYPE and UNKNOWN_PARAMETER.
1. Dashboard at "/" for logged-in users showing exactly the products returned by GET /products (four in seeded data) as cards with image, name and short description. Handle empty and error states.
2. Product page at /products/[id] with the configurator generated ENTIRELY from GET /products/{id}/parameters: NUMBER and INTEGER as number inputs with min, max, step, unit and a slider where it helps; ENUM as select or segmented control; BOOLEAN as switch; labels from display_name; order by display_order; defaults prefilled. Do not hardcode any product or parameter in the frontend.
3. Client-side validation mirroring the parameter definitions for fast feedback, plus server validation through POST /products/{id}/validate-configuration (debounced) whose per-parameter errors are shown inline. The server result is authoritative.
4. Destination form (country code, optional region, city, postal code, address line) with the lengths from the OpenAPI Destination schema.
5. A "Request quotation" button that is disabled until the server says the configuration is valid. Submitting calls POST /quotations (implemented in F3's flow, wire the call here and navigate to the progress page).
6. Responsive, accessible (labels, focus states, error text tied to inputs).

Acceptance criteria: component tests that render a configurator from a fixture of parameters of every data type and check validation messages for each error code (REQUIRED, OUT_OF_RANGE, NOT_IN_STEP, NOT_INTEGER, INVALID_OPTION, WRONG_TYPE); a test proving a new parameter added to the fixture appears without code changes; Playwright flow from dashboard to a valid configuration.

Out of scope: quotation progress and history (F3), admin.
Open a pull request into main when done.
```

---

## F3. Quotation flow

**Mode:** Vibe. **Attach:** `docs/phase3/02-api-summary.md`, `docs/phase3/openapi-draft.yaml` (quotations paths), `docs/phase1/04-state-machines.md` (quotation), `docs/phase2/02-scheduling-engine.md` (stage breakdown and disclaimers). **Needs:** B5, B7, F2.

```text
Build quotation submission progress, history and detail pages.

Scope:
1. Progress page /quotations/[id]/progress polling GET /quotations/{id}/status every 3 seconds, backing off to 10 seconds, stopping at terminal states and pausing when the tab is hidden. Show a step indicator mapped from the status values (PENDING, CALCULATING, GENERATING_CAD, GENERATING_PDF, SENDING_EMAIL, SENT). Show friendly states for FAILED (safe failure_reason), REQUIRES_REVIEW ("we are reviewing your request") and EXPIRED. When SENT tell the user the quotation was emailed and link to its detail.
2. History page /quotations (paginated, newest first, status badges).
3. Detail page /quotations/[id]: product and configuration, total price and breakdown lines, stage durations (procurement, fabrication, assembly, packaging, transportation, total), the estimated delivery date or "estimate unavailable", the estimate_disclaimer text, expiration date and a countdown or expired badge, and a link to the order if present. Format dates with the user's locale and show the time zone for the expiry.
4. All numbers come from the API as strings and are displayed without recomputation. The UI never calculates a price, a duration or a date.

Acceptance criteria: tests with mocked timers for polling cadence, backoff and stop at terminal states; rendering tests for every status; estimate-unavailable rendering; expired quotation rendering; Playwright flow against the mock-worker stack (after P2) or MSW mocks until then.

Out of scope: confirmation and orders (F4), admin.
Open a pull request into main when done.
```

---

## F4. Confirmation and orders

**Mode:** Vibe. **Attach:** `docs/phase2/03-confirmation-and-reservation.md`, `docs/phase3/openapi-draft.yaml` (confirmations and orders). **Needs:** B8, F3.

```text
Build the secure confirmation page and the order pages.

Scope:
1. Route /confirm/[token]: on load call GET /confirmations/{token} (read-only preview). Show the quotation summary, price, delivery estimate, expiry and whether it can be confirmed (reason when not). It must NEVER auto-confirm on load. The customer must press the explicit "Confirm order" button, which calls POST /confirmations/{token}.
2. If the user is not logged in, send them to login and return to the same confirm URL afterwards. The POST requires the owner's session.
3. Handle every outcome with clear copy: success (show order and link), already confirmed (idempotent, show the existing order), QUOTATION_EXPIRED, TOKEN_REVOKED, INVALID_STATUS, INSUFFICIENT_STOCK (explain nothing was reserved and offer to request a new quotation), 404/410 generic messages with no information leak, 429 with retry hint.
4. Disable the button during the request to prevent double submission, and still rely on backend idempotency.
5. Send Referrer-Policy: no-referrer for this route and exclude the token from analytics and logging.
6. Orders: /orders list (paginated) and /orders/[id] detail with status badge.

Acceptance criteria: tests for each outcome; a test that the page never calls POST without a click; double-click test results in a single POST; token never appears in console logs or error reports (test with a spy); Playwright end to end with the Compose stack (after P2).

Out of scope: admin.
Open a pull request into main when done.
```

---

## F5. Admin UI

**Mode:** Vibe. **Attach:** `docs/phase3/02-api-summary.md`, `docs/phase3/openapi-draft.yaml` (admin paths), `docs/phase1/01-erd-core.md`. **Needs:** B9, F1.

```text
Build the administrator interface under /admin, visible and reachable only for users with role ADMIN (the backend enforces it, the UI also hides it).

Pages: materials (list with stock, reserved, available, lead time, current price; create and edit), price history with an "add new price" form (append-only, show the history, never edit), inventory adjustment with a required reason and display of the reserved floor, transport rates, pricing parameters (with a clear banner when values are the placeholder zeros), product and parameter management, quotation overview with REQUIRES_REVIEW queue and a "recalculate" action, orders overview with status actions, job monitor (status, attempts, last_error) and the stock reconciliation report.

Rules: forms validate with server error details; destructive or irreversible actions need a confirmation dialog; decimal values are strings end to end; no business computation in the browser.

Acceptance criteria: component tests for the append-only price form and the inventory floor error; route guard test for non-admins; Playwright smoke test for creating a material and adding a price.

Open a pull request into main when done.
```
