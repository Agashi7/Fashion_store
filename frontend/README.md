# Kovilpatti Silks — Storefront

Next.js 16 frontend for the Fashion Store backend, built per the Reconciled
Specification's "Frontend — Next.js 16 Structure" and "Stack at a Glance."
Developed phase by phase, mirroring the backend's WP-by-WP build in
`../backend`.

## Setup

```bash
npm install
cp .env.local.example .env.local   # point NEXT_PUBLIC_API_BASE_URL at the backend
npm run dev
```

The backend must be running (see `../backend/README.md` or the root
`docker-compose.yml` for Postgres + Redis) for anything beyond the
placeholder home page to do anything real.

## Regenerating API types

`src/lib/api/schema.d.ts` is generated from `openapi.schema.json` (a
checked-in snapshot of the backend's live OpenAPI schema) via
[`openapi-typescript`](https://openapi-ts.dev). When the backend's API
surface changes, regenerate both:

```bash
# from the backend, with its venv active and env vars set:
python -c "import json; from app.main import app; json.dump(app.openapi(), open('openapi.json', 'w'), indent=2)"
cp ../backend/openapi.json ./openapi.schema.json   # or wherever it was written
npm run generate:api-types
```

## Architecture notes (Phase F1 — Foundation)

- **Two Axios clients, not one.** `customerApi` and `staffApi`
  (`src/lib/api/index.ts`) are separate instances, each with its own
  silent-refresh interceptor bound to its own auth audience
  (`src/lib/api/create-client.ts`). `(shop)/` code only ever imports
  `customerApi`; `(admin)/` code only ever imports `staffApi` — there is
  no per-request "which token" ambiguity to resolve, matching the
  backend's own two separate JWT audiences (customer OTP session vs.
  staff/owner admin session).
- **Silent refresh is queued per audience** — concurrent 401s share one
  in-flight refresh call rather than each firing their own (a refresh
  token rotates on use, so a naive implementation would fail every
  request but the first).
- **Design tokens live in `globals.css`**, mapped into Tailwind's
  `@theme` so they're real utilities (`bg-surface`, `text-ink-soft`,
  `border-line`, `bg-accent`, ...), not one-off arbitrary values. A
  neutral placeholder palette (not the "indigo" or "black and red"
  directions explored in the standalone PDP mockup — neither was
  confirmed as the final brand). Swap the values once a direction is
  settled.
- **Cloudinary via a custom `next/image` loader**
  (`src/lib/media/cloudinary-loader.ts`) — the spec names this
  explicitly. Injects a transform segment into Cloudinary's own
  `secure_url` (`/upload/w_800,q_75,f_auto,c_limit/...`) rather than
  proxying or re-uploading anything.
- **EN/TA is a URL param, not a client toggle.** F1 originally built a
  persisted `LocaleProvider` (localStorage-backed), guessing the
  backend would want a client-side language preference. Building F2
  against the real catalog endpoints showed that's not how it actually
  works: only the PDP is localized, server-side, via `?lang=en|ta`
  (`products/service.py::localize_product_detail`) — the PLP has no
  Tamil support at all in v1. A URL param needs no client state, so
  `LocaleProvider` was removed rather than kept as unused, misleading
  infrastructure — see `(shop)/products/[slug]/page.tsx`'s two plain
  `<Link>`s.
- **The PLP/PDP are almost entirely link- and form-driven, not client
  state.** Category chips, in-stock/discount toggles, search, and the
  language toggle are all plain `<Link>`/`<form>` elements changing the
  URL — server-rendered, no JS required, fully crawlable. The one
  deliberate exception is the sort `<select>`
  (`components/shop/SortSelect.tsx`), which navigates on change for a
  standard PLP feel; variant selection on the PDP
  (`components/shop/PurchasePanel.tsx`) is real client state since the
  displayed price/stock genuinely depends on it.
- **"Add to Cart" was visibly, honestly disabled in F2**, not hidden and
  not faked — cart wiring was deferred to F3, and is now real (see
  below). The wishlist heart is still omitted for now: it needs customer
  auth UI that doesn't exist until Phase F5.
- **The anonymous cart identity is a header, not a cookie.**
  `X-Guest-Cart-Token` (`lib/cart/guest-token.ts`) is stored in
  localStorage and attached to every `customerApi` request by one
  interceptor (`lib/api/index.ts`) — matching cart/router.py's own
  documented contract exactly, including that sending it harmlessly
  alongside a logged-in request is fine (the backend prefers the
  authenticated customer when both are present).
- **Checkout is two backend calls, not one — and F3 stops at the first
  for prepaid orders.** `POST /cart/checkout/quote` (address in, full
  GST-itemised total + serviceability + COD eligibility out) is a pure
  preview; `POST /orders` is what actually places the order, deducts
  stock, and — for COD — confirms it immediately. For a `prepaid` order,
  placing it creates a real, pending order but does not open Razorpay:
  that's `POST /payments/create-order` plus the Checkout widget, and
  it's genuinely Phase F4's job (Module 3, not Module 2). The
  confirmation screen says so honestly rather than pretending payment
  happened.
- **Guest checkout needs no OTP** — `guest_phone` on `POST /orders` is
  enough; the backend auto-creates/reuses a guest `Customer` row from
  the phone number (Resolution Note #2). F3 doesn't touch the OTP/login
  flow at all.
- **Order history/detail/self-cancel moved from F4 to F5.** Originally
  planned for F4 alongside Razorpay, but `GET /orders`, `GET
  /orders/{id}`, and `POST /orders/{id}/cancel` all require a logged-in
  customer with no guest path at all (orders/router.py's own docstring:
  "a guest has no session to prove which order is theirs") — login is
  F5's job, so there's nowhere in the app yet these pages could actually
  be reached from. F4 narrowed to what's genuinely usable without
  login: completing the Razorpay payment flow, which works identically
  for guest and logged-in checkout.
- **The Razorpay widget is loaded on demand**
  (`lib/payments/razorpay.ts`), not globally via `next/script` — it's
  only ever needed on the checkout page's prepaid path, injected and
  cached the first time `initiatePayment` runs. The frontend's own
  success callback is explicitly treated as optimistic UI only, per the
  spec's own framing ("the webhook remains the sole source of truth") —
  there's no `/payments/verify` endpoint to call, so the confirmation
  screen says "confirming your order," never "confirmed."
- **A real backend bug, found by testing this against a live server**:
  `RazorpayGateway.create_order`/`refund_payment`
  (`backend/app/modules/payments/gateway.py`) let any `httpx` failure
  (an invalid key, a network blip) propagate as an unhandled exception
  — a bare 500 with no JSON body, which is indistinguishable from a
  real server bug to a shopper or to this frontend's error handling.
  Fixed to catch `httpx.HTTPError` and raise a clean `502` with a
  `detail` message; covered by two new backend tests exercising the
  real `RazorpayGateway` class directly (every other payments test uses
  the fake). A second, frontend-only bug came from the same testing
  pass: the payment-initiation error handler read `err.message` (an
  Axios client-side string) instead of the backend's actual `detail`
  field, unlike every other error handler in the app — fixed by
  extracting the duplicated detail-parsing logic (three copies in
  `checkout/page.tsx`, a fourth in `store/cart-store.ts`) into one
  shared `lib/api/error-message.ts`.

## Phase status

- [x] **F1 — Foundation**: Next.js 16 scaffold, Axios API client + silent
      refresh, dual auth (customer/staff), base layout, generated API
      types
- [x] **F2 — Catalog & Discovery**: PLP (category browsing, search,
      sort, in-stock/discount filters, pagination) and PDP (gallery,
      variant selection, EN/TA localization, fabric/care/delivery
      estimate, related products, reviews + fit feedback) as Server
      Components, Cloudinary image loader. Verified against a live
      backend with seeded data, not just typechecked.
- [x] **F3 — Cart & Checkout**: Zustand cart store wired to every real
      cart endpoint (add/update/remove/coupon), guest cart token
      plumbing, PDP "Add to Cart" now real (with a quantity stepper),
      header cart badge, cart page, and a full checkout flow (address →
      live GST-itemised quote → COD/prepaid placement). COD is complete
      end to end, verified by actually placing a real order against a
      seeded backend and confirming stock deducted and the order
      auto-confirmed — not just exercised in the browser.
- [x] **F4 — Payments (Razorpay Checkout)**: the prepaid checkout path
      now opens the real Razorpay Checkout widget (`POST
      /payments/create-order` + `checkout.js`), with a genuine
      dismissed/failed/retry flow (PAY-3) rather than a placeholder.
      Order history/detail/self-cancel moved to F5 — they need a
      logged-in customer, which doesn't exist in the app until then.
      Verified against a live backend to the real external boundary:
      placed a real prepaid order, confirmed the correct GST-itemised
      total, and confirmed the payment-initiation failure path (no real
      Razorpay credentials exist in this environment) degrades to a
      clean, honest retry UI rather than crashing — which is also how
      this surfaced a real backend bug (a Razorpay API failure was
      crashing as a bare 500) fixed in the same pass. Full Razorpay
      Checkout *completion* needs real Razorpay test-mode keys to
      verify beyond this point.
- [ ] F5 — Account
- [ ] F6 — Admin Foundation & Fulfillment
- [ ] F7 — Admin Operations
