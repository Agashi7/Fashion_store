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
  below). The wishlist heart was also omitted at this point — it needs
  customer auth UI that didn't exist until Phase F5, where it's now
  wired in (see the F5 notes below).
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

## Architecture notes (Phase F5 — Account)

- **Login lives at `(shop)/login`, not `(shop)/account/login`.** The
  account section is guarded by a layout that redirects to login when
  logged out — nesting the login page itself under `/account` would
  create an infinite redirect loop the moment it tried to render.
- **Email login/register plus phone OTP, one form, four modes.** The
  backend exposes both (`POST /customers/otp/verify` and `POST
  /customers/login` / `/register`); the login page is a single client
  component switching between `otp-phone` / `otp-verify` / `email-login`
  / `email-register` local state rather than four separate routes, since
  they share the "then redirect to `?next=`" behaviour.
- **A real, reproducible bug found by testing a hard page load against
  `/account/*`, not just a client-side navigation to it**: the account
  layout's guard used `useIsAuthenticated()`
  (`useSyncExternalStore`-backed, SSR-safe default `false` since
  `getServerSnapshot` can't read `localStorage`) directly in a
  `useEffect` that redirects to `/login` when logged out. On a hard page
  load straight into a guarded route — a refresh, a bookmark, a WhatsApp
  deep link — that hook's value is still at its SSR-safe `false` on the
  very first effect flush; the *real* value only lands a render later,
  by which point the redirect effect has already fired and bounced a
  genuinely logged-in shopper back to `/login`. Confirmed with a
  Playwright repro (log in, then a **hard** `page.goto('/account')`) and
  fixed in `lib/auth/tokens.ts` (`checkAuthOnMount`) + `account/layout.tsx`:
  the mount check now does a direct, non-hook `isAuthenticated()`
  localStorage read instead of trusting the hydration-safe snapshot.
  Purely client-side navigation between `/account/*` pages was never
  affected — only a genuine full page load was.
- **A second real backend bug, found the same way**: `CORS_ORIGINS` is
  typed `list[AnyHttpUrl]` in `app/core/config.py`, and pydantic's
  `AnyHttpUrl` normalizes a bare origin by appending a trailing slash
  (`"http://localhost:3000"` → `"http://localhost:3000/"`). Browsers
  never send a trailing slash in the `Origin` header, so
  `CORSMiddleware(allow_origins=[str(o) for o in settings.CORS_ORIGINS])`
  rejected every request from a properly configured origin — CORS only
  "worked" by accident when `CORS_ORIGINS` was left unset and
  `app.main`'s hardcoded no-trailing-slash fallback kicked in instead,
  which is exactly what every prior phase's verification had been
  running against. Setting `CORS_ORIGINS` explicitly (as `.env.example`
  itself documents) broke every browser request with "blocked by CORS
  policy," reproduced with a plain `curl -X OPTIONS` against the
  backend. Fixed with `.rstrip("/")` in `app/main.py`; regression test
  in `backend/tests/test_cors_config.py`.
- **The wishlist heart lives in `PurchasePanel`**, gated by
  `useIsAuthenticated("customer")` — an unauthenticated click redirects
  to `/login?next=<pdp path>` instead of failing silently or hiding the
  heart. It fetches the shopper's full wishlist once per mount and
  derives `isWishlisted` for the *currently selected variant* (not the
  product as a whole — a heart follows the exact size/colour, matching
  `WishlistItemOut.variant_id`), re-deriving on a variant switch without
  a re-fetch. A `hasToggledWishlist` ref guards against a genuine (if
  narrow) race: if the initial `GET /wishlist` is still in flight when
  the shopper clicks the heart, its `.then(setWishlist)` resolving after
  the toggle's own optimistic update would otherwise silently revert a
  successful add/remove in the UI while the backend already has it.
- **Order cancel eligibility is a client-side guess, not a backend
  contract.** `account/orders/[id]/page.tsx` shows a Cancel button for a
  small hardcoded set of statuses (`placed`/`confirmed`/`packed`); the
  actual cutoff is server-configured
  (`store_settings.cancellation_cutoff_status`) and isn't exposed to the
  storefront. This only decides whether to *show* the button — the
  backend's own rejection is the real enforcement, and its error message
  (via the shared `errorMessage()` helper) is what a shopper sees if the
  guess is wrong. Documented inline in the file, not a silent
  simplification.
- **Returns are submitted as multipart form data** (`lib/api/orders.ts`
  `requestReturn`), since `POST /orders/{id}/return` accepts an optional
  photo upload alongside the reason — the only multipart submission
  outside catalog-ops admin work.
- **Wallet is read-only in the storefront.** Credits/debits
  (`WalletLedgerOut`) are staff-issued only (goodwill credit, refund to
  wallet); there's no customer-facing top-up or spend action, just the
  balance and statement (`account/wallet/page.tsx`).
- **Data & Privacy (`account/data-request/page.tsx`) is DPDP
  export/deletion self-service** (Module 5.4, India's Digital Personal
  Data Protection Act) — file a request, see its status and due date.
  Resolution is staff-only; the page has no admin-side actions.
- **The profile page reuses the render-time form-seeding pattern** from
  `PurchasePanel`'s variant reset (`seededFor` tracking `customer.id`)
  rather than a `useEffect`, for the same `set-state-in-effect` lint
  reason. Every page's initial data fetch uses a direct
  `.then(setState)`/`.catch(...)` chain in its effect rather than
  calling a locally-declared `async function load()` — a call to a
  same-file function is exactly what that lint rule flags (regardless
  of the callee being `async`), while a promise chain written inline,
  or a call to a function imported from another file (e.g. a Zustand
  store action), is not.

## Architecture notes (Phase F6 — Admin Foundation & Fulfillment)

- **Two URL namespaces, one app.** `(shop)/` and the new `src/app/admin/`
  are siblings under the same root layout — `/admin/*` is a real path
  segment (not a route-group, unlike `(shop)`), so it needs no rewrite
  or subdomain to stay clearly separated from the storefront.
- **`admin/login` is a sibling of the guarded section, not nested under
  it — via a nested route group, not a second top-level one.** The
  guard shell lives at `admin/(guarded)/layout.tsx`; `(guarded)` is
  invisible in the URL, so its children resolve to `/admin`,
  `/admin/orders`, etc., while `admin/login/page.tsx` sits outside that
  group at `/admin/login`, unwrapped by the guard. Same reasoning as
  `(shop)/login` vs `(shop)/account` in F5 — nesting login under the
  guard it redirects to would loop.
- **A real backend gap, found while building this phase, not just
  found-and-immediately-obvious**: the customer/admin-shared `OrderOut`
  carried no customer name/phone or shipping address at all — every
  field needed to actually run a fulfillment queue. `orders/documents.py`
  already computed exactly this (via `get_customer_display_name` /
  `get_display_address`) to render invoice/packing-slip/shipping-label
  PDFs server-side, but nothing surfaced it over the JSON API a
  browser-based admin UI has to use. Added `customer_name`,
  `customer_phone`, and `shipping_address` to `OrderOut` in
  `backend/app/modules/orders/schemas.py` — additive, so it's harmless to
  a shopper viewing their own order (their own name/phone/address) and
  required for `admin/orders` to render anything useful. Covered by a
  new backend test (`test_admin_queue_exposes_customer_and_shipping_address`).
- **There's no `GET /orders/admin/{id}`** — only the queue list
  (`GET /orders/admin`). `lib/api/admin-orders.ts`'s `getAdminOrder`
  fetches the full list and finds the one order client-side rather than
  routing around the gap with a new endpoint; noted here instead,
  matching this codebase's practice of documenting a real backend gap
  over inventing a workaround for it.
- **The status-update dropdown only offers the real next states**
  (`ALLOWED_NEXT_STATUSES` in `lib/api/admin-orders.ts`, mirroring
  `orders/service.py`'s `_ALLOWED_TRANSITIONS`) — same "client-side
  guess, backend enforces" pattern as the storefront's
  `CANCELLABLE_STATUSES`. Picking an illegal transition isn't possible
  through the UI, but the 409 the backend would return is still the
  real enforcement.
- **Invoice/packing-slip/shipping-label are fetched as blobs, not
  linked.** Those endpoints require the staff Bearer token, which a
  plain `<a href>` can't attach — `fetchOrderDocument` fetches with
  `responseType: "blob"` and hands back an object URL the button opens
  in a new tab. Verified end to end: fetched a real invoice PDF this
  way and confirmed it's a genuine `%PDF-1.7` document, not an error
  page or an empty blob.
- **The admin dashboard is two different pages behind one route**,
  not one page that half-403s. `GET /reporting/dashboard` is
  `require_owner` (Module 13.1 carves financial reports out of the
  Staff role explicitly — not a judgment call like the catalog
  endpoints), so `admin/(guarded)/page.tsx` renders the real summary
  (today's orders/revenue, low stock, top sellers) for an owner and a
  plain "confirmed orders" count — from `GET /orders/admin`, which
  staff *can* call — for everyone else, rather than showing a staff
  member their own 403.
- **The Team nav link and page are owner-only**, gated the same way:
  hidden from staff in the nav (`staff.role === "owner"`), and if a
  staff account reaches `/admin/staff` directly anyway, `GET /staff`
  403s and the page shows that message with the "add staff" action
  hidden rather than left clickable to fail on submit. Verified both
  directions with real owner and staff accounts, not just by reading
  the role check.
- **Deliberately-triggered 403s show up as Chromium's own
  "Failed to load resource" console lines** when testing the staff-role
  denial above — this is the browser's standard network-panel logging
  for any non-2xx XHR/fetch response, not a JS error our code raised
  (no `pageerror` fired, and the page itself rendered the denial
  message correctly). Expected noise for that one deliberately-adverse
  scenario, not a regression in the "zero console errors" bar every
  other phase's verification holds to.
- **The staff auth guard reuses `checkAuthOnMount` from F5** (see F5's
  notes on the hydration-timing redirect race in `lib/auth/tokens.ts`)
  rather than re-solving the same problem — `admin/(guarded)/layout.tsx`
  is structurally identical to `(shop)/account/layout.tsx`, just for the
  `"staff"` audience.

## Architecture notes (Phase F7 — Catalog Ops & CRM)

- **F7 is a split, not the original plan.** The F6 summary described a
  single "F7 — Admin Operations" covering catalog, logistics, returns,
  wallet, CRM, reviews, content, compliance, reporting, and broadcasts —
  eight backend modules in one phase, well past the granularity every
  other F-phase held to (roughly one or two modules each). Split here
  into F7 (Catalog Ops + CRM — this phase), F8 (Logistics/Returns/
  Reviews), and F9 (Content/Compliance/Marketing/Reporting) instead of
  either asking to re-scope mid-flow or shipping eight modules at a
  shallower verification depth.
- **A real backend gap, found while building the catalog list page**:
  `GET /products` (the public PLP query) hardcodes
  `Product.is_active.is_(True)` — reasonable for the storefront, but it
  means staff could never find, let alone re-activate, a deactivated
  product through it. Added `GET /products/admin`
  (`backend/app/modules/products/{router,service}.py`,
  `admin_list_products`) — staff-gated, no `is_active` filter unless
  explicitly asked for, no caching. Registered ahead of the existing
  `GET /products/{slug}` route (a request for the literal path
  `/products/admin` would otherwise match that route with
  `slug="admin"` — same ordering trap this file's own `export.csv`
  route already comments on). Covered by a new backend test.
- **A second, more consequential real bug, found by testing image
  upload against a live backend with no real Cloudinary credentials
  (this environment doesn't have one, same situation as F4's Razorpay
  testing)**: the Cloudinary SDK's `ValueError: Must supply api_key`
  went completely unhandled, and the resulting 500 reached the browser
  with **no CORS header at all** — Chrome reported "blocked by CORS
  policy" instead of the real error, and axios's caller never got a
  response object to read `detail` from (a CORS-blocked response looks
  like a network error, not an HTTP error). This isn't specific to
  image upload — it's how *any* unhandled exception anywhere in the
  app now behaved, silently, until this phase's testing happened to hit
  one. Registering `@app.exception_handler(Exception)` alone does
  *not* fix it: Starlette's own `build_middleware_stack()` specifically
  pulls an `Exception`/500 handler out and uses it as
  `ServerErrorMiddleware`'s handler rather than adding it to
  `ExceptionMiddleware`'s table — and `ServerErrorMiddleware` sits
  *outside* `CORSMiddleware` by design, so even a registered handler's
  response never passes back through CORS. Fixed in `backend/app/main.py`
  by adding the `Access-Control-Allow-Origin` header by hand inside the
  handler. Covered by a new backend test that registers a
  route that always raises and asserts the resulting 500 carries the
  header.
- **Wallet adjustment is owner-only; viewing isn't.** Mirrors
  `wallet/router.py`'s own split (`require_any_staff` to view,
  `require_owner` to credit/debit) — the customer detail page shows the
  wallet statement to any staff member but only renders the
  credit/debit form when `useStaffStore().staff.role === "owner"`.
  Verified with two real accounts: an owner sees and successfully uses
  the form; a staff account sees the statement but no form at all,
  never a 403 after the fact.
- **No admin image *delete* endpoint exists** (closed in F72) — only upload, with
  `is_primary` set at upload time. Noted in `lib/api/admin-catalog.ts`
  and left as a known gap rather than a new endpoint invented for it: a
  mis-uploaded image is rare, and staff can still add a correct one.
- **Stock is adjusted by delta, not set directly** — `POST
  /products/admin/variants/{id}/adjust-stock` takes a signed delta and a
  reason (a physical-shop sale or a correction), not a "set stock to
  X" absolute value, so the variant row's "Adjust stock" control is a
  ± quantity + reason form, not an editable stock number.
- **`GET /products/admin` returns full `ProductAdminOut` rows
  (variants and images inline)**, not a lightweight list item — fine at
  this store's catalog size, but worth revisiting if the catalog grows
  large enough that N+1-shaped payloads become a real cost.
- **CSV export/import (Module 9.2) is exposed as-is**: "Export CSV"
  fetches the blob and opens it (same pattern as F6's invoice
  download — the endpoint needs the staff Bearer token, so a plain
  `<a href>` can't authenticate it), and "Import CSV" posts a chosen
  file and surfaces the returned created/updated/error counts inline.
  Verified round-trip against a live backend: exported the seeded
  catalog, confirmed the CSV content directly.

## Architecture notes (Phase F8 — Fulfillment Support)

- **No backend changes this phase** — the first F-phase without one.
  `CODRemittanceOut`, `ReturnOut`, and `ReviewOut` were all already
  sufficient for a working admin UI (unlike F6's `OrderOut` or F7's
  missing `GET /products/admin`), though each is missing a
  nice-to-have field (see below) — worth a real backend addition later,
  but not blocking.
- **Enriched client-side by reusing existing admin list endpoints,
  not new backend fields.** `CODRemittanceOut` has no customer/shipping
  info; `ReturnOut` has no product/customer info; `ReviewOut` has
  `product_id` but no `product_name`. Each admin page (logistics,
  returns, reviews) fetches the relevant list *and* the full admin
  orders/products list once (`listAdminOrders()` from F6,
  `listAdminProducts()` from F7), builds an id→row lookup map, and reads
  customer name/shipping city/product name/line item off of that —
  rather than adding three narrow fields to three schemas for what's
  fundamentally the same shape of gap already solved twice.
- **COD reconciliation is genuinely a three-state cash workflow, not a
  simple approve/reject** — pending → collected → remitted, with
  discrepancy (COD-5) as a real fourth state when a remitted amount
  doesn't match what was collected. `admin/logistics/page.tsx` shows a
  different action form per status (mark-collected only from pending;
  record-remittance from both collected *and* discrepancy, since a
  discrepancy is corrected by remitting again, not by starting over).
  This was verified for real, not just read off the backend: an amount
  typo while testing put a live remittance into `discrepancy` by
  accident, and the fix (recording the correct amount from that state)
  cleanly resolved it to `remitted` — an unplanned but genuine test of
  the whole state machine, including the one path (discrepancy →
  remitted) that's easy to leave unexercised.
- **Refund type on a return approval defaults on the backend, not the
  frontend.** The resolve form's dropdown includes an explicit "use the
  default" option (blank) alongside the two real `RefundType` values,
  matching `ReturnResolveIn.refund_type`'s own optionality — REV-3's
  "gateway refund for prepaid, store credit for COD" rule lives in
  `returns/service.py`, not duplicated here. Verified against a live
  COD order: leaving the dropdown on default resolved to
  `STORE_CREDIT`, and the customer's wallet balance increased by
  exactly the order item's line total.
- **A review's photo and a return's photo are both just a link**
  (`target="_blank"` to the Cloudinary URL), not an inline thumbnail —
  unlike the catalog page's product image grid, there's exactly one
  photo per row here and it's only relevant while actively moderating,
  so a full preview grid felt like more chrome than the workflow needs.
- **Reviews-auto-publish is a store setting
  (`store_settings.reviews_auto_publish`) this phase doesn't touch** —
  no settings admin page exists yet in this build. Left for whenever
  general store settings get a page, not invented here just to
  surface one toggle.

## Architecture notes (Phase F9 — Content, Compliance & Marketing)

- **No backend changes this phase either** — the second F-phase in a
  row without one (after F8). `BannerOut`/`CmsPageAdminOut`,
  `DataRequestOut`, `SalesReportOut`/`ReturnsReportOut`, and
  `BroadcastOut`/`BroadcastCreateIn` were all already sufficient;
  `schema.d.ts` needed no regeneration.
- **Two RBAC tiers on one nav bar, for real this time.** Every prior
  admin page was `require_any_staff`; F9 is the first phase to mix
  both tiers within itself. Content (banners + policy pages) stays
  `require_any_staff` — day-to-day copy upkeep, explicitly not
  financial. Compliance (DPDP export/deletion queue), Reporting
  (sales/returns), and Marketing (WhatsApp broadcasts) are all
  `require_owner` — added to `OWNER_NAV_ITEMS` in
  `admin/(guarded)/layout.tsx` alongside the existing Team link, so
  Staff-role logins never even see them in the nav (the backend would
  403 anyway; this just avoids a dead link).
- **DataRequestOut needed the same enrich-client-side treatment as
  F8's thin schemas** — no customer name/phone on the row itself, just
  `customer_id`. Each row fetches its own `getCustomer()` (F7's admin
  customer lookup) rather than adding fields to a schema that's
  intentionally minimal (see compliance/router.py's own docstring on
  why the admin queue stays lean).
- **A broadcast's own state machine is two steps by design, and the
  admin UI mirrors it exactly, not around it.** `POST
  /marketing/broadcasts` only ever creates a `draft` — never sends
  anything. `sendBroadcast()` calls `POST .../send`, which the backend
  treats as "dispatch," not "deliver": it flips `draft → scheduled` and
  hands off to a Celery task (`send_broadcast.delay()` or `.apply_async`
  for a future `scheduled_at`) that does the real per-recipient sending
  and only then moves `scheduled → sending → sent`. Verified live: with
  no Celery worker running in the verification environment, a broadcast
  correctly stopped at `scheduled` / "Sent to 0 customers" right after
  clicking "Send now" — matching the backend's own documented design
  (`marketing/service.py`'s module docstring calls this split "a real
  safety property, not just an API-shape preference"), not a bug to
  chase down.
- **The marketing template dropdown is a hardcoded list of one, on
  purpose.** `message_template` is validated server-side against
  `whatsapp/templates.py`'s `TEMPLATE_REGISTRY`, and exactly one entry
  is `category="marketing"` (`festival_sale_announcement`) as of this
  build. `MARKETING_TEMPLATES` in `lib/api/admin-marketing.ts` is that
  one real option, not a freeform text input or a placeholder list —
  adding a second marketing template later means adding a second array
  entry, not redesigning the form.
- **No banner image upload endpoint exists** — `BannerCreateIn` takes a
  plain `image_url` string, so the create-banner form is a URL text
  field (e.g. paste a Cloudinary link), same media pipeline as product
  images but without a dedicated upload route for banners specifically.
  Documented as a known, non-blocking gap rather than inventing a new
  backend endpoint for it.
- **No DELETE endpoint for CMS pages, matching the backend's own
  reasoning** (`cms/router.py`'s docstring: an owner could otherwise
  remove a launch-readiness policy page by accident) — the pages admin
  UI is create + edit only, with no delete action offered anywhere.
- **Verified against a live backend, not just typechecked:** signed in
  as Owner and, in one Playwright pass each, created and activated a
  banner, created a policy page and edited its content with a save
  round-trip, exported a real pending DPDP data-export request (the
  backend actually flipped it to `completed` and returned a genuine
  profile/orders/reviews JSON blob), rejected a pending deletion
  request with a reason and confirmed it moved to `rejected` with the
  note visible, viewed the sales and returns reports with real seeded
  order/return data and confirmed the totals matched the underlying
  rows, downloaded real CSV and XLSX report exports (content-type and
  file signature checked, not just a 200), and created a broadcast
  through to a real `scheduled` dispatch. Zero unexpected console
  errors across the whole run. `tsc --noEmit`, `eslint`, and a clean
  production build all pass.

## Architecture notes (Phase F10 — Coupon Admin & Store Settings)

- **Not part of the original F1–F9 plan** — added after a direct status
  review turned up two real backend capabilities with no frontend at
  all: coupon CRUD (`/coupons`) and store settings + serviceable
  pin-code management (`/settings`, `/settings/pincodes`). Both existed
  in the backend since WP02/early catalog work; this phase is purely
  closing that gap, not new backend scope.
- **Two RBAC tiers in one phase, like F9.** Coupons
  (`admin/coupons/`) is `require_any_staff` — added to the
  staff-visible `NAV_ITEMS`, matching the backend's own framing of a
  discount code as catalog/marketing upkeep, not a financial control.
  Settings (`admin/settings/`) is `require_owner` throughout — added to
  `OWNER_NAV_ITEMS` — since it covers payout bank details, GST/tax
  rate, and COD policy.
- **`CouponOut` has no scope fields.** A coupon's category/product
  restriction is set once at creation via `CouponCreateIn.category_ids`/
  `product_ids`, but never comes back on `CouponOut`, and
  `CouponUpdateIn` has no way to change it afterward either. The create
  form still offers scoping (a real, useful capability, and verified to
  actually write `coupon_scopes` rows), but there's no way to see or
  edit a coupon's scope again once it's created — a genuine, documented
  backend gap, not a frontend omission.
- **Bank details are write-only, deliberately.** `StoreSettingsOut`
  only ever returns a masked account number
  (`BankDetailsMaskedOut.account_number_masked`) — the real number is
  encrypted at rest (`app.core.encryption`) and never leaves the
  backend once written. The settings page's bank-details form is a
  separate always-blank sub-form for exactly that reason: there's
  nothing to prefill it with, only a one-line "currently on file"
  summary built from the masked fields.
- **A real bug found and fixed during live verification, not just a
  backend quirk this time:** after saving bank details, the "currently
  on file" summary didn't update — `BankDetailsForm` cleared its own
  input on success but never told its parent (`StoreSettingsPage`)
  about the new `StoreSettingsOut` it got back, so the parent's stale
  `form.bank_details` kept rendering "No bank details on file yet"
  even though the save had genuinely gone through (confirmed via a
  direct DB check: `bank_account_details_encrypted` was populated).
  Fixed by having `updateBankDetails`'s result flow back up through an
  `onSaved` callback that updates the parent's `settings`/`form` state,
  then re-verified live that the summary line updates immediately after
  a save.
- **Verified against a live backend:** created a flat coupon with a
  minimum order value, created a second percent coupon scoped to a
  real category and confirmed the `coupon_scopes` row via a direct DB
  query, toggled a coupon inactive, edited and saved general store
  settings (business name, GST number) and confirmed the row in
  `store_settings`, saved bank details and confirmed both the encrypted
  column was populated and the UI's masked summary reflected it,
  attempted to add an already-configured pin code and confirmed the
  backend's real 409 surfaced as a clean inline error rather than a
  crash, then added a genuinely new pin code and toggled its COD flag.
  Zero unexpected console errors. `tsc --noEmit`, `eslint`, and a clean
  production build all pass.

## Architecture notes (Phase F11 — Audit Log Viewer)

- **Closes the last identified backend-without-frontend gap.** A
  systematic pass over every one of the backend's 17 routers against
  the frontend's `admin-*.ts` clients turned up exactly one remaining
  capability with no page: `GET /audit-log` (owner-only, Module 13.2).
  Every write action across the whole admin app — coupon changes,
  store settings, order status transitions, banner/CMS edits, COD
  remittances, returns, reviews, broadcasts, DPDP requests — already
  calls `record_audit(...)` in its own service and has been landing
  rows here the entire time; this phase is just the first place to
  read them back.
- **One page, three moving parts.** `admin/audit-log/page.tsx` filters
  by `entity_type`/`entity_id` (free-text, not a fixed dropdown — the
  set of entity types spans a dozen-plus modules and grows with the
  app, so a hardcoded list would drift), paginates via `limit`/`offset`
  (a filter change always resets to offset 0 — a stale page deep into
  results after narrowing the filter would silently show nothing), and
  resolves `staff_id` to a name via `listStaff()` (F6) built into an
  id→name lookup — falling back to the raw ID if that call 403s, since
  a name lookup failing shouldn't take down the whole log.
- **The before/after diff is real, not decorative.** Each row expands
  to two pretty-printed JSON panes read straight from
  `before_value_json`/`after_value_json`. Verified live against a
  `store_settings.update` row from F10's own bank-details save: "After"
  correctly showed `{}` — not a bug, but `settings/router.py` deliberately
  excluding `bank_details` from what it hands to `record_audit`, so a
  partial account number never lands in the audit trail even as a diff
  fragment. The UI just renders what the backend chose to record.
- **Verified against a live backend** with the real audit trail
  accumulated across every prior phase's own verification (25 distinct
  action/entity-type combinations, spanning F6 through F10) still on
  disk: confirmed the full unfiltered list renders in the right order,
  expanded a `store_settings.update` row and matched its diff against
  the case above, filtered by `entity_type=coupon` and got exactly the
  three rows from F10's coupon testing, cross-checked an
  `entity_type`+`entity_id` combination against a direct API call and
  got the same two rows back, and confirmed pagination's "Older" button
  correctly disables once a page returns fewer than the page size.
  Zero unexpected console errors. `tsc --noEmit`, `eslint`, and a clean
  production build all pass.

## Architecture notes (Phase F12 — Home Page Redesign)

- **`/` split from the PLP.** Started as a design-canvas exploration
  (a FASCO-inspired marketing mockup), then built into the real app.
  `/` is now a marketing home page; the filter/sort/search/pagination
  page that used to live there moved to `/products` (`ProductsPage`,
  formerly `ShopHome`). Every internal link that meant "go browse" —
  the header search form, `CategoryChips`, cart/checkout's "Continue
  shopping" — now points at `/products`; the header logo is the one
  link that correctly still points at `/`, since that's genuinely home
  now.
- **No fabricated content shipped, even though the design concept had
  some.** The canvas mockup that inspired this page included a
  countdown-timer "deal of the month," site-wide customer testimonials,
  and an anonymous WhatsApp phone-number signup form — none of which
  the backend can honestly back (no expiring-deal concept, no
  cross-product testimonial endpoint, no public marketing-consent
  endpoint for a non-customer). Rather than ship invented urgency or
  fake customer quotes on the real storefront, each was replaced with
  a real equivalent or dropped: the countdown became a genuine
  best-current-discount pick (`listProducts(sort="discount_desc",
  limit=1)`, hidden entirely when nothing is on sale), testimonials
  were dropped outright, and the WhatsApp form became a "Sign In" CTA
  to `/login` (marketing consent is already a real toggle on the
  account page, F5) rather than a form with nowhere real to submit to.
- **Hero is real active banners, not a static image.** `GET /banners`
  (public, F9's admin CRUD writes to it) is already filtered
  server-side to `is_active` rows within their date window and ordered
  by `sort_order` — nothing left for the frontend to filter. Renders up
  to 3 side by side, falls back to a plain branded panel linking to
  `/products` when there are zero active banners (a brand-new store's
  honest starting state, not an error).
- **New Arrivals' category pills are genuinely data-driven**, not the
  design mockup's hardcoded "Sarees / Kurtas / Everyday Wear" guess —
  they render whatever top-level categories actually exist
  (`getCategoryTree()`), so they can never link to a category that
  isn't real. Caught during live verification: the real seeded catalog
  turned out to have a `Blouses` category too, which the pills picked
  up automatically with no code change needed.
- **A real bug found and fixed during this phase, not a data quirk:**
  the new home page has no `searchParams` and no dynamic route
  segment (unlike `/products` or the PDP), so Next.js tried to
  **statically prerender it at build time** — running its data fetches
  against whatever backend happened to be reachable during `next
  build` and baking that one snapshot into the static output. A
  production build with no backend running failed outright
  (`ECONNREFUSED`); one with a backend running would have shipped
  stale build-time data forever. Fixed with `export const dynamic =
  "force-dynamic"`, so every request renders fresh (the underlying
  `fetch` calls still get their own 60s `revalidate` caching
  independently).
- **No public route renders a CMS policy page yet.** The story
  section's "Our Story" copy has no link to a fuller About page for
  exactly this reason — `GET /pages/{slug}` (F9's CMS backend) has no
  frontend viewer anywhere in the app. Documented as a known,
  non-blocking gap rather than linking to a route that doesn't exist.
- **Verified against a live backend**, including the "no active
  banners" fallback (the one existing banner from F9's own testing
  was left disabled), then re-verified the real-banner path after
  activating it through the actual admin API — confirming the
  server-rendered HTML carried the real title/link, not just that the
  component compiled. Confirmed the discount section correctly stays
  hidden when the only discounted product in the catalog is inactive
  (matches `/products/admin` vs `/products` visibility rules from
  F7), category pills link to real category IDs and actually filter
  `/products`, and checked the page at phone width. Zero unexpected
  console errors (the one console warning seen — `next/image`'s
  loader-can't-verify-width notice on a non-Cloudinary test banner
  image — is F1's documented loader passthrough behavior, not new).
  `tsc --noEmit`, `eslint`, and a clean production build all pass.

## Architecture notes (Phase F13 — Exact Design Implementation)

- **The approved design, section for section** — two-row header
  (serif wordmark, search, account link, cart) over a category strip;
  three-panel hero; full-bleed craft strip; deal of the month with a
  countdown; new-arrivals grid behind category pills; dark story
  banner; trust badges; testimonials; WhatsApp signup; four-column
  footer. F12 had shipped a plainer subset of this; F13 is the whole
  thing.
- **Still no fabricated content — the design's invented bits were made
  real instead of faked.** This is the same line F12 drew, held under a
  "make it exact" brief:
  - The countdown runs to **the actual end of the current month**. A
    "Deal of the Month" really does expire when the month does, so the
    urgency is true; `Countdown` takes a deadline as a prop and the one
    caller passes a real one. Nothing computes a fake deadline.
  - Testimonials are **real approved reviews**, gathered from the
    newest products via `GET /products/{slug}/reviews` (the backend has
    no site-wide "top reviews" endpoint) and sorted by rating. The
    section is dropped entirely when a store has none. The design's
    city line under each name is gone: `ReviewOut` has no city, and
    inventing one would be the exact thing being avoided.
  - The WhatsApp signup is a **working entry point**, not a decorative
    input: it submits the number to `/login`, which now seeds its OTP
    field from a `phone` search param, so the flow continues into the
    real consent toggle on the account page. No public endpoint lets an
    anonymous visitor opt in directly, so it routes through the one
    that exists.
  - "Read our story" only renders **when the owner has actually
    published the `about-us` page** — checked server-side rather than
    linking into a 404.
- **A public CMS page viewer finally exists** (`(shop)/pages/[slug]`,
  `lib/api/cms.ts`). F9 built the admin side and F12's notes flagged
  the missing reader as a known gap; the design's story link and the
  footer's policy links are what made it worth closing. Content is
  rendered as plain text with `whitespace-pre-line`, never as HTML, so
  markup a staff member types is shown rather than executed.
- **Hero panels degrade through real data, never into filler.** Active
  banners fill the two flanking panels first; a store with fewer than
  two falls back to real top-level categories, using each category's
  own `banner_image_url` when it has one and a tinted block when it
  doesn't. Every panel links somewhere real, and the centre headline is
  the campaign banner's own title — owner-controlled copy, not a
  hardcoded "Diwali Dhamaka".
- **One band, not a layout rewrite.** The design's craft strip runs
  edge to edge inside a layout whose `main` is a centered
  `max-w-6xl` container. Rather than unwrap `main` and re-wrap every
  other route's several return paths, globals.css gained a
  `.full-bleed` escape (`width: 100vw; margin-inline: calc(50% - 50vw)`)
  plus `overflow-x: hidden` on `body` to absorb the scrollbar width
  that trick otherwise leaks. Verified at 0px horizontal overflow on
  both desktop and phone widths.
- **A real regression, caught and fixed inside the phase:** giving the
  shop layout a category strip made it `async`, and because that layout
  wraps the *statically prerendered* shop pages (`/cart`, `/login`,
  `/account/*`), `next build` started fetching the catalog at build
  time — a build on a machine with no backend died on `ECONNREFUSED`,
  the same failure mode F12 fixed for the home page. Proved it by
  stopping the backend and rebuilding (exit 1), then fixed it by making
  the strip's fetch failure-tolerant: a nav garnish on a layout that
  wraps every page must never be able to take down the page or the
  build, so it degrades to no strip and heals on the next 60s
  revalidation. Re-ran the same backend-less build to confirm exit 0.
- **Verified against a live backend:** every section rendered with real
  data (an active banner as the hero campaign, a genuinely discounted
  product as the deal at its real 7% and ₹1,299, three real products in
  the grid, one real 4-star review as the single testimonial), the
  story link resolved to the real CMS page, the signup form landed on
  `/login` with the number prefilled, and the category and On Sale nav
  links resolved to genuinely filtered PLP queries. Checked at desktop
  and phone widths, zero unexpected console errors.
  `tsc --noEmit`, `eslint`, and a clean production build all pass.

## Architecture notes (Phase F14 — PDP Design Implementation)

- **The approved Figma PDP, built onto the real product data** —
  breadcrumb, a gallery with prev/next stepping and a thumbnail strip,
  serif title with a rating that links to the reviews, price with
  MRP strike-through and discount badge, colour-then-size selectors,
  quantity, add to cart, a collapsible size guide, fabric/care/delivery
  rows, a related-products grid, and a reviews block with a rating
  summary panel beside the list.
- **What the design shows that the backend cannot honestly back was
  dropped, not faked** — the same line F12 and F13 held:
  - **No sold count.** Nothing in the catalog API exposes units sold,
    and "2.3k sold" invented on the client would be a sales claim about
    a real product that no data supports.
  - **No per-star histogram.** `GET /products/{slug}/reviews` returns an
    average, a count and the fit split — never a breakdown. Deriving
    bars from the handful of published reviews on the page would
    misreport the product's actual rating distribution, so the summary
    panel carries what is genuinely measured instead.
  - **No review filters, sorting or helpful-votes.** There is no vote
    table, no endpoint, and no sort parameter on that route; controls
    that silently did nothing would be worse than their absence.
  - **No "Checkout Now" second CTA** — it would have to mean either a
    real buy-now flow (the checkout is cart-based; there is no
    single-item express path) or a disguised add-to-cart.
- **Colour swatches are painted only when the name is actually known.**
  Variant colours are free text an admin typed, not hex
  (`product_variants.color`), so `lib/colors.ts` maps a conservative,
  apparel-oriented list of unambiguous names to real values and returns
  `null` for everything else — an unmatched name ("Royal Brown")
  renders as a labelled chip rather than a guessed dot. A shopper
  picking a saree by a swatch must not be picking a colour the garment
  isn't.
- **The size guide parses defensively or renders nothing.**
  `size_chart_cm_json` / `size_chart_in_json` are free-text columns with
  no server-side schema. `SizeChart` accepts the two shapes a sane
  payload would use (`{"S": {…}}` and `[{"size": "S", …}]`), bails out
  entirely on anything else, and only offers the cm/in toggle when both
  charts exist. A mangled measurements table is worse for a shopper than
  no table.
- **The description is passed into `PurchasePanel` as a slot.** The
  design places it between the price and the selectors, but the price is
  variant-derived client state that lives inside that component. Rather
  than have it re-fetch or re-derive the product, the page renders the
  description on the server and hands the node down as a `description`
  prop — a Server Component's output positioned inside a Client
  Component's tree.
- **The breadcrumb's category crumb is garnish that can fail.**
  `ProductDetailOut` carries only `category_id`, so the name comes from
  a `getCategoryTree()` lookup wrapped in try/catch: a tree-call failure
  or an id that isn't in the tree drops the crumb rather than failing
  the page or printing a raw UUID.
- **"Read more" only appears when there is more to read** — short
  descriptions, which most of this catalog has, get no toggle at all.
- **The rating summary panel is hidden when nothing has been measured.**
  Found while reviewing the live render: an unrated product showed an
  empty bordered "Not rated yet" box beside the "no reviews yet" copy —
  the same absence stated twice. The panel now renders only when there
  is a rating or fit data.
- **Kept `bg-accent` (terracotta) for the primary CTA** rather than the
  design's black, so the button matches every other primary action in
  the F13 design system. This is a deliberate divergence from the mock.
- **Verified against a live backend** with a product seeded to exercise
  every branch — four photos, three colours (two that resolve to
  swatches, one that deliberately does not), two sizes, a discounted
  variant, a low-stock variant, both size charts, fabric/care, and a
  related product. Confirmed the price tracked the selected variant
  (₹12,499 → ₹12,999), "Only 3 left" appeared on the low-stock variant,
  "Read more" un-clamped the description, the size guide toggled cm→in
  with the right numbers, the gallery arrow advanced the photo, and add
  to cart succeeded as a guest. Also checked a thin product (no photos,
  no chart, no related, no reviews) degrades to placeholders and hidden
  sections rather than empty shells, and a rated product rendered its
  real 4.0 average, real fit split and real review date. Desktop and
  phone widths, zero horizontal overflow, zero console errors.
  `tsc --noEmit`, `eslint`, and a clean production build all pass.

## Architecture notes (Phase F15 — PLP Design Implementation)

- **The approved E-Shop "Product Grid (Left Sidebar)" layout**, built
  onto the real filter/sort/pagination contract `GET /products` already
  had — a left sidebar (category tree, price range, size, fabric,
  colour, in-stock/on-discount) beside a "Products" header with a real
  result count, the existing sort control, a restyled grid, and real
  numbered pagination in place of the old Prev/Next.
- **The user asked to keep three things F12–F14's honesty line would
  otherwise have dropped, and they were built for real rather than
  fabricated:**
  - A **fabric/colour filter with real counts** — nothing exposed
    distinct values before, so this phase adds `GET /products/facets`
    (`products/service.py::get_product_facets`), computed the same way
    real faceted search works: each facet's own count reflects every
    *other* currently-applied filter (category, price, the other facet)
    but not a selection of itself, so switching fabric never hides the
    colours available in every fabric. Colour counts are counted by
    distinct *product*, not variant row.
  - A **size filter** — a fixed, real apparel-sizing vocabulary
    (`lib/shop/sizes.ts`: Free Size/S/M/L/XL/XXL), not a guess at this
    catalog's contents the way a fabric or colour list would have been;
    picking one with no matches behaves like any other filter with zero
    results, not an error.
  - **Wishlist and quick-view on every card.** Wishlist is keyed to a
    variant (module 1.8), which a listing card never had — so
    `ProductListItemOut` gained `default_variant_id`, the exact
    "first in-stock, else first" pick `PurchasePanel` already makes on
    the PDP, now computed server-side from `_visible_variants` so it
    never lands on a variant the PDP itself would hide. A dedicated
    `useWishlistGridStore` (zustand) loads the shopper's wishlist once
    for the whole grid rather than once per card. Quick view fetches the
    same `GET /products/{slug}` the PDP uses and renders that product's
    actual `Gallery` and `PurchasePanel` in a dialog — reused PDP
    machinery, not a preview stand-in.
  - **"Compare" was not built.** Unlike the other three, it isn't a
    missing field on an existing endpoint — it's a whole feature with no
    comparison state, table, or page anywhere in this codebase. Adding
    one is a real scope decision, not a PLP styling detail, so it's
    flagged here rather than built silently.
- **Two real bugs found and fixed during this phase, unrelated to the
  redesign itself:**
  - `SortSelect` pushed to `/?${params}` instead of `/products?${params}`
    — a leftover from before F12 split the marketing home page off `/`;
    sorting silently landed a shopper back on the home page. Live
    verification with a real sort click caught it.
  - The shared `buildHref` param helper unconditionally cleared `offset`
    on every call — correct for a filter link (changing what's filtered
    should restart pagination) but wrong for `Pagination` itself, which
    calls the same helper *to set* the offset: the blanket clear wiped
    out the offset it had just set two lines earlier, so every page-2+
    link silently pointed back at page 1. Fixed by moving the clear into
    each filter-changing caller (`buildToggleHref`, the two availability
    toggles) rather than into `buildHref` itself, and re-verified with a
    real click through to page 2.
- **Quick view's dialog is portaled to `document.body`.** Rendered in
  place, it sat inside `ProductCard`'s own outer `<Link>` (the whole
  card links to the PDP), and its "View full details" link became an
  `<a>` nested inside that `<a>` — invalid HTML, caught as a real
  hydration-error console message during live verification, not a
  hypothetical one.
- **Category switching, and every sidebar filter, composes with every
  other one.** All of it — category, price, size, fabric, colour,
  in-stock, on-discount, sort — is built through one shared
  `buildHref`/`buildToggleHref` pair against the page's own current
  `URLSearchParams`, so selecting a category keeps an active fabric
  filter, adding a fabric filter keeps the active category, and so on;
  verified live by combining them and reading back the resulting query
  string and result set.
- **Verified against a live backend** seeded with 30 extra products
  spread across categories/fabrics/colours/prices (removed after
  verification) to actually exercise pagination and the facet counts:
  confirmed the fabric facet's count matched the number of cards the
  filter produced exactly, combining category + fabric preserved both
  in the URL and the result set, price range filtering worked, numbered
  pagination reached and correctly labelled page 2, quick view opened
  real product data and closed cleanly, the wishlist heart redirected a
  guest to `/login` with the return path preserved, and an impossible
  filter combination showed the real "no products match" copy rather
  than an error. Desktop and phone widths, zero horizontal overflow,
  zero console errors. `tsc --noEmit`, `eslint`, a clean production
  build, and the full backend test suite (298 tests) all pass.

## Architecture notes (Phase F16 — Cart & Checkout Design Implementation)

- **The approved E-Shop cart/checkout pages** — same file as F15's PLP,
  so the same visual system — restyled onto the real cart and checkout
  contracts (`GET /cart`, `/cart/checkout/quote`, `POST /orders`)
  rather than the design's fields and flow being adopted wholesale.
- **Cart**: table layout, real per-line thumbnail, coupon box, subtotal,
  stock warnings. `CartItemOut` had no image field at all — this phase
  adds `image_url` (small, honest backend addition, same shape as F15's
  `default_variant_id`), computed the same way `products/service.py`
  already picks a primary image. Dropped: the design's "share" icon (no
  such feature exists), the "Update Cart" button (the quantity steppers
  already save on every click — a submit button beside always-live state
  is a dead affordance), and trust-badge copy that isn't a fact about
  this store.
- **Checkout: the design's 3-step wizard (Information → Shipping →
  Payment) does not exist here** — there is no backend concept of
  separate steps, no email collected at checkout, no country field
  (India-only), and no order-notes field anywhere in the schema.
  Collapsed to the real single flow instead: address → quote → payment
  method → place order, restyled into the design's card/sidebar
  language rather than its stepper.
- **A real functional gap, found while reading the code rather than
  from the design**: `/account/addresses` already has a full saved
  address book, and the checkout API already accepts `address_id` as an
  alternative to an inline address (`CheckoutQuoteIn`/`PlaceOrderIn`
  both had it) — the checkout page simply never surfaced either. Every
  checkout, even a returning logged-in customer's, made them retype
  their address from scratch. This phase adds the picker: saved
  addresses render as selectable cards (default pre-selected and
  auto-quoted), with "+ Use a new address" falling back to the inline
  form — zero new backend work, since the API already supported it.
- **A real, fixed Indian-states dropdown** (`lib/shop/indian-states.ts`)
  replaces the free-text state input — the same class of "real
  controlled vocabulary, not a guess at this catalog's data" as the
  PDP's size chart and the PLP's size filter.
- **Two real bugs found and fixed during live verification, inherited
  from the pre-existing checkout code rather than introduced by the
  redesign:**
  - The tax-breakdown display compared `quote.tax_type === "igst"`, but
    the backend's actual values (`settings/tax.py`) are `"intra_state"`
    and `"inter_state"` — that string never matched either, so every
    quote silently fell through to the CGST/SGST branch and mislabelled
    interstate orders' IGST as a ₹0 CGST + ₹0 SGST split. Caught by
    seeding a real non-Tamil-Nadu serviceable pincode and reading the
    actual quote response.
  - `handlePlaceOrder`'s address selection branched on `useInlineForm`,
    a flag only ever set inside the logged-in saved-address effect —
    which never runs for a guest. Every guest checkout sent neither an
    `address_id` nor an inline `address` and failed with "Provide
    either address_id or an inline address" on every attempt. Fixed
    with one derived `isUsingInlineAddress = !loggedIn || useInlineForm`
    used consistently everywhere the page previously read
    `useInlineForm` directly (two other spots had the same guest blind
    spot in their copy, not just the address payload).
- **Verified against a live backend**: seeded a real customer with two
  saved addresses (one default, in the serviceable Kovilpatti taluk;
  one genuinely outside it, in Tirunelveli) and a real coupon. Confirmed
  a guest could add to cart, apply the coupon, enter an interstate
  address, see the correct IGST line, and complete a real COD order; a
  logged-in customer saw the default address auto-quoted with correct
  CGST/SGST, got a real "we don't deliver here" error switching to the
  out-of-area address (not a crash), switched back, and completed a
  real order. Desktop and phone widths, zero horizontal overflow, zero
  unexpected console errors (the one 400 in the log is the genuine,
  intentional "not serviceable" rejection from the out-of-area address
  test, not a bug). `tsc --noEmit`, `eslint`, a clean production build,
  and the full backend test suite (298 tests) all pass.

## Architecture notes (Phase F17 — Account Pages Design Implementation)

- **The approved E-Shop "My Account" layout**, same source file as F15's
  PLP and F16's cart/checkout — a sidebar profile card (avatar, name,
  phone, nav) beside a content panel, mapped onto the account pages
  that already existed (Orders, Addresses, Wishlist, Wallet, Data &
  Privacy, Profile → "Account Details") rather than a new page tree.
- **A real avatar photo, not just an initial** — the user explicitly
  asked for this rather than the honest-fallback-only default. Nothing
  backed it (`Customer` had no photo column at all), so this phase adds
  the real thing: `Customer.avatar_url` (migration `f99ffb151bd1`),
  `POST/DELETE /customers/me/avatar` using the same Cloudinary wrapper
  and multipart pattern the product-image editor already uses, and
  `CustomerAvatar` — a real uploaded photo when set, the shopper's own
  initial on a colour circle when it isn't. Never a stock photo or a
  generated face standing in for a real person. Covered by 4 new
  backend tests (upload sets the URL, requires auth, remove clears it,
  a new customer has none by default) — 302 backend tests now pass.
- **The design's password field was dropped, not adapted.** Customer
  auth in this app is phone + OTP only (`app/modules/customers/service.py`)
  — there has never been a customer password anywhere to mask and
  toggle. Email and name stay editable; phone is shown but not, since
  it's the real login credential.
- **A real gap found and fixed during live verification**: a failed
  avatar save (this environment's Cloudinary has no real credentials,
  same situation F7's product-image testing already documented) reverted
  the upload button with zero feedback — the store's `error` state was
  already captured correctly, nothing in the layout ever rendered it.
  Fixed by surfacing it next to the avatar controls, confirmed by
  reading the real "Internal server error" response back from a live
  failed upload rather than assuming the fix worked.
- **Verified against a live backend**: a photo set via a direct
  Cloudinary-style URL rendered correctly with "Change photo"/"Remove"
  controls, removing it correctly fell back to the initial with "Add
  photo," a real profile edit (`PATCH /customers/me`) saved and updated
  the sidebar name immediately, every nav link (Orders, Wallet,
  Addresses, Wishlist, Account Details, Data & Privacy) routed
  correctly, Log Out cleared the session and the route guard redirected
  away, and the credential-less upload attempt failed with a real,
  now-visible error instead of a silent no-op. Desktop and phone
  widths, zero horizontal overflow. `tsc --noEmit`, `eslint`, a clean
  production build, and the full backend test suite (302 tests) all
  pass.

## Architecture notes (Phase F18 — Login Page Redesign + Google Sign-In)

- **Design source**: not a Figma file — the user pasted a screenshot of a
  two-panel "fash.co"-style login page (serif heading, bordered inputs,
  a full-bleed photography panel on the right with a headline) and asked
  for the same layout adapted to this app's real auth. The visual
  structure carried over; the form itself didn't — see below.
- **OTP-first, not email+password.** The user explicitly asked to trim
  this redesign to OTP only, dropping the existing email/password
  login/register UI from this page (the backend endpoints
  (`/customers/register`, `/customers/login`) and their
  `lib/auth/customer-auth.ts` wrappers are untouched and still real — just
  not surfaced here). `LoginForm.tsx` now has three modes:
  `otp-phone` → `otp-verify`, plus `google-phone` for finishing a new
  Google signup (below).
- **The right-hand photo panel is real store content, never a stock
  photo.** `login/page.tsx` is a Server Component that fetches the
  active promotional banner the home page hero itself uses
  (`listActiveBanners()`) for the image and headline; with no active
  banner it falls back to the newest product's own photo, and with
  neither, a plain colour panel — no fabricated "brand" photography.
  The panel is hidden below `lg` rather than squeezed onto phone widths.
- **Chrome-free, at the user's follow-up request.** The first pass kept
  the site header/nav/footer for consistency with every other
  redesigned page (cart, checkout, account) — asked about it, and
  decided a standalone auth page reads better fully edge-to-edge, matching
  the original screenshot. `login/` moved from `(shop)/login` to its own
  `(auth)/login` route group (same URL, `/login` — route groups are
  file-system-only) so it renders under the root layout directly instead
  of `(shop)/layout.tsx`'s header+`main`+footer chrome; `.full-bleed` is
  no longer needed since there's no longer a centered `main` to escape.
  A small "Kovilpatti Silks" wordmark linking to `/` sits top-left of the
  form panel — not in the original screenshot, but a plain "you're on
  our site, here's the way back" without reintroducing the nav. Verified
  live: header/footer count 0 on `/login` at desktop and phone widths,
  and still present (unchanged) on `/`, `/cart`, and the rest of the
  storefront.
- **Google Sign-In — added for real, not faked.** The user asked for
  this explicitly. `google-auth`'s `id_token.verify_oauth2_token`
  verifies the ID token's signature/audience/expiry against Google's own
  certs server-side (`customers/service.py::_verify_google_id_token`) —
  the same trust model as Razorpay's payment-signature verification, not
  a client-trusted claim. `GOOGLE_CLIENT_ID` (backend) /
  `NEXT_PUBLIC_GOOGLE_CLIENT_ID` (frontend) are new, blank-by-default env
  vars (see both `.env.example` files); with no real OAuth client
  configured, `GoogleSignInButton` renders nothing and the login page's
  "or" divider is hidden with it, rather than showing a button that can
  only fail.
- **Why Google login is two steps, not one.** `customers.phone` is a
  real `NOT NULL UNIQUE` column the rest of the app depends on (WhatsApp
  order/OTP notifications) and Google never hands back a phone number.
  `POST /customers/oauth/google` logs straight in when the verified
  email matches an existing customer; otherwise it returns a
  short-lived `signup_token` (stashed server-side in Redis, 10 min TTL,
  single-use) instead of trusting a client-resubmitted email, and
  `POST /customers/oauth/google/complete` takes that token plus a phone
  number to actually create the account — claiming an existing guest row
  for that phone (checkout, WhatsApp signup) the same way OTP
  verification already does, rather than forking a second identity for
  the same person. Both endpoints run the existing guest-cart-merge step
  on success, same as the OTP and email paths.
- **Honestly dropped, not faked**: the original screenshot's Apple
  Sign-In button and "Forgot Password?" link — no Apple OAuth and no
  password-reset flow exist anywhere in this backend, and neither was
  built this phase (out of scope of what was asked).
- **Verified against a live backend, not just typechecked**: real OTP
  login end-to-end (phone → WhatsApp-queued code, read back from the
  Celery broker in this credential-less environment, same technique
  prior phases used → verified → redirected to `/account` with a real
  token in `localStorage`); Google login for an existing account,
  intercepting only the unreachable-from-this-sandbox
  `accounts.google.com` script and the two oauth endpoints (the backend
  side of the exact same code path is covered for real by 10 new pytest
  tests that mock only Google's own verification call, same principle
  as the avatar tests mocking Cloudinary) — confirmed it logs straight
  in with no phone step; Google login for a brand-new email, confirmed
  the phone-completion screen appears with the verified email shown, and
  that submitting it calls `/oauth/google/complete` with the right
  `signup_token`/phone and lands on `/account`. `tsc --noEmit`,
  `eslint`, a clean production build (`/login` still correctly dynamic,
  not prerendered), and the full backend test suite (312 tests, 10 new)
  all pass.

## Architecture notes (Phase F19 — Contact Us Page)

- **Design source**: the E-Shop Figma file's own "Contact" page (same
  file reused since F15), the last of its "Preview" canvas pages this
  project hadn't touched — checked against real backend capability
  before building rather than copied wholesale.
- **What the design had that this backend has nothing behind, dropped
  rather than faked**: an embedded Google Map (no Maps API integration
  or geocoded store address exists anywhere in this app) and a generic
  marketing upsell banner (stock e-shop copy, nothing real behind it).
- **The message form is a real, working feature, not decoration.** The
  page always had a "Contact Us" CMS entry, but — like every other
  policy page — it was static text with no way to actually send
  anything. New this phase: `ContactMessage` (migration `bfa7d8ccceda`),
  `POST /contact` (public, rate-limited 5/email/hour via the same Redis
  primitive OTP's own rate limit uses — a public unauthenticated write
  needs *some* abuse guard), and a staff inbox
  (`GET/PATCH/DELETE /contact/admin`, `require_any_staff` — day-to-day
  content upkeep, same access level as banners and policy pages) at
  `/admin/content/messages`, cross-linked from the existing Banners/
  Policy pages admin screens. Mark-read is audit-logged like every other
  admin mutation in this module. Covered by 6 new backend tests (318
  total).
- **The sidebar's address/phone/hours are real admin-authored content,
  never invented.** `StoreSettings` has no structured public-contact
  fields (no `support_email`/`support_phone` columns), so rather than
  add several new settings just for this, the page renders whatever the
  store has actually published on the `contact-us` CMS page (exactly
  the free text `/pages/contact-us` has always shown) — when nothing's
  been published yet, the card shows only the generic invitation to
  reach out, not a placeholder address.
- **Dedicated route, not the generic policy-page viewer.** Moved from
  being reachable only via `/pages/contact-us` to a real `/contact`
  page (Server Component `getPublicPage("contact-us")` for the sidebar
  + client `ContactForm`); the footer's "Contact Us" link now points
  there. `/pages/contact-us` still resolves (nothing deleted, `CmsPage`
  itself is untouched), just no longer linked from anywhere.
- **Verified against a live backend**: the sidebar correctly shows
  nothing extra with no `contact-us` page seeded, then the real
  seeded address/phone/hours text once one exists; a real submission
  went through, got a real DB row, and appeared in the staff inbox
  with an unread badge and highlight; marking it read cleared both
  live; the 6th submission from the same email in an hour got a real
  429. Desktop and phone widths, zero horizontal overflow. `tsc
  --noEmit`, `eslint`, and a clean production build all pass.
- **Follow-up — the map and banner, added for real.** Asked where they
  went; the user chose to build both rather than leave them dropped.
  - **Map**: a genuine Google Maps Embed API iframe (`place` mode —
    Google geocodes the address live server-side on Google's end, no
    lat/lng to store or keep in sync). Needed a real address to point
    it at, which `StoreSettings` didn't have a structured field for
    (only free CMS text) — added `store_address` (migration
    `2fa5b236d5f9`), settable from the existing admin Store Settings
    screen. The full `/settings` row is Owner-only (it also carries GST
    and masked bank details), so the map/Contact page instead read a
    new narrow public endpoint, `GET /settings/public`
    (`StoreContactPublicOut`: just `business_name` + `store_address`) —
    same "public subset vs admin-only full row" split this app already
    uses for `CmsPagePublicOut`/`CmsPageAdminOut`. `StoreMapEmbed`
    renders nothing without both a real address on file and
    `NEXT_PUBLIC_GOOGLE_MAPS_EMBED_API_KEY` configured (Maps Embed keys
    are designed to be public, restricted by HTTP referrer in Google
    Cloud Console — same trust model as F18's OAuth client ID).
  - **Banner**: not the reference design's generic "gadget technology"
    upsell copy — that's still dropped, nothing real behind it. Instead
    the page's bottom strip reuses this store's own real active
    promotion (`listActiveBanners()`, the exact same data the home page
    hero and F18's login photo panel already show), linking to the
    banner's real `link_url`. No active banner means no strip, same
    honest-fallback pattern as everything else on this page.
  - 4 new backend tests (322 total): `store_address` defaults to
    `None`, round-trips through `update_settings`, and the public
    endpoint both omits every sensitive field and reflects a saved
    address.
  - Verified live: with a real key + a real saved address, the map
    iframe's `src` carries the correct key and correctly URL-encoded
    address; the promo strip shows the real seeded banner's title and
    links to its real `link_url`; the admin Settings page's new "Store
    address" field loads, saves, and round-trips through the public
    endpoint. Desktop and phone, zero horizontal overflow.

## Architecture notes (Phase F20 — Admin Customers Redesign + Real Analytics)

- **Design source**: not the E-Shop file — the admin side has never had
  a design pass. User asked me to find a Figma admin-dashboard template;
  Figma Community search results aren't directly API-readable (same
  Cloudflare-gated situation as every other Community file this
  session), and the first link they opened only duplicated its cover/
  marketing page, not the real screens — flagged rather than built from
  a compressed thumbnail. Also hit the Figma MCP integration's own call-
  rate ceiling mid-session. From there the user sent real screenshots of
  the kit's Customers screen directly, which this phase is built from.
- **Scope**: one admin screen (`/admin/customers`), same per-page phase
  rhythm as the storefront (F14–F19), not a full admin redesign in one
  pass. The reference kit's sidebar (Dashboard, Order Management,
  Customers, Coupon Code, Categories, Transaction, Brand, Admin role,
  Control Authority) mapped closely to this app's real admin nav except
  **Brand** — confirmed back in F15 that this catalog has no brand field
  or concept anywhere — which is why this phase doesn't touch nav
  structure at all, just the Customers page's own content.
- **The user explicitly asked for the two things I'd proposed dropping,
  built for real rather than left out**: real visitor tracking and a
  real weekly customer-activity chart. Neither existed in any form
  before this phase.
  - **New `analytics` module** (`app/modules/analytics/` — absent from
    the original architecture, same as CMS's banners/pages): a single
    append-only `AnalyticsEvent` table (migration `a019bd565ee3`),
    `visitor_id` + `event_type` (`visit` / `order_placed`) only — no
    page content, referrer, or IP ever stored. `visitor_id` is a random
    token the frontend generates once (`lib/analytics/visitor-id.ts`)
    and keeps in `localStorage`, never tied to a customer account,
    mirroring the guest-cart-token pattern's shape without reusing it
    (nothing to reconcile server-side). `POST /analytics/visit` fires at
    most once per browser session (`lib/analytics/track.ts`'s
    `sessionStorage` guard), mounted globally via a real client
    component (`VisitTracker`) in `(shop)/layout.tsx`. `POST
    /analytics/order-placed` fires at the real conversion moment —
    right after a COD order is placed (immediately CONFIRMED, no
    payment step) or right after a prepaid order's Razorpay payment
    actually succeeds (`checkout/page.tsx`'s `onSuccess`), not merely
    when an unpaid prepaid order is created. Both public endpoints are
    rate-limited per visitor (same Redis `incr`+`expire` primitive OTP's
    own rate limit uses) as an abuse guard on public writes.
  - **`GET /analytics/customer-overview`** (staff-only): a real 7-day
    (configurable) daily series — new signups (real accounts only, not
    unclaimed guest rows), active customers (distinct customers who
    ordered that day), repeat customers (active that day AND 2+ orders
    ever — computed once, not per day, then intersected), and unique
    visitors — plus period totals and a real conversion rate (order-
    placed visitors ÷ unique visitors). All read zero on a fresh
    install rather than a fabricated starting number. 10 new tests.
  - **`WeeklyLineChart`** (`components/admin/`): a small dependency-free
    inline-SVG line/area chart with a hover tooltip — this project has
    never pulled in a charting library, and one real weekly series
    didn't seem worth becoming the first.
- **What still doesn't map to anything real, adapted rather than
  copied**: the design's **"VIP" status tag** — no loyalty-tier concept
  exists anywhere in this backend, so `Status` instead derives honestly
  from real order activity (Guest / Inactive / Active). The design's
  **sequential `#CUST001` IDs** — this backend has never assigned
  customers a sequential number, so the table shows a real (shortened)
  customer UUID instead. The reference's per-row message/delete action
  icons aren't real actions this app has (no "delete a customer" or
  in-admin messaging exists) — replaced with a "View →" link to the
  real, already-existing customer detail page.
- **Real pagination, not new backend work.** `GET /customers/admin`
  already took `limit`/`offset`; the old page just never wired page
  controls to it (a flat 50-row fetch, no way to reach row 51). This
  phase adds real Previous/Next + numbered pages.
- **A pre-existing issue found, not introduced or fixed here**: the
  entire admin layout's top nav overflows horizontally below its
  intended (desktop) width — confirmed on `/admin/content` too, nothing
  to do with this phase's changes. Flagged rather than silently fixed
  (out of scope) or silently ignored.
- **Verified against a live backend, not just typechecked**: a real
  visit fires once per browser session and never again on a second page
  in the same session, with a real persisted `visitor_id`; a real guest
  COD checkout (product → cart → address → real delivery quote → COD
  order) fired a real `order-placed` event carrying that same
  `visitor_id`; the Customers page's stat cards, chart (with working
  tab-switching and hover tooltip), table, and real pagination all
  render real numbers from a live backend with zero console errors.
  10 new backend tests (332 total); `tsc --noEmit`, `eslint`, and a
  clean production build all pass.

## Architecture notes (Phase F20b — Admin Shell: Sidebar + Topbar)

- **Follow-up to F20**: asked to match the Figma reference more closely
  — a left sidebar + topbar instead of the single-row top nav every
  admin page shared. Since that nav lived in the shared
  `admin/(guarded)/layout.tsx`, converting it is a shell-wide change
  hitting all ~19 admin routes at once, not a Customers-page-only tweak
  — confirmed that scope with the user before starting (converting the
  whole shell now vs. restyling just the Customers page's content) since
  it's the kind of foundational decision better made once than retrofit
  later.
- **Real routes, real permissions, just regrouped.** `lib/admin/nav.ts`
  is the one place the nav list now lives (`AdminSidebar`'s icons and
  the topbar's page-title derivation both read it) — the exact same
  routes and the exact same `require_any_staff`/`require_owner` split
  `admin/(guarded)/layout.tsx` already enforced, just organized into
  three sections ("Main menu" / "Catalog" / "Admin") instead of one
  flat row. `Categories` (`/admin/catalog/categories`) gets its own
  sidebar entry now instead of being reachable only from inside the
  Catalog page.
- **Kept the site's own brand accent** (the warm rust `--color-accent`
  used everywhere since F1), not the reference kit's green — color
  identity has been a deliberate, consistent choice across every phase
  this session; forking it per-section for one reference image isn't a
  call to make unilaterally on a whim.
- **The design's topbar pieces, all wired to something real**:
  - **Search** ("Search data, users, or reports" in the reference) — no
    cross-entity search exists in this app, so it's relabeled "Search
    customers…" and genuinely navigates to `/admin/customers?search=…`,
    the one real, closely-related search that does exist.
  - **Notification bell** — a real unread count from F19's
    `ContactMessage.is_read`, not a decorative badge; links to the real
    `/admin/content/messages` inbox.
  - **Theme toggle** — a real manual light/dark override, not a static
    icon. This app already had `prefers-color-scheme` dark tokens
    (globals.css, since F1) but no manual switch; added
    `[data-theme="dark"]`/`:not([data-theme="light"])` override blocks
    plus a pre-hydration inline script in root `layout.tsx` (the usual
    no-flash-of-wrong-theme trick) so a stored choice applies before
    first paint and survives reloads. Global by construction (a root
    `<html>` attribute), not admin-only, even though the toggle button
    only lives in the admin topbar for now.
  - **Avatar** — a real initials-on-a-circle (`StaffAvatar`, same
    honest-fallback shape as `CustomerAvatar` from F17) since `Staff`
    has no photo field — never a stock/generated headshot.
- **A collapsible sidebar** (icon-only at `lg` widths) plus a **real
  mobile fix, not a known-issue carryover**: the fixed-width sidebar
  this phase introduced made phone-width overflow measurably worse than
  the F20 pre-existing issue it was standing in for, so — since this
  phase is the one that touched the shell directly — it became an
  off-canvas drawer below `lg` (backdrop, hamburger toggle in the
  topbar, closes on backdrop click or on navigating via a nav link)
  instead of a permanently-visible 240px column. Confirmed zero
  horizontal overflow on phone width with the drawer both closed and
  open.
- **Verified against a live backend**: all ~14 non-dashboard admin
  routes render under the new shell with the correct derived page title
  and zero console errors; sidebar collapse/expand, dark-mode toggle
  (with real persistence across a reload), the notification bell's real
  link, and the topbar search's real navigation to a filtered customers
  list all confirmed live. `tsc --noEmit`, `eslint`, and a clean
  production build all pass; the full backend suite (332 tests, no
  backend changes this phase) still passes.

## Architecture notes (Phase F20c — KPI Card Trend Indicators)

- **Follow-up to F20**: the reference design's stat cards each carry a
  real-looking "↑14.4% Last 7 days" — the redesigned cards had dropped
  it since there was nothing behind it yet. Asked to add it back for
  real, same call as F19b's map/banner follow-up: build it, don't fake
  a number.
- **A genuine period-over-period comparison, not a decoration.**
  `CustomerOverviewOut` gained three `*_change_percent` fields, each
  comparing the current window to the immediately-preceding window of
  the same length: `total_customers_change_percent` compares the
  running total to what it was *before* the period started (real
  growth, not two unrelated totals); `new_customers_change_percent` and
  `unique_visitors_change_percent` compare this period's real count to
  the previous period's. A shared `_percent_change(current, previous)`
  helper returns `None` — not a misleading 0% or 100% — when neither
  period has any real data to compare, so a fresh install's KPI cards
  show a plain number with no trend arrow rather than a fabricated one.
  6 new backend tests (338 total).
- **Frontend**: `StatCard` gained an optional `changePercent` prop and a
  small `TrendBadge` (an up/down chevron, green for growth and red for
  decline — real color, not always-green) that renders nothing when the
  backend sends `null`. Reuses the same inline-SVG-icon approach as
  every other small UI piece this phase (`WeeklyLineChart`,
  `AdminSidebar`'s icons) rather than pulling in an icon library for
  one chevron.
- **Verified against a live backend**: seeded real customers/visit
  events into the previous 7-day window, confirmed the Total Customers,
  New Customers, and Shop Visitors cards each showed the correct real
  percentage and direction — including a genuine red ↓100% on Shop
  Visitors when this period had fewer visits than the seeded baseline,
  not a hard-coded-green look. `tsc --noEmit`, `eslint`, a clean
  production build, and the full 338-test backend suite all pass.

## Architecture notes (Phase F21 — Admin Dashboard Redesign)

- **Source**: a Figma Community "E-commerce Dashboard (Admin) UI Kits"
  file — same limitation as F20's Customers redesign: the real screens
  are paywalled behind the Community duplicate flow, so only the file's
  Cover thumbnail was ever legitimately accessible (confirmed twice,
  including a fresh MCP rate-limit hit on a third attempt). Proceeded, at
  the user's explicit direction, from what that one thumbnail showed:
  Total Sales / Total Orders / Pending & Cancelled tiles, a "Report for
  this week" chart, "Users in last 30 minutes", "Sales by Country", a
  transactions table, and Top Products — the same real/adapt/drop
  discipline as every other design-sourced phase this project has done.
- **Real 7-day KPIs, not the day-only summary F1's dashboard shipped
  with.** `DashboardSummaryOut` gained `revenue_period`, `orders_period`,
  `cancelled_orders_period` (each with its own `*_change_percent` vs. the
  immediately-preceding 7-day window) and a `daily` series
  (`DailyDashboardStatsOut`: date/revenue/orders/new_customers) — the
  same period-over-period shape F20c already built for the Customers
  page, so the two "↑14.4%"-style KPI rows on this dashboard and that one
  are backed by identical logic. That logic (`percent_change`) moved out
  of analytics/service.py's own private copy into a shared
  `app/core/stats.py`, since this was the second module that needed the
  exact same real comparison rather than a fabricated one.
- **"Sales by Country" → "Sales by State", honestly.** This store ships
  only within India — there has never been a second country anywhere in
  this backend's data model — so a literal "Sales by Country" tile would
  either be fake or a single always-100%-India row. The delivery-state
  breakdown (`StateSalesOut`, grouped from each order's real shipping
  `Address.state`) is the equivalent metric that's actually true of this
  business, same reasoning as F19b's real store-address setting.
- **"Users in last 30 minutes" → a genuinely live count.** Most dashboard
  templates ship this widget with no real session tracking behind it at
  all. This one is real: `active_visitors_last_30_min` counts distinct
  `AnalyticsEvent` visitor IDs (F20's storefront visit-tracking) with a
  visit timestamped in the last 30 minutes — a small green pulse dot next
  to the number, no trend badge (there's no meaningful "previous period"
  for an instantaneous count).
- **Recent transactions.** `RecentOrderOut` (id/customer_name/created_at/
  status/total) backs a real last-5-orders table, reusing
  `orders/service.py::get_customer_display_name` (customer name, else
  guest phone) — no fabricated order numbers or customer names.
- **Frontend**: `StatCard`/`TrendBadge` — first built inline on the
  Customers page for F20c — moved to a shared
  `components/admin/StatCard.tsx` now that the Dashboard page needed the
  exact same KPI-tile shape, mirroring the backend's own
  `percent_change` extraction. The existing `WeeklyLineChart` gained a
  second consumer via a 3-way tab (Revenue / Orders / New customers)
  switching which `daily` field it plots — no new charting code needed.
  Today's-figures (`today_orders_count`/`today_revenue`/
  `pending_to_pack_count`) and the existing Low Stock / Top Selling
  panels carry over unchanged from F1/F9's original dashboard.
- **Verified against a live backend**: seeded real orders spanning both
  the current and previous 7-day windows (including a cancelled one and
  a second delivery state), real visit events inside and outside the
  30-minute window, confirmed every KPI, the chart's three tabs, the
  Sales-by-State bars, Top Selling, Low Stock, and the Recent
  Transactions table all render real seeded values with zero console
  errors — in both light and dark theme, and at mobile width with no
  horizontal overflow. 8 new backend tests (346 total), `tsc --noEmit`,
  `eslint`, and the full backend suite all pass.

### F21 follow-up — mobile card view for admin tables

Asked to replace the sideways-scrolling `<table>` with a card layout
below phone width. Scoped to the two real data tables this redesign
introduced/touched — Dashboard's Recent Transactions and the Customers
list — rather than the older Reporting export page's dense multi-column
report tables, which are a different, desktop-oriented tool. Chose an
automatic responsive switch (Tailwind `sm:hidden` / `hidden sm:block`)
over a manual toggle: a phone screen doesn't have room for a control
whose only job is picking the layout that already fits, and the table
markup, real data, and links are identical either way — only the
presentation changes at the breakpoint. Verified live at both 390px and
1400px widths: zero horizontal overflow, zero console errors, and the
desktop table pixel-unchanged from before.

### F21 follow-up 2 — duplicate page title, "why is there 2 Dashboards"

Real bug, not a design choice: F20b's AdminTopBar already renders the
current route's title (`lib/admin/nav.ts`'s `getPageTitle`), but every
page kept the `<h1>` it had before that topbar existed — so 8 routes
(Dashboard, Orders, Customers, Catalog, Coupons, Reports, Audit log,
Team) showed the exact same word twice, stacked directly on top of each
other with identical styling. Removed the redundant per-page `<h1>` on
all 8; Catalog's title had shared a flex row with its action buttons
(Categories / Export / Import / + New product), so that row now just
right-aligns the buttons instead of splitting space with a title that's
no longer there. Left the handful of pages whose old `<h1>` said
something more specific than the topbar's short nav label alone (e.g.
"COD Reconciliation" vs. "COD", "Review Moderation" vs. "Reviews",
"Store settings" vs. "Settings") — those aren't literal duplicates and
reworking them to surface the fuller wording in the topbar is a
separate, small follow-up if wanted, not bundled into fixing the actual
reported bug. Verified live across all 8 fixed routes: exactly one
`<h1>` per page, zero console errors. `tsc --noEmit`, `eslint`, and a
clean production build all pass.

## Architecture notes (Phase F22 — Admin Orders Redesign)

- **Source**: same Figma dashboard-kit file as F20/F21 — its real
  screens stay paywalled behind the Community duplicate flow (confirmed
  again this phase: a `get_metadata` call hit the same MCP rate limit
  immediately). Continued in the same visual language already
  established for this admin shell (KPI stat row, colored status pills,
  responsive card/table) rather than guessing at a specific Orders/
  Transactions mockup this session has never actually seen.
- **Real KPI row, no fabricated trend.** `GET /orders/admin` is the only
  admin read endpoint — no dedicated stats route — so "Total orders",
  "Awaiting fulfillment" (placed+confirmed+packed), "In transit"
  (shipped+out_for_delivery), and "Delivered" are real counts derived
  client-side from one always-unfiltered fetch, independent of whatever
  status/date/pincode filter is narrowing the table below (same "the
  overview stays independent of the filter" idea as the Customers page).
  No `TrendBadge`/`changePercent` on these tiles: there's no real
  period-over-period baseline for a point-in-time status count the way
  there is for the Dashboard's real 7-day revenue/orders figures.
- **`components/admin/OrderStatusPill.tsx` (new)**: a real semantic-color
  status pill (neutral until confirmed, accent while actionable, warn in
  transit, good once delivered, danger for the two negative outcomes) —
  the same `bg-x-soft text-x` / `bg-x/10 text-x` convention every other
  admin status pill in this app already uses (Broadcasts, active/inactive
  toggles). Replaces the Orders page's old plain-text status and the
  Dashboard's Recent Transactions status cell, so the same order status
  reads identically wherever it shows up in the admin shell.
- **Responsive card/table**, same pattern as F21's follow-up: a card per
  order below `sm`, the full table (Order ID/Customer/Date/Payment/
  Status/Total) at `sm` and up. The existing filter bar (status, payment
  type, date range, pincode) carries over unchanged.
- **Verified live**: real seeded orders spanning every status (placed
  through cancelled/returned) confirmed correct KPI counts and pill
  colors, at both 1400px (table) and 390px (cards) with zero horizontal
  overflow and zero console errors; the Dashboard's Recent Transactions
  table now shows the identical pill styling. `tsc --noEmit`, `eslint`,
  the full 346-test backend suite (unchanged this phase — no backend
  work needed), and a clean production build all pass.

## Architecture notes (Phase F23 — Orders Redesign from a Real Screenshot)

- **Source**: the user pasted a real screenshot of an e-commerce admin
  orders screen ("DeliCom" template) after Figma access stayed
  unavailable (the Starter-plan MCP limit is 20 calls/month, already
  exhausted — confirmed by reading the server's own rate-limit doc, not
  just another failed call). Real/adapt/drop plan agreed with the user
  before building, including one explicit decision point (see below).
- **Row-per-product-line, not row-per-order.** The screenshot's table
  shows one product per row; this store's real orders can hold several
  items, so each order's real `items` are flattened into rows (the same
  order id repeats when an order has 2+ products) — a real, honest
  transformation of already-fetched data, not a new information
  architecture invented for the mockup.
- **Two small, genuinely additive backend fields** (`OrderOut`/
  `OrderItemOut` already carried everything else needed):
  - `product_image_url` per line item — the exact same "primary image,
    else first, else none" pick already used by products/service.py and
    cart/service.py, now a third small per-module copy (`orders/
    service.py::_primary_image_url`) rather than a new shared utility —
    matching this codebase's own established convention for a helper
    this trivial.
  - `payment_status` on the order — the real `Payment.status` enum
    (pending/authorized/paid/failed/refunded/partially_refunded) was
    already computed and sitting in `_to_out`'s local `payment` variable,
    just never returned. Deliberately **not** the screenshot's "Complete
    vs. Cash On Delivery" wording: a COD order is genuinely unpaid until
    reconciled, which that binary framing erases.
  - 4 new backend tests (349 total): payment status reflects a real
    status transition, product image is the real seeded URL, and is
    `None` when the product truly has none.
- **5 status tabs, not 4 — the one explicit call the user made.** The
  screenshot's All/Shipping/Completed/Cancelled has no home for
  placed/confirmed/packed orders (they haven't shipped yet); asked the
  user, who chose adding a "Processing" tab so every real `OrderStatus`
  has a truthful bucket rather than folding pre-shipping orders into
  "Shipping".
- **Real search, sort, month filter, pagination, and export — all
  client-side**, since `GET /orders/admin` (the only admin order read
  route) has none of these server-side. Search matches order id,
  customer name, or product name against the same already-filtered,
  already-fetched rows; sort (newest/oldest/price) and the "Showing X–Y
  of Z" pagination (`components/admin/Pagination.tsx`, extracted from
  the Customers page's own paginator once a second page needed the
  identical control plus a real count label) operate over that same real
  set; Export builds a real CSV client-side from whatever's currently
  filtered/searched/sorted — not a dead button, and not a backend round
  trip that doesn't exist.
- **`OrderStatusPill` gained a sibling `PaymentStatusPill`** (same file,
  same semantic-color convention) for the new Payment column, reused
  identically in both the mobile card view and the desktop table.
- **Kept simpler than the screenshot in two places, on purpose**: no
  row-select checkboxes (there's no bulk action behind them — a
  non-functional checkbox is worse than no checkbox), and filters stay
  in an always-visible bar rather than behind a "Filter" icon popover,
  matching how every other admin list page in this app already exposes
  its filters.
- **Verified live**: real seeded product images and varied payment
  statuses; confirmed status-tab filtering, search, sort, pagination
  (including a real "Showing 10–14 of 14" second page), and CSV export
  (downloaded and read back — 14 real rows, correct real values) all
  work; the order-detail page still renders correctly with the two new
  schema fields present. Zero console errors and zero horizontal
  overflow at both 1400px and 390px (external image hosts blocked by
  this sandbox are the only network errors, same pre-existing quirk
  noted in earlier phases). `tsc --noEmit`, `eslint`, the full 349-test
  backend suite, and a clean production build all pass.

### F23 follow-up — matching the screenshot exactly

Asked for an exact match rather than an adaptation. Went back through
every element and either matched it pixel-for-pixel or made one
deliberate, disclosed exception:

- Dropped the KPI stat row entirely (not present in the screenshot).
- Moved the month picker + Export into their own header row (screenshot:
  title + date + export together) — the "title" half of that row is
  already the admin topbar's own "Orders" heading (see the earlier
  duplicate-title fix), so only date+export sit in this row rather than
  re-adding a second "Orders" text next to it.
- Tabs + Search + Sort + Filter now share one row (screenshot layout),
  not two stacked rows. "Sort by" and "Filter" match the screenshot's
  compact dropdown/icon-button look; Filter is a real `<details>`
  popover (Payment type + Pincode) rather than an always-visible bar —
  reversing the earlier "keep filters visible" call now that an exact
  match was the explicit ask.
- Table: added the real row-select checkboxes (a header "select all" on
  the current page, plus per-row) — wired to something real: Export
  switches to "Export (N)" and exports just the checked rows when any
  are checked. Dropped the separate Order Status column and the "View →"
  link column to match the screenshot; the whole row is now a real click
  target that navigates to the order (checkbox clicks don't).
  `PaymentStatusPill` restyled to the screenshot's outlined-pill look
  (border + color, no fill) — a one-off exception to this app's usual
  filled-pill style, kept only for this one pill since it's a direct
  screenshot match.
- Order ID now shown as `#XXXXXXXX` (real shortened id, `#`-prefixed to
  match the screenshot's `#OD0009` look) — still a real id, never a
  fabricated sequential number.
- **Kept two things the screenshot doesn't have**, disclosed rather than
  silently matched: real ₹ pricing (not the screenshot's $, since this
  is a real India-only store) and the 5th "Processing" status tab (the
  explicit, informed call made earlier in this same phase — reversing it
  under a general "match the screenshot" instruction would undo a
  decision already made with the trade-off spelled out).

Verified live: checkbox selection doesn't trigger row navigation, row
clicks do, "Export (N)" exports exactly the checked rows (confirmed by
reading the downloaded CSV back), the Filter popover opens/closes
correctly. Zero console errors, zero horizontal overflow at 1400px and
390px. `tsc --noEmit`, `eslint`, the full 349-test backend suite
(unchanged — no backend work needed), and a clean production build all
pass.

## Architecture notes (Phase F24 — Admin Catalog Redesign)

- **Source**: no new screenshot this phase — continued in the visual
  language already established across the admin shell (KPI row,
  responsive card/table, real pagination), consistent with how the
  Dashboard was built when no design reference was available.
- **Fixed a real, pre-existing bug while here**: `GET /products/admin`
  already accepted real `limit`/`offset` params, but returned a bare
  array with no total count — so the admin Catalog page was silently
  capped at the default 50 products with no pagination UI and no way to
  know more existed. `ProductAdminListOut` (items/total/limit/offset,
  same shape as `CustomerAdminListOut`) fixes this properly, mirroring
  customers/service.py's own subquery-count pattern. 2 new backend tests
  (350 total): total reflects the full count for a filtered category,
  and stays correct across pages.
  - `admin-catalog.ts`'s `listAdminProducts()` keeps its old flat-array
    signature (unwrapping `.items`) so the three other pages that just
    want "every product" for a dropdown (Reporting, Reviews, Coupons)
    needed zero changes; a new `listAdminProductsPage()` exposes the
    real pagination info for the one page that actually paginates.
- **Real KPI row** (Total products / Active / Disabled) from three
  lightweight `limit=1` calls to the same endpoint — the count itself is
  unaffected by `limit`, so this stays cheap and always reflects the
  whole catalog regardless of whatever category/status/search filter is
  narrowing the table below (same "overview stays independent of the
  filter" idea as the Orders and Customers pages).
- **`components/admin/Thumb.tsx`** (new): a small square image thumbnail
  with a plain fallback, extracted from the Orders page's own
  `ItemThumb` once Catalog needed the identical thing for its product
  list — both pages now share it.
- Responsive card/table, same pattern as Orders/Customers; real
  pagination footer using the now-real `total`. Existing category/
  active/search filters, Export/Import CSV, and low-stock inline warning
  all carried over unchanged.
- **Verified live**: seeded 30 real products (mixed active/disabled,
  some low-stock) — confirmed real KPI counts, category/status/search
  filtering, page-2 pagination ("Showing 21–30 of 30"), row-click
  navigation to the product detail page, and that the three other pages
  depending on the unchanged `listAdminProducts()` signature (Reporting,
  Reviews, Coupons) still work with zero console errors. Zero horizontal
  overflow at 1400px and 390px. `tsc --noEmit`, `eslint`, the full
  350-test backend suite, and a clean production build all pass.

## Architecture notes (Phase F25 — Admin Returns Redesign)

- **Source**: no new screenshot this phase — continued in the shell's
  established visual language.
- **No backend changes needed** — a first for this run of admin
  redesigns. Everything the KPI row and cards need was already real and
  available: F23 already added `product_image_url` to order line items,
  and a refund amount was never stored on the `Return` row itself (by
  design — see returns/models.py's own note), so it's the same
  `price_at_purchase * quantity` the reporting module recomputes,
  already sitting on the matched order line item this page already
  fetches via `listAdminOrders()`.
- **Real KPI row** (Total requests / Pending / Refunded / Total
  refunded) computed from the full, always-unfiltered return list —
  independent of whichever status tab is active, same pattern as Orders/
  Customers/Catalog. "Total refunded" is a real ₹ sum, not a count.
- **Status tabs** replace the old dropdown (All/Requested/Approved/
  Rejected/Refunded) — kept "Approved" for completeness even though the
  live resolve flow never actually reaches it (both refund paths
  complete synchronously straight to "Refunded"), rather than silently
  dropping a real, schema-valid status.
- **Found and fixed a real pre-existing bug while redesigning this exact
  card**: the refund-type `<select>`'s longest option text had no width
  constraint, so on a phone-width screen the unconstrained native select
  forced the whole page to scroll horizontally. `w-full sm:w-auto` fixes
  it — same "touched this code directly, so fixed it" reasoning as
  F20b's mobile-sidebar regression.
- Real client-side search (order id/customer/product) and pagination
  (`components/admin/Pagination`, `components/admin/Thumb` for the
  product image) — the approve/reject workflow inside each card is kept
  exactly as it was (already real and functional), not flattened into a
  read-only table the way Orders/Catalog were, since the inline
  resolution controls don't reasonably fit a compact table row.
- **Verified live**: seeded 3 real delivered orders → real return
  requests (one refunded via store credit, one rejected, one left
  pending) plus the one pre-existing return already in the database;
  confirmed real KPI counts, tab filtering, search, the "Approve &
  refund" action live-updating the KPIs end-to-end (Pending 1→0,
  Refunded 2→3, Total refunded ₹4,898→₹5,798), zero console errors, and
  zero horizontal overflow at both 1400px and 390px after the select-
  width fix. `tsc --noEmit`, `eslint` (zero warnings, no disables
  needed), the unchanged 350-test backend suite, and a clean production
  build all pass.

## Architecture notes (Phase F26 — Admin COD/Logistics Redesign)

- **Source**: web-searched Figma Community for an e-commerce admin
  dashboard reference first, per the user's own choice — found only
  generic finance/analytics kits with no COD/order-reconciliation
  screens, and every Figma Community page 403s to plain fetching
  regardless (Cloudflare-gated, same limitation noted since F20), so
  continued in the shell's own established visual language, matching
  Returns' and Catalog's precedent when no reference was viewable.
- **No backend changes needed** — same as Returns: `CODRemittanceOut`
  already carries everything the KPI row and cards need
  (expected/collected/remitted amounts, courier, status).
- **Real KPI row** (Total COD orders / Pending collection / Awaiting
  remittance / Total remitted ₹) from the full, always-unfiltered
  remittance list — independent of the active status tab, same pattern
  as every other redesigned admin list page this run.
- **Status tabs** replace the old dropdown (All/Pending/Collected/
  Discrepancy/Remitted). A real, verified-against-the-backend
  explanation now shows on a discrepancy row (`remitted_amount` !=
  `collected_amount`, confirmed by reading `logistics/service.py`
  itself rather than guessing at the wording).
- Real client-side search (order id/customer/courier) and pagination.
  The inline "Mark collected" / "Record remittance" workflow — already
  real and functional — is kept exactly as it was, same reasoning as
  Returns' inline approve/reject: these controls don't fit a compact
  table row.
- **Verified live**: exercised every real state transition through the
  actual backend service functions (mark_collected, then a mismatched
  record_remittance to produce a genuine discrepancy) rather than
  seeding fake status values directly; confirmed real KPI counts, tab
  filtering including a real discrepancy row with its correct
  expected/collected/remitted amounts, and the "Mark collected" button
  live-updating the KPIs end-to-end (Pending 12→11, Awaiting remittance
  1→2). Zero console errors, zero horizontal overflow at 1400px and
  390px. `tsc --noEmit`, `eslint` (zero warnings), the unchanged
  350-test backend suite, and a clean production build all pass.

## Architecture notes (Phase F27 — Admin Reviews Redesign)

- **Source**: two rounds of "search for figma design" both hit the same
  confirmed dead end already established since F20 — the Figma MCP
  Starter plan's 20 calls/month cap was already exhausted (verified by
  reading the server's own `rate-limits-access.md` resource, not just
  assumed) and every Figma Community page 403s to plain fetching
  regardless of which one (Cloudflare-gated), so a targeted web search
  for review-moderation-themed Community files could only surface names/
  links, never actual content. Proceeded in the shell's established
  visual language, matching Returns'/COD's precedent for when no
  reference is viewable, per the user's own selection of "Reviews
  (Recommended)".
- **No backend changes needed** — `ReviewOut` already carries everything
  the KPI row and cards need (`id, product_id, customer_id,
  customer_name, rating, review_text, photo_url, fit_feedback, status,
  created_at`).
- **Real KPI row** (Total reviews / Pending / Approved / Avg. rating
  (approved)) from the full, always-unfiltered review list — independent
  of the active status tab, same pattern as every other redesigned admin
  list page this run. The average rating is computed only over approved
  reviews and shown as a genuine "—" (not a fabricated 0) when there are
  none yet.
- **Status tabs** (All/Pending/Approved/Rejected) replace the previous
  layout. Product thumbnail/name reused from the admin catalog list (via
  the existing `Thumb` component), same "reuse an already-fetched list
  instead of adding a backend field" approach as Returns' and Logistics'
  order reuse.
- Real client-side search (product/customer/review text) and pagination.
  The inline Approve/Reject moderation workflow — already real and
  functional — is kept exactly as it was, same reasoning as Returns'/
  Logistics' inline actions not fitting a compact table row.
- **Verified live**: seeded 3 real reviews via the actual `submit_review`
  service call tied to real delivered order items, moderated via the
  actual `moderate_review` call (rated 5/2/4, approved/rejected/left
  pending), combined with a pre-existing approved review for a real
  starting state of 4 total/1 pending/2 approved/4.5★ avg. Confirmed the
  "Approve" action live-updates the KPIs end-to-end (Pending 1→0,
  Approved 2→3) — this also caught a Playwright test-script bug where
  `has-text('Approve')` substring-matched the "Approved" tab button
  instead of the intended row action, fixed with an exact-match role
  locator. Zero console errors, zero horizontal overflow at 1400px and
  390px. `tsc --noEmit`, `eslint` (zero warnings), the unchanged
  350-test backend suite, and a clean production build all pass.

### F27 follow-up — exact design match from a real screenshot

The user pasted a real screenshot (a "Front" admin template's "Manage
reviews" screen) and asked for an exact match. Rebuilt from scratch
around that reference rather than adapting the shell-style KPI-row
version above:

- **Summary/rating card** replaces the KPI row: a real average rating +
  "of N reviews" count + a real "+K this week" badge, plus a real 1–5
  star count breakdown as horizontal bars. All of it — average, count,
  per-star counts, and the weekly delta — is computed over **published
  (approved) reviews only**, matching the screenshot's own "public
  reputation" framing rather than the whole moderation queue. The "this
  week" cutoff is captured once as a `fetchedAt` timestamp alongside the
  real fetch, not called as `Date.now()` inside the summary's `useMemo`
  during render (React's `react-hooks/purity` rule rejects an impure
  call there).
- **3 tabs, not the screenshot's 2 — an explicit call, asked this time
  rather than carried over.** The screenshot only has Published/Pending;
  this backend has a real 3rd status (`rejected`) with no home in that
  shape. Asked the user, who chose adding a "Rejected" tab — the same
  kind of decision as Orders' F23 extra "Processing" tab, this time
  confirmed via `AskUserQuestion` up front instead of inherited from an
  earlier phase.
- **Reviewer avatar**: the screenshot's is a real photo; this backend
  never stored one for customers (no avatar upload path exists), so a
  deterministic colored-initial circle stands in — never a fabricated
  photo URL. The screenshot's blue checkmark next to the name is kept
  as a real "Verified purchase" badge on every row, since every review
  in this system genuinely is one (the `order_item_id` unique
  constraint plus the delivered-order gate in `reviews/service.py`
  guarantee it) — not a decorative copy of the screenshot, a true claim
  about all of this table's data.
- **Rating filter** ("All ratings"/5★.../1★) stands in for the
  screenshot's ambiguous "All" dropdown — a real, useful filter over
  already-fetched data, picked over guessing at unlabelled screenshot
  intent.
- **Checkbox selection + Export**, wired the same way as Orders' own
  screenshot-driven checkbox export (F23 follow-up): exports whatever's
  checked, or every row matching the current tab/filter/search when
  nothing is checked, as a real client-side CSV — no backend export
  endpoint exists for reviews, same as Orders before this.
- **Per-row kebab menu** (`<details>`/`<summary>`, same mechanism as
  Orders' Filter popover) replaces the inline Approve/Reject buttons:
  Pending rows get Approve/Reject, Published rows get a real Unpublish
  (reject), Rejected rows get a real Publish (approve) — `moderateReview`
  already supports moving a review to either status regardless of its
  current one, so this exposes real, already-existing backend capability
  rather than adding anything. A "View product" link rounds out the
  menu when the product is resolvable.
- No fabricated review "title" line: the screenshot shows a bold
  headline above the review body, but `ReviewOut` only has one text
  field (`review_text`) — shown as-is rather than inventing a second
  piece of copy.
- **No backend changes needed** — still just `ReviewOut`.
- **Verified live**: seeded a real 5th review (a fresh COD order driven
  through every real status transition to `delivered`, then a genuine
  `submit_review` call left unmoderated) to get real coverage of all 3
  tabs and a fuller star-breakdown chart at once (final state: 3
  published/1 pending/1 rejected, ratings 5/4/4/2/3). Confirmed the
  kebab's real Approve action end-to-end (avg 4.33→4.00, count 3→4,
  Pending badge 1→0, 3-star bar 0→1), the rating filter and search each
  narrowing to the correct real rows, and checkbox selection driving the
  Export label/behavior — including one fixed test-script bug of its
  own: both the mobile card list and the desktop table render every
  row's `<details>` menu at once (one hidden by `sm:` CSS depending on
  viewport), so a bare `page.locator("details").first` could resolve to
  the *hidden* mobile copy; scoped to `page.locator("table details")` to
  target the visible one. Zero console errors, zero horizontal overflow
  at 1400px and 390px. `tsc --noEmit`, `eslint` (zero warnings), the
  unchanged 350-test backend suite, and a clean production build all
  pass.

## Architecture notes (Phase F28 — Admin Coupons Redesign)

- **Source**: no Figma reference viewable this phase either (the same
  confirmed dead end since F20 — MCP cap exhausted, Community pages
  403), and no screenshot was pasted this time, so this one continued in
  the shell's established visual language per the user's own choice of
  "Coupons (Recommended)".
- **One small, genuinely additive backend field**: `CouponOut` gained
  `created_at` — the `Coupon` model already had it via `TimestampMixin`
  (and the admin list route already orders by it), it just was never
  returned. 2 new router-level tests (352 total) — the first router
  tests this module has (prior coverage was all service-level CPN-1..4
  discount-eligibility behavior): a created coupon's response includes
  `created_at`, and the list is real newest-first.
- **Derived status, not a stored one.** A coupon only ever carries
  `is_active`/`expires_at` — the same two fields the checkout-time
  validator itself checks — so Active/Expired/Disabled is computed from
  those, never a separate field. Disabled wins over Expired when both
  are true (an admin who explicitly disabled a coupon meant that,
  whether or not it also happens to be past its date). The "now" it's
  measured against is captured once as a `fetchedAt` timestamp alongside
  the real fetch, not called as `Date.now()` inside a render-time
  `useMemo` (`react-hooks/purity` rejects that).
- **Real KPI row** (Total coupons/Active/Expired/Total redemptions —
  the last one a real sum of `used_count` across every coupon) from the
  one, already-unfiltered `GET /coupons` response — there's only one
  list endpoint and it has no server-side filters, so the same fetch
  backs the KPIs, the status tabs, and the search below, all filtered
  client-side.
- **Status tabs** (All/Active/Expired/Disabled) replace nothing — the
  old page had no tabs at all, just a flat list. Real client-side search
  by code, plus the same `Pagination` component every other redesigned
  admin list page uses.
- **Toggling active updates the one changed row from `updateCoupon`'s
  own response, not a full refetch.** Tried a full `load()`
  re-fetch first (matching every other phase's "call `onSaved`/`load`
  after a row action" convention) and hit a real, reproducible
  `react-hooks/purity` violation: calling `load()` (which calls
  `Date.now()`) from a toggle handler invoked inside a table/card row
  built by `.map()` trips the compiler's purity check, even though that
  handler is only ever reached from a real click, never from render.
  Patching the one row from the server's authoritative updated record
  sidesteps the false positive and is cheaper besides — no reason to
  refetch every coupon to reflect one row's change.
- **Kept the existing create-panel form completely unchanged** (all the
  same fields, including the category/product scoping picker) — just
  restyled into the same collapsible-panel shell language, since it
  already covers every real field `CouponCreateIn` accepts. The known,
  pre-existing backend gap stays disclosed rather than worked around:
  `CouponOut` still has no `category_ids`/`product_ids`, so a coupon's
  scope is write-only from this UI's point of view — no "Restrictions"
  column was added to the table, since there is no real way to read
  scope back once a coupon exists.
- **Verified live**: seeded 2 more real coupons via the actual API
  (one with a real past `expires_at` to get real "Expired" coverage, one
  with real usage limits) on top of 2 pre-existing seeded coupons
  (1 active, 1 disabled), for real coverage of all 3 derived statuses at
  once. Confirmed status tabs, search, and the real toggle-active action
  live-updating the KPIs end-to-end (Active 2→3) without a page
  reload. Zero console errors, zero horizontal overflow at 1400px and
  390px. `tsc --noEmit`, `eslint` (zero warnings), the full 352-test
  backend suite, and a clean production build all pass.

## Architecture notes (Phase F29 — Coupons Redesign from a Real Screenshot)

- **Source**: the user pasted a real screenshot of a multi-platform
  loyalty/fintech admin's "Coupon" screen (platforms like "Al Rajhi",
  "BenefitPay", "Zain Points") and asked for an exact match. Before
  rebuilding, surfaced the three places that reference genuinely can't
  map onto a single-storefront store and asked the user how to handle
  each (`AskUserQuestion`), rather than silently fabricating or silently
  dropping them:
  1. **Every platform-specific element removed** — the Platform
     Distribution donut, the Platforms column/chips, the "All Platform"
     filter, and the "Top Platform" KPI. No platform concept exists
     anywhere in this codebase's domain.
  2. **"Revenue Impact" rebuilt as a real "Total Discount Given"** — the
     user chose to add the small backend work for it rather than skip
     it: summed from the real `Order.discount` on every order that
     actually redeemed a coupon (joined via `CouponRedemption.order_id`),
     not a guessed percentage of face value.
  3. **Kebab menu's Delete dropped, Edit built for real** — no delete
     endpoint exists, and a coupon is tied to real redemption/order
     history, so removing one outright wasn't added as a UI shortcut.
     Edit *is* real: `CouponUpdateIn` already accepted min order value/
     expiry/usage limit/per-customer limit updates, just never exposed
     from this UI before this phase.
- **New backend endpoint**: `GET /coupons/analytics?trend_days=7|30` →
  `CouponAnalyticsOut` (`total_discount_given`, `top_coupon`,
  `redemption_trend`, `discount_type_breakdown`) — all real aggregation
  queries over existing `Coupon`/`CouponRedemption`/`Order` rows, no new
  table. `redemption_trend` reuses the exact same IST-calendar-day
  bucketing (`ist_last_n_days_utc_bounds`) the F20 customer overview and
  F21 dashboard trends already use. "Top coupon"/`total_discount_given`
  are honestly empty/zero (not fabricated) when nothing has been
  redeemed yet. 5 new tests (355 total): a real redemption's discount
  sums correctly, `trend_days` is configurable, and the no-redemptions
  case has no invented top coupon.
- **Redemption Trends** reuses the existing dependency-free
  `WeeklyLineChart` (no new charting library, same convention as the
  Dashboard's own trend chart) with a real 7-day/30-day toggle. Beyond
  ~10 points the per-point x-axis labels would overlap, so they're
  thinned to roughly 8 evenly-spaced labels — every real data point
  still plots, just not every one gets its own label.
- **Redemptions by Discount Type** is a new `DonutChart` component (also
  dependency-free, matching `WeeklyLineChart`'s own precedent) replacing
  the platform donut — 2 real segments (flat/percent redemption counts)
  instead of a platform breakdown this store has no equivalent of.
- **Real client-side checkbox selection + CSV export**, same pattern as
  Orders'/Reviews' own screenshot-driven export: exports whatever's
  checked, or every row matching the current filter/search when nothing
  is checked. No backend export endpoint exists for coupons.
- **Real usage progress bar** when a coupon has a real `usage_limit` set
  (`used_count`/`usage_limit`, matching the screenshot's bar); a coupon
  with no limit shows "`N` · No limit" instead of a bar with a fabricated
  denominator.
- **Status filter** moved from a visible tab row into a `Filter`
  popover (`<details>`, same mechanism as Orders' own Filter popover),
  matching the screenshot's chrome — single-select (All/Active/Expired/
  Disabled) rather than the screenshot's checkbox multi-select, since
  our three derived statuses are mutually exclusive by construction; a
  multi-select would only ever produce nonsensical combinations.
- **Real Edit form + Active toggle switch inside the row kebab menu** —
  `CouponRowMenu`, a per-row child component (mirroring the Reviews page's
  `ReviewActionsMenu`), holds its own busy/error state and patches the
  one changed row from the server's own response via a `patchCoupon`
  callback, rather than re-fetching the whole list.
- **A genuine, reproducible `react-hooks/purity` false positive**,
  first hit in F28 and confirmed to generalize here too: calling a
  same-scope reload function that itself calls `Date.now()` from a
  handler invoked inside a `.map()`-built table/card row trips the
  compiler's purity check, even though that handler is only ever reached
  from a real click, never render. The fix carried over from F28 —
  patch the one changed row from the mutating call's own response
  instead of reloading — extends cleanly to coupon creation too (the
  create-panel's `handleCreate` now prepends the real created coupon to
  local state instead of calling a `load()` that no longer exists).
- **Kept the existing create-coupon form's fields and category/product
  scoping picker completely unchanged**, just restyled behind the
  screenshot's "+ Create New Coupon" button — it already covers every
  field `CouponCreateIn` accepts. The known, pre-existing backend gap
  stays disclosed rather than worked around: `CouponOut` still has no
  `category_ids`/`product_ids`, so a coupon's scope stays write-only
  from this UI's point of view.
- **Verified live**: seeded a real redemption (a fresh order driven
  through `apply_coupon` + `place_order`, actually redeeming `FESTIVE25`
  for a real ₹625 discount) to get real non-zero KPIs and chart data at
  once. Confirmed the Redemption Trends chart shows a real spike on the
  real redemption day, the Discount Type donut shows the real 1
  percent-type redemption, the Edit form saving a real usage-limit
  change end-to-end (50→75, patched live), and the Active toggle
  live-updating the "Active Coupons" KPI (3→2) — all without a full page
  reload. Zero console errors, zero horizontal overflow at 1400px and
  390px (confirmed via a direct `scrollWidth` check, not just visual
  inspection). `tsc --noEmit`, `eslint` (zero warnings), the full
  355-test backend suite, and a clean production build all pass.

## Architecture notes (Phase F30 — Reports Redesign from a Real Screenshot)

- **Source**: the user pasted a real screenshot of a "Black Circle"
  generic e-commerce admin dashboard and asked for an exact match.
  Adapted honestly rather than copied verbatim: the reference's
  "+Add Product" button was dropped (a catalog action, not a reporting
  one, and this page already has no page-level `<h1>` per the
  established topbar-title convention); the donut's category legend
  uses this store's own real category tree instead of the reference's
  generic apparel categories (Dress/Shoes/Bags/T-shirts) this store
  doesn't sell; the pre-existing Returns tab (which the reference has
  no equivalent of) was left completely unchanged, since nothing in the
  screenshot conflicts with or replaces it.
- **Three new, genuinely additive fields on `SalesReportOut`**, all real
  aggregation queries over existing rows — no new table:
  - `total_orders`/`average_order_value` — a real distinct-order count
    and its average, not the flat per-line-item row count the report
    already returned.
  - `revenue_change_percent`/`orders_change_percent`/
    `average_order_value_change_percent` — real period-over-period
    trends (`app.core.stats.percent_change`, the same helper the F20/F21
    KPI cards use) comparing the active filtered report against its own
    immediately preceding, equal-length period. Deliberately `None` —
    not a misleading 0%/100% — unless the caller picked a concrete
    `date_from`/`date_to` range; an unbounded "all time" report has no
    real baseline to compare against.
  - `monthly_revenue`/`revenue_by_category` — a real current-calendar-
    year overview (Jan–Dec revenue, and revenue/order-count grouped by
    this store's own real categories), independent of whichever
    date/category/product filter is narrowing the report table below —
    same "KPI row stays independent of the active filter" convention
    every other redesigned admin list page this run already follows.
  6 new backend tests (360 total).
- **Two new dependency-free chart components**, matching the "no
  charting library" convention `WeeklyLineChart` already established:
  `BarChart` (Revenue analytics — real monthly revenue bars, hover
  tooltip) and `DonutChart` (extended with an optional `legend` prop so
  the Sales-by-category donut can show a real 2-column Orders/Amount
  legend table, not just a single value per segment — `Coupons`' own
  simpler single-value legend keeps working unchanged since the prop is
  optional).
- **"Recently Orders"** is a new order-level view built by grouping the
  existing line-item sales report rows by `order_id` client-side (same
  real rows the CSV/XLSX export already uses) — multi-item orders show
  the first product name plus a real "+N more" count rather than a
  fabricated single product. Responsive card/mobile-list split, matching
  every other redesigned admin page this run — caught and fixed during
  my own review: the table initially had no mobile fallback and scrolled
  internally on a phone width instead of switching to cards, unlike
  every other admin list page in this app.
- **Verified live**: real seeded data across 16 orders and 5 categories
  from prior phases' seeding gave real non-zero figures immediately —
  Sales total ₹74,086, Average order value ₹4,630, Total orders 16, a
  real single-month revenue spike (all seed data lands in September), a
  real 5-category donut (Sarees/Seed Reviews Cat/F25 Returns/Seed Coupon
  Cat/F21Cat-dash-demo). Confirmed a real date-range filter producing
  real `↑100%` trend badges (a real number vs. a zero baseline in the
  preceding empty period), the Returns tab still works unchanged, and
  "Open Order"/card-tap navigation lands on the real order detail page.
  Zero console errors, zero horizontal overflow at 1400px and 390px
  (confirmed via a direct `scrollWidth` check). `tsc --noEmit`, `eslint`
  (zero warnings), the full 360-test backend suite, and a clean
  production build all pass.

## Architecture notes (Phase F31 — Content Redesign from a Real Screenshot)

- **Source**: the user pasted a screenshot of Shopify's own visual
  theme editor — a drag-and-drop section/block builder with a live
  storefront canvas, undo/redo, and an "Add block" section tree. This
  store's real Content module (`app/modules/cms`) is flat CRUD with
  none of that behind it: Banners (image/link/date range), Policy Pages
  (title + plain-text body in EN/TA, no sections), and Contact Messages
  — no sections, no blocks, no theme history, no drag-and-drop. Flagged
  this explicitly to the user before building rather than either
  faking a page-builder UI with nothing real behind it, or quietly
  building an entirely new theme/section system far outside a page
  redesign's scope. The user chose to borrow the reference's real,
  buildable spirit — a two-pane "pick an item, see it live" layout —
  while keeping every control a real, working field.
- **No backend changes needed** — `admin-cms.ts` already covered every
  field `BannerCreateIn`/`BannerUpdateIn`/`CmsPageCreateIn`/
  `CmsPageUpdateIn` accept; this phase is presentation-only.
- **Two new shared components**: `SplitEditorLayout` (list sidebar +
  editor pane, the shell both two-pane screens below use) and
  `ContentSubNav` (a tab row for the 3 real sibling pages, replacing
  each page's own ad hoc "← Banners"/"Contact messages →" text links —
  same tab convention as Reports' Sales/Returns).
- **Banners** (`/admin/content`): a real live preview — the exact real
  image + title overlay a shopper would see (same gradient/white-text
  treatment the home page's own `HeroPanelCard` uses), updating on every
  keystroke because it's built straight from the same form state the
  Title/Image URL fields hold, not a separate rendering path that could
  drift out of sync. No image yet renders an honest "No image yet"
  placeholder rather than a broken image or a stock photo.
- **Policy Pages** (`/admin/content/pages`): the preview renders
  **exactly** what the storefront's own `(shop)/pages/[slug]` view
  renders — the identical `font-serif` `h1` + `whitespace-pre-line` body
  — so editing here shows the real page, not an approximation. Added a
  real EN/Tamil preview toggle (the backend already resolves either via
  `?lang=`) with an honest "No Tamil content yet" state rather than
  silently falling back to English without saying so.
- **Contact Messages**: no preview concept applies (incoming messages
  aren't authored content) — kept its real mark-read/delete workflow
  completely unchanged, just added the shared sub-nav and swapped its
  own `<h1>` for a small unread-count badge.
- **Fixed the same duplicate-title bug found in F21's own follow-up**,
  this time on all 3 Content sub-pages: each still carried its own
  redundant `<h1>` even though the admin topbar already renders
  "Content" for every route under it (`getPageTitle`'s longest-prefix
  match) — never caught before because this run's earlier duplicate-
  title sweep only covered the pages it touched directly, not every
  admin route.
- **Verified live**: real existing seed data (1 banner, 2 policy pages)
  plus a real contact message submitted through the actual public
  `POST /contact` endpoint. Confirmed the banner preview's title updates
  live while typing (screenshotted mid-edit) and the real save actually
  persists (`GET /banners/admin` re-checked after save); the real
  Active/Disabled toggle round-tripped correctly; the Policy Pages
  preview matches the real storefront rendering pixel-for-pixel in
  structure; the create-banner flow renders a correct empty state with
  a disabled Create button until required fields are filled. Zero
  console errors, zero horizontal overflow at 1400px and 390px.
  `tsc --noEmit`, `eslint` (zero warnings), the unchanged 360-test
  backend suite, and a clean production build all pass.

## Architecture notes (Phase F32 — Marketing Redesign from a Real Screenshot)

- **Source**: the user pasted a screenshot of "Murpati," a WhatsApp
  campaign-blasting admin tool — a genuinely close domain match this
  time, since this store's real Marketing module (WP20) *is* real
  WhatsApp broadcast messaging. One real, disclosed gap: the
  reference's Delivered/Delivery Rate/Open Rate depend on real WhatsApp
  delivery + read-receipt tracking this backend has never had
  (`WhatsAppLog` only ever records queued/sent/failed at send-attempt
  time — there's no webhook handling for Meta's delivered/read status
  callbacks). Flagged this to the user before building; they chose a
  real replacement metric over dropping the row or faking the numbers.
- **One small, genuinely additive backend field**: `Broadcast.
  target_count` — the real recipient count a send actually targeted,
  captured the moment `execute_broadcast_send` really begins sending
  (not the earlier draft→scheduled dispatch step, since a future
  eta-scheduled send's real target list can only be known once sending
  actually starts). `None` for a never-sent broadcast — a real "not yet
  known," never a fabricated 0. Against this, `sent_count` gives a
  genuine completion rate — real data, just measuring something
  different from (and honestly labeled differently than) the
  reference's delivery/open metrics. 4 new/extended backend tests
  covering the new field (360 total, unchanged count since these
  extended existing tests rather than adding new ones).
- **KPI row 1 mirrors the reference directly** (Total Campaigns/
  Completed/In Progress/Scheduled — real `BroadcastStatus` counts).
  **KPI row 2 replaces Delivered/Delivery Rate/Open Rate** with Total
  Sent/Total Targeted/Send Completion/Failed — all real, all computed
  from `sent_count`/`target_count`/`status` across every real broadcast.
- **Table's "Performance"/Open % column becomes a real completion bar**
  (`sent_count`/`target_count`) via the same `CompletionCell` pattern
  the Coupons/Reports pages already established for a usage-limit
  progress bar — an honest "—" for anything not yet dispatched rather
  than a fabricated percentage.
- **Kept the real two-step send safety property** (`marketing/
  service.py`'s own documented rule: creating a broadcast never sends
  anything — dispatching is a deliberate, separate action, since a
  broadcast reaches every opted-in customer at once and can't be
  recalled) even though the reference's "Start Campaign" button implies
  one immediate action. The button opens a real create-draft panel;
  sending stays a separate, explicit "Send now".
- **No Edit/Delete row actions** — no such endpoints exist (`/marketing/
  broadcasts` only supports create/list/get/send) — only a real "Send
  now" on drafts.
- **Real client-side search/status-filter/time-filter/CSV export**, same
  patterns established across every other redesigned admin list page
  this run; no backend list-filtering endpoint exists for broadcasts.
- **Verified live**: seeded 3 real broadcasts spanning all the
  interesting states — one driven through the actual `execute_
  broadcast_send` code path (with a fake `WhatsAppSender`, the same
  "real service function, fake external boundary" pattern already
  established for Razorpay in F4, since no real Meta credentials exist
  in this environment) against 3 real opted-in customers for a genuine
  3/3 100% completion row, one left as a real in-flight `scheduled`
  broadcast, one left as a real untouched draft. Confirmed the real
  "Send now" action live-transitioning a draft to `scheduled` with the
  Scheduled KPI updating end-to-end (1→2), with no page reload. Zero
  console errors, zero horizontal overflow at 1400px and 390px.
  `tsc --noEmit`, `eslint` (zero warnings), the full 360-test backend
  suite, and a clean production build all pass.

## Architecture notes (Phase F33 — Compliance Redesign)

- **No reference screenshot was provided this time.** Built in the
  shell's own established visual language rather than waiting: KPI row,
  status tabs, search + type filter, `<ul>` of cards (no `<table>` at
  any width) — matching the Returns/Logistics/Reviews convention, since
  Compliance's inline "Export & complete" / "Anonymize & complete" /
  reject-with-reason actions don't compress into table cells any more
  than theirs do.
- **No backend changes needed.** `DataRequestOut` already carried
  everything the redesign needed — `is_overdue` and `due_at` (both
  computed server-side, fresh on every response, from the module's own
  `SLA_DAYS = 30` rule) plus `resolution_note` for closed requests — so
  this phase is frontend-only.
- **Real KPI row** (Total requests / Pending / Overdue / Completed),
  always computed from the full unfiltered list so the counts don't
  drift when a tab or search narrows the visible rows.
- **New batched customer-lookup pattern.** The original page fetched
  each row's customer lazily, one `getCustomer()` call per rendered
  row. That doesn't support real client-side search by customer
  name/phone, since the data isn't available synchronously when the
  filtering `useMemo` runs. Replaced it with a single deduplicated
  batch: collect the unique `customer_id`s across all requests once
  per fetch, `Promise.all` the individual lookups into one
  `Record<string, CustomerDetail>` map, and filter/search against that
  map — no change to the separately-paginated customer-list endpoint,
  and no per-row fetch waterfall.
- Kept the existing inline **Export & complete** / **Anonymize &
  complete** / **Reject** workflow in `RequestRow` completely
  unchanged — same real endpoints, same behavior, only the surrounding
  page shell was redesigned.
- **Verified live**: seeded two real data requests via the real
  `create_data_request` service call — a genuine pending export (not
  yet due) and a pending deletion backdated 35 days past the 30-day SLA
  via direct `requested_at` mutation (no API sets that field directly,
  same direct-DB-manipulation-for-realistic-test-states pattern used
  elsewhere this run) to get a truly overdue row rather than a
  fabricated one. Confirmed the Pending tab correctly separates the
  non-overdue export from the overdue deletion (red due-date text,
  "Pending · overdue" pill); confirmed search-by-name narrows to
  exactly one row; drove the real "Anonymize & complete" action
  end-to-end and confirmed the KPI row live-updated (Pending 2→1,
  Overdue 1→0, Completed 2→3) with the row's pill flipping to
  "Completed" — no page reload. Zero console errors, zero horizontal
  overflow at 1400px and 390px. `tsc --noEmit`, `eslint` (zero
  warnings), the full 360-test backend suite (unchanged, no backend
  edits this phase), and a clean production build all pass.

## Architecture notes (Phase F34 — Audit Log Redesign)

- **The reference screenshot (a generic AI-agent admin panel's Audit
  Logs page) needed three honest adaptations before it could map onto
  this store's real audit trail** — flagged to the user via
  `AskUserQuestion` before building, each with a recommended
  honest-adaptation option, all three accepted:
  - **No "Failed Operations" concept exists.** `record_audit()`
    (`audit/service.py`) only ever stages its row after the mutation it
    documents has already succeeded — the row and the mutation commit
    or roll back together (RBAC-3) — so a failed write is never logged
    and that KPI would be a permanent, uninformative 0. Replaced with
    **Delete operations**, a real count of destructive actions (any
    `action` ending in `.delete`), keeping the same "risk to watch"
    signal with real data behind it.
  - **No Success/Failed axis exists**, for the same reason — dropped
    the design's Status column and "Filter by Status" control entirely
    rather than render an always-identical pill.
  - **No IP address is captured per action, and `AuditLog` has no
    generic display-name field** — only `entity_type` + a raw
    `entity_id`. The search box searches real fields instead (staff
    name, action, entity type, entity ID) plus a derived resource
    label (see below).
- **Backend additions**: `GET /audit-log/stats`
  (`AuditLogStatsOut`: `total_logs`, `today_logs`, `delete_operations`,
  `active_users_7d`) and `GET /audit-log/facets`
  (`AuditLogFacetsOut`: real distinct `entity_type`/`action` values
  seen so far, powering the two filter dropdowns without a hardcoded
  list that would drift as new modules start calling `record_audit()`)
  — both owner-only, both computed with real aggregate queries in
  `audit/service.py` (`get_stats`/`get_facets`), reusing
  `ist_today_utc_bounds()` for "today" and a real 7-day window for
  active users, the same IST-calendar convention every other
  "today"/"this week" figure in this app already uses. The existing
  `GET /audit-log` list endpoint gained an `action` query filter
  alongside its existing `entity_type`/`entity_id`. 5 new router tests
  in `tests/test_audit_log.py` (365 total suite).
- **Resource Name is derived from the row's own real data, not a new
  lookup service.** Building id→name resolvers for the dozen-plus
  entity types this trail spans (coupon, order, product, banner,
  cms_page, staff, review, return, broadcast, store_settings,
  pincode, ...) would be a large, brittle undertaking for one view.
  Instead, `resourceLabel()` reads the row's own `after_value_json`
  (falling back to `before_value_json`) — the real snapshot the write
  itself already recorded — for a `name`/`title`/`code`/`slug` field,
  falling back to the raw entity ID when none of those keys are
  present. No invented data: every label shown is either a real field
  from that exact write, or the real ID.
- **"Operation" is a color folded into the real Action text, not a
  separate invented category column.** Our `action` strings
  (`coupon.update`, `review.moderate`, `wallet.adjust`, ...) don't map
  cleanly onto a generic Create/Update/Delete taxonomy the way the
  reference's "Update Agent"/"Create Agent" labels did — most of this
  trail is neither (`order.status_update`, `cod_remittance.collect`,
  `data_request.export`, `catalog.import`, ...). Rather than force a
  fake category label, the pill shows the real action string, colored
  by verb suffix when it genuinely is `.create`/`.update`/`.delete`,
  neutral otherwise.
- **The one truly unbounded list in this app, handled with a disclosed
  cap rather than true keyset pagination.** Every other redesigned
  admin list fetches its whole (naturally bounded) dataset and
  paginates/searches client-side; the audit trail grows forever. This
  phase fetches up to the list endpoint's own cap (`limit=200`) with
  the real `entity_type`/`action` filters applied server-side, then
  searches and paginates that batch client-side — with a visible note
  ("Showing the most recent 200 matching records — narrow with a
  filter to see older ones") the moment a fetch actually hits the cap,
  rather than silently truncating.
- **Kept the table's expand-to-diff interaction from the original
  page**, restyled into the shared table (desktop, `sm:` and up) /
  card (`sm:hidden`) split — Orders/Catalog/Coupons/Marketing/Reports'
  convention, not Returns/Compliance's card-only one, since the only
  per-row action here is "view," not an inline form.
- **Verified live** against the real audit trail accumulated across
  this entire session's own prior-phase verification (72 real rows on
  disk before this phase's own testing), plus a fresh batch of genuine
  actions driven through the real API (category/coupon/banner
  create+update+delete) rather than inserted directly: confirmed the
  KPI row's real counts, filtered by resource type and by action and
  got exactly the matching rows back, searched by staff name and got
  exactly that staff member's 6 real actions from today, expanded a
  real `coupon.update` row and saw its genuine `{"is_active": false}`
  after-diff, and confirmed derived resource labels (`Diwali Dhamaka`,
  `AUDIT2026`, `Festive Sarees`) render correctly alongside entries
  with no derivable label (falling back to the raw ID). Zero console
  errors, zero horizontal overflow at 1440px and 390px. `tsc --noEmit`,
  `eslint` (zero warnings), the full 365-test backend suite, and a
  clean production build all pass.

## Architecture notes (Phase F35 — Team Redesign)

- **Design reference found via web search, not Figma.** This month's
  Figma MCP quota is exhausted and Figma Community pages 403 to a
  fetch (both confirmed dead ends earlier this run) — a web search for
  "admin team members management page UI design" turned up a live,
  publicly reachable Next.js admin-kit demo page's "Manage Team"
  screen, screenshotted directly with Playwright rather than guessed
  from a text description.
- **One real adaptation, confirmed with the user up front via
  `AskUserQuestion`**: the reference's "Email Verified" column relies
  on a verification concept `Staff` accounts don't have — only
  customers get OTP verification (module 1); a staff account just has
  an optional email + password, never verified. Replaced with the
  real, already-existing `is_active` toggle ("Status: Active/
  Disabled") instead.
- **Two further adaptations, disclosed rather than asked about since
  there was no real alternative to weigh**: no delete/remove-from-team
  endpoint exists (`staff/router.py` has create + list + patch, no
  DELETE) — deactivating is the real mechanism for "this person
  shouldn't have access anymore," so the kebab offers that, never a
  fabricated "Remove." And `last_login_at` — a real field the
  reference didn't show at all — is surfaced as "Last active" since
  it's more informative than "Joined At" alone for a small real team.
- **No backend changes needed** — `StaffOut` already carried
  everything (`email`, `role`, `is_active`, `last_login_at`,
  `created_at`); this phase is frontend-only.
- **Added a client-side self-edit guard the backend itself doesn't
  enforce.** `update_staff`/`require_role` re-check the DB's current
  `role`/`is_active` on every request (no stale-JWT risk — a role
  change or deactivation takes effect on the very next request, not
  the next login), but nothing stops an owner from deactivating or
  demoting *themselves* through this UI, which could lock a
  single-owner store out entirely with no other owner left to undo it.
  The Role select and Active toggle are disabled on your own row (with
  an explanatory note), backed by `GET /staff/me`, matching the same
  self-locking risk in kind (though smaller blast radius) that this
  session's earlier phases have caught and guarded against elsewhere.
- **A real, pre-existing bug found and fixed while verifying this
  page, not specific to Team**: the `<details>`/`<summary>` kebab
  pattern reused from Coupons/Reviews — an absolutely-positioned panel
  inside a table wrapped in `overflow-x-auto` — silently clips its own
  dropdown whenever it's opened on the table's *last* visible row.
  `overflow-x: auto` forces the paired `overflow-y` to compute to
  `auto` too (CSS can't have one axis scroll and the other stay
  visible), and the wrapper's rendered height stops at the last row, so
  a panel opening downward past that edge is clipped out of view even
  though it's genuinely present and passes most "is it visible"
  checks. Reproduced here because Team's own live verification opened
  a kebab on a genuine last/only row (a 1-result search) — something
  Coupons/Reviews' own verification apparently never happened to do.
  Fixed in `StaffRowMenu` with the same portal-to-`document.body`
  technique already used for the PLP's quick-view dialog (F15) for an
  analogous problem: a plain trigger `<button>`, `position: fixed`
  coordinates computed from the trigger's own
  `getBoundingClientRect()` (recomputed on scroll/resize), and an
  outside-click/Escape listener to close. Coupons/Reviews carry the
  same latent bug on their own last row — queued as a separate
  follow-up task rather than widened into this phase's diff.
- **`ToggleSwitch` extracted to `components/admin/ToggleSwitch.tsx`**
  on its second real point of use (first built inline for Coupons,
  F29) — the established convention this session has followed for
  every other shared control (`SplitEditorLayout`, `ContentSubNav`,
  `DonutChart`, `BarChart`).
- **Verified live** against the real 14 staff accounts accumulated
  across this entire session's own prior-phase testing, plus 3 fresh
  ones created through the real `POST /staff` endpoint (varied roles,
  one deactivated) rather than inserted directly: confirmed the real
  KPI counts, the role and status filters returned exactly the
  matching rows, search narrowed correctly, the self-guard genuinely
  disabled the Role select and Active toggle only on the logged-in
  owner's own row (verified both the DOM `disabled` attribute and the
  explanatory note), and the real Active toggle flipped a live account
  end to end with the KPI row and status pill updating immediately.
  Zero console errors, zero horizontal overflow at 1400px and 390px.
  `tsc --noEmit`, `eslint` (zero warnings), the full 365-test backend
  suite (unchanged, no backend edits this phase), and a clean
  production build all pass.

## Architecture notes (Phase F36 — Settings Redesign)

- **Design reference found via web search, not Figma** (this month's
  Figma MCP quota is exhausted and Figma Community pages 403 to a
  fetch — both confirmed dead ends earlier this run): a search for
  "admin dashboard store settings page UI design" led to a live,
  publicly reachable TailAdmin demo's "User Profile" page — no live
  demo of a store-settings page specifically turned up, but this
  screen's pattern (a card per section, each read-only with an "Edit"
  button that swaps the card into a form) generalizes cleanly and was
  screenshotted directly with Playwright rather than guessed from a
  description.
- **The pattern maps onto `StoreSettingsOut` almost exactly as-is** —
  no data gaps to ask about this phase. The single settings row splits
  naturally into four cards (Business info, Order & review policies,
  Cash on delivery policy, Payout bank details) plus the pre-existing
  serviceable-pincodes list, each independently editable rather than
  one long form with one save button as the original page had.
- **No backend changes needed** — every field was already exposed by
  `StoreSettingsOut`/`StoreSettingsUpdateIn` (F10); this phase is
  frontend-only.
- **A new KPI row, added for consistency with every other redesigned
  admin page this run even though the reference didn't have one**:
  Default GST rate / Return window / Serviceable pin codes / COD-
  enabled pin codes — real values read straight off the same
  `StoreSettingsOut`/pincode-list responses every card below already
  uses, not a separate fetch.
- **Bank details keeps its write-only shape.** `StoreSettingsOut` only
  ever returns a masked account number — the Edit form is always blank
  (there's nothing real to prefill it with), same as the original
  page's dedicated always-blank sub-form, just now living inside the
  same card-with-Edit-button shell as every other section instead of
  looking structurally different from its neighbors.
- **`ToggleSwitch` (extracted in F35) gets its third real use** here,
  for both the reviews auto-publish and COD-token-advance-required
  toggles — no further extraction needed, it already lives in
  `components/admin/`.
- **The self-service cancellation cutoff field is now a real `<select>`
  of every actual `OrderStatus` value** (`placed`/`confirmed`/`packed`/
  .../`returned`) instead of a free-text input — the backend doesn't
  constrain this field to an enum server-side (`cancellation_cutoff_
  status: str`), but presenting the real domain as options prevents a
  typo'd status from silently never matching anything in
  `orders/service.py`'s comparison.
- **Follow-up layout fix, caught by looking at the shipped page rather
  than the code**: Settings was the only admin page still constrained
  to `max-w-3xl`, so it rendered as a narrow column with a large empty
  gap to its right while every other redesigned page fills the content
  area — a leftover from the original F10 single-form page, where the
  constraint made sense. Removed it; the view grids widen to four
  columns and the pin-code list wraps into two, cutting the page from
  ~2070px to ~1510px tall at 1400px with no horizontal overflow. The
  pin-code grid breaks at `xl`, not `lg`, because these breakpoints
  measure the viewport while the content area is ~240px narrower (the
  sidebar): at `lg` each card gets ~370px, too tight for a long area
  name plus both status pills, which then wrap into ragged uneven
  rows — verified at 1400/1280/1024/390px.
- **Verified live** against the real store settings and 16 real
  serviceable pin codes accumulated across this session's own prior
  testing (one already genuinely COD-disabled from earlier work):
  edited and saved Business info (GST rate 5%→6%) and confirmed the
  KPI row updated immediately; toggled and saved the COD token-advance
  requirement; filled in and saved real payout bank details for the
  first time this session and confirmed the masked summary rendered
  correctly (`********9012`, `IDIB0001234`); toggled a real pin code's
  COD flag off; added a genuinely new pin code and confirmed both the
  list and the KPI row's count updated to 17. Zero console errors,
  zero horizontal overflow at 1400px and 390px. `tsc --noEmit`,
  `eslint` (zero warnings), the full 365-test backend suite (unchanged,
  no backend edits this phase), and a clean production build all pass.

## Architecture notes (Phase F37 — Categories Redesign)

- **No usable design reference this time.** Searches for a categories/
  tree admin screen returned design-system articles and gated template
  galleries rather than a live page to work from (unlike F35's and
  F36's demos), so this one is built in the shell's own established
  language: KPI row, search, a nested list, inline edit.
- **Three real bugs found and fixed while building, all reproduced
  against a live server before being touched:**
  1. **A one-way door on deactivation.** `/categories/tree` hardcodes
     `is_active` at every level — correct for the storefront, but this
     page read that same endpoint *and* offered a deactivate toggle, so
     disabling a category made it vanish from the only list the page
     could see, with no way left to re-enable it. Reproduced by
     creating a category, disabling it, and watching it drop out of the
     tree. Exactly the shape of the `GET /products` gap F7 closed with
     `GET /products/admin`, and closed the same way: a new staff-gated
     `GET /categories/admin` returning every category, active or not.
     It's a separate literal path rather than a flag on the public
     tree, because a hidden category's very existence is staff-only.
  2. **`update_category` set `parent_id` with no cycle check.** This
     page newly exposes re-parenting for *every* category (the old one
     only set a parent at creation), which would have made the hazard
     reachable. Proven live, by accident, against a server still
     running the pre-fix code: pointing "Sarees" at its own child
     silently detached the entire branch — the admin tree went from 10
     roots to 9 and the whole subtree became unreachable, since those
     rows are no longer roots and no longer descend from one either. A
     cycle that *is* reachable from a root instead recurses until the
     tree builder blows the stack. Guarded server-side now
     (`_assert_no_parent_cycle` walks the ancestor chain, 400 on self
     or descendant), and the parent picker refuses to offer a
     category's own subtree, so the UI can't propose what the API
     would reject.
  3. **Two sidebar items highlighted at once.** `AdminSidebar` marked
     an item active with a per-item `pathname.startsWith(href)`, so on
     `/admin/catalog/categories` both Catalog and Categories lit up —
     visible in this phase's own first screenshot. Replaced with the
     longest-prefix-wins rule `getPageTitle` already used, resolved
     once across every visible section so exactly one link can be
     active. Verified on nested and top-level routes alike.
- **Real per-category product counts**, one `limit=1` call each read
  off the paginated endpoint's own `total` — the same cheap-count trick
  F24's Catalog KPI row uses, and exact regardless of catalog size,
  unlike counting a single fetched page client-side.
- **The Tamil columns are deliberately not surfaced** (closed in F72), confirmed with
  the user: `CategoryCreateIn`/`CategoryUpdateIn` accept `name_ta`/
  `description_ta` and the DB stores them, but `CategoryOut` never
  returns them and nothing on the storefront reads them (only *product*
  name/description are localized, via `localize_product_detail`).
  Editing a field that can never be read back or displayed would be
  worse than leaving the real write-only asymmetry visible — recorded
  here as a known gap rather than papered over.
- **Search deliberately flattens the hierarchy**: a name match deep in
  the tree should be findable without expanding its ancestors, so
  matched rows render at depth 0 rather than hiding under parents that
  didn't match.
- **Verified live** against the real 12 categories accumulated across
  this session (plus a genuine 3-deep branch created through the real
  API to exercise nesting at all): confirmed the KPI row, real product
  counts (25 for the F24 bulk-import category, 3 for Sarees), the
  `└`-marked nesting, and search. Drove the full deactivate → still
  visible → re-enable round trip through the UI, which is precisely
  what was impossible before fix #1. Confirmed the parent picker
  offered 9 options and none of the 3 ids in the edited category's own
  subtree, and that the API rejects all three cycle shapes (self,
  child, grandchild) with clean 400s. Zero console errors, zero
  horizontal overflow at 1400px and 390px. `tsc --noEmit`, `eslint`
  (zero warnings), the full 368-test backend suite, and a clean
  production build all pass.

## Architecture notes (Phase F38 — Shared RowMenu + clipping fix)

- **`components/admin/RowMenu.tsx`** now backs every admin row kebab
  (Coupons, Reviews, Team). F35 fixed the clipping bug inline on Team
  and flagged the other two as a follow-up; doing that follow-up made
  three copies of the same portal/positioning/outside-click logic, so
  it was extracted instead — the "extract at the second real point of
  need" rule this run has followed for `ToggleSwitch`, `DonutChart`,
  `SplitEditorLayout` and the rest. The duplicated `MoreIcon` (three
  copies) came along with it.
- **The original bug**, as described in F35: these tables live inside
  an `overflow-x-auto` wrapper, and CSS caps the paired axis — if
  `overflow-x` is `auto`, a `visible` `overflow-y` computes to `auto`
  too. The wrapper's box ends at the last row, so a panel opening
  downward past that edge was silently clipped, while still sitting in
  the DOM and passing every "is it visible" property check. Portaling
  the panel to `document.body` with `position: fixed` coordinates from
  the trigger's own rect removes it from any ancestor's overflow.
- **Two further bugs found here, both in F35's own fix**, and both
  caught only by measuring what was actually painted rather than
  trusting `is_visible()` — the same property check that hid the
  original bug. The real check used: take the panel's centre point and
  ask `document.elementFromPoint` whether the panel is what's painted
  there.
  1. **It opened off the bottom of the window.** On a last row near the
     viewport bottom the panel ran past it (Coupons 886→980px in a
     900px window), and because it's `fixed`, scrolling could never
     bring it back. It now measures itself and flips to open upward
     when there isn't room below.
  2. **It didn't re-place itself when its own content resized.**
     Coupons' menu swaps to a much taller edit form in place; a panel
     that fitted at 94px tall became 308px and ran to 1064px, putting
     its own Save/Cancel out of reach. A `ResizeObserver` on the panel
     now re-runs placement on any content change. This one surfaced as
     a Playwright click timing out on "element is outside of the
     viewport" — worth chasing rather than dismissing as flake.
  To measure the panel before placing it, the panel renders as soon as
  it's open (hidden for that one pre-placement frame) rather than
  waiting for a position to exist, and placement runs in a layout
  effect so nothing visibly jumps.
- **A pre-existing dead affordance found in passing, deliberately not
  fixed here**: the Reviews kebab offers Unpublish on approved reviews
  and Publish on rejected ones, but `moderate_review` rejects anything
  that isn't `PENDING` with a 409 ("This review has already been
  approved"), so neither can ever succeed. Reproduced live. The error
  is at least surfaced in the panel now, but whether to drop the
  options or make re-moderation genuinely work is a product decision,
  so it's queued as a separate follow-up rather than widened into this
  change.
- **Verified live** on all three pages, opening the kebab on the
  table's actual last row each time: panel fully inside the viewport,
  genuinely painted on top, closing on Escape, and — the part a
  geometry check alone would miss — the actions still writing through
  (a real coupon active-toggle round trip, a real review moderation
  call whose 409 surfaced correctly in the panel). Mobile card variants
  are unaffected by the portal change and still render inline, zero
  horizontal overflow at 390px on all three. `tsc --noEmit`, `eslint`
  (zero warnings), the full 368-test backend suite (unchanged — no
  backend edits this phase), and a clean production build all pass.

## Architecture notes (Phase F39 — Reversible review moderation)

- **Closes the dead affordance F38 found.** The admin Reviews kebab has
  always offered Unpublish on approved reviews and Publish on rejected
  ones, but `moderate_review` rejected anything that wasn't still
  `PENDING` with a 409 ("This review has already been approved"), so
  neither could ever complete. The guard is gone; moderation is now
  reversible in both directions.
- **This was more than a cosmetic gap.** `reviews_auto_publish` (F10's
  store setting) can approve a review the moment it's submitted,
  without a human ever seeing it. Combined with the PENDING-only guard,
  a review that went straight to the storefront could never be taken
  down through any UI or endpoint the app exposes.
- **The cache invalidation had to change with it, and that's the
  subtle part.** `get_product_reviews` is cached under the shared
  `products` version counter, and the old code bumped that counter only
  on approve — reasoning, in its own comment, that "a rejection never
  was, and never will be, shown". True only while an approved review
  could never be un-approved. Now the counter is bumped whenever public
  visibility actually flips, in either direction (`was_public !=
  approve`); without that, an unpublished review stays live on the PDP
  until the counter happens to move for some unrelated reason.
- **The audit trail records `before` as well as `after`**, so an
  approved -> rejected takedown reads as something distinct from a
  first-time rejection — it's the same row and action name otherwise.
- **No frontend change was needed**: the menu already offered exactly
  these two actions, and F38 had already made their errors visible.
  They simply succeed now.
- **Verified live, end to end, with a real Redis running** — the cache
  behavior is the whole risk, and the tests use `fakeredis`, so a
  green suite alone wouldn't have proved the storefront updates.
  Unpublished a genuinely approved review through the admin UI and
  watched the public `GET /products/{slug}/reviews` drop from 1 review
  (avg 4.0) to 0 (avg null), then republished and watched it come
  back; the Rejected tab count tracked 1 -> 2 -> 1 alongside. Also
  confirmed the new regression test is load-bearing by temporarily
  restoring the old bump-on-approve-only logic and watching it fail,
  then pass again once reverted. 2 new backend tests, 1 replaced (the
  old test pinned the 409 this phase deliberately removes); 369 total.
  `tsc --noEmit`, `eslint` (zero warnings), and a clean production
  build all pass.

## Architecture notes (Phase F40 — Final polish sweep)

- **A sweep, not a redesign**: every admin page (18 routes) and every
  storefront page, at 1400px and 390px, checked for horizontal
  overflow, console errors, images that failed to load, and text
  clipped by its own box — then the screenshots actually looked at.
  Overflow and console errors came back clean everywhere, first pass.
- **One real bug, found the same way twice.** Every image in the app
  already had a graceful "no image" state — but only for a *missing*
  URL. A URL that was present and failed to load fell through to the
  raw `<img>`, so the card rendered the browser's broken-image glyph
  with its alt text spilling out beside it. On the admin Catalog that
  meant one row showing a broken icon and a clipped "F25" where every
  other row showed a tidy dash; on the PLP, four product cards looking
  broken among twenty tidy "No image yet" panels.
- **It isn't a seed-data artifact.** The sandbox can't reach the
  external hosts the seed rows point at, which is what surfaced it —
  but the same thing happens in production whenever a Cloudinary asset
  is deleted, a CSV import carries a typo'd URL, or a banner points at
  an external host that goes away. The failure mode is "shop looks
  broken", not "photo missing".
- **Fixed with one shared client component**,
  `components/ImageWithFallback.tsx`: a `next/image` that renders a
  real fallback when the URL is absent *or* fails, so both cases look
  identical to a shopper. Failure is tracked by URL rather than as a
  boolean, so a changed `src` retries — these render inside lists,
  where React reuses a component instance as rows paginate or re-sort.
  Applied to `Thumb` (admin Orders/Catalog/Reviews), `ProductCard`
  (PLP + home grid), the home hero panels and deal-of-the-month, and
  the Contact and Login promo banners. Where a panel already sits on a
  gradient or a solid fill with text over it, that fill *is* the
  fallback, so no placeholder node is passed.
- **The admin banner preview got the same treatment inline**, since it
  deliberately uses a plain `<img>` (arbitrary staff-entered CDN hosts,
  not `next/image`'s allowlist). It matters most there: a staff member
  pastes the URL by hand, and the preview exists precisely to show them
  what shoppers will get — "No image yet" tells them the URL doesn't
  resolve, where a broken glyph looks like the preview is broken.
- **One finding deliberately not "fixed"**: the PLP's "Minimum price"/
  "Maximum price" labels report as clipped, because they're `sr-only` —
  visually-hidden accessibility labels are *supposed* to be clipped to
  a 1px box, and they're correctly giving the two number inputs their
  accessible names. A false positive in the detector, left alone.
- **Verified** by re-running the whole sweep after the change: zero
  broken images, zero overflow, zero console errors across all 23
  pages at both widths, with the screenshots re-checked by eye. 369
  backend tests, `tsc --noEmit`, `eslint` (zero warnings) and a clean
  production build all pass.

## Architecture notes (Phase F41 — Products module pentest)

- **An adversarial pass against one module**, on the user's explicit
  request: read `app/modules/products/{models,schemas,service,router,
  csv_io}.py` looking for exploitable gaps, then attacked the live API
  with real curl/Python requests — not just noting "bad input is
  accepted" in the abstract, but chaining it into an actual outcome
  (a real cart, a real checkout total, a real exported CSV) wherever
  possible, the same standard as any external pentest report.
- **CRITICAL — negative price is an unlimited discount.** Neither
  `VariantIn.price` nor `ProductCreateIn.base_price` had a lower bound,
  so `POST /products` with `price: -500.50` returned 201 and the
  variant was immediately live on the public PDP. Adding it to a cart
  alongside a genuine ₹5,000 purchase produced a real discounted
  checkout quote (₹4,499.50 subtotal, ₹4,769.47 total) — a rogue or
  compromised staff account could sell anything at an arbitrary
  discount, or push a product that pays the buyer. Fixed with
  `Field(..., gt=0)` on both create and update schemas, so the row is
  never written.
- **HIGH — the stock-adjustment guard had a side door.**
  `POST /variants/{id}/adjust-stock` already refused to let `stock_qty`
  go negative, but `PATCH /products/admin/variants/{id}` shared the
  same invariant without enforcing it — `{"stock_qty": -100}` wrote
  straight through, silently corrupting inventory math (negative stock
  reads as "well in stock" everywhere `stock_qty > 0` is checked).
  Fixed with `Field(None, ge=0)` on `VariantUpdateIn.stock_qty`, so the
  same rule now holds on both routes.
- **MEDIUM — the catalog CSV export was a formula-injection vector.** A
  product or variant field starting with `=`, `+`, `-`, `@`, tab, or CR
  (e.g. a product named `=cmd|'/c calc'!A1`) exported byte-for-byte
  into the cell, which Excel/LibreOffice/Sheets evaluates as a formula
  on open — code execution on the store owner's own machine from a
  routine catalog export. Fixed with a `_csv_safe()` helper (OWASP's
  standard mitigation: prefix a leading `'` to force text
  interpretation) applied to every staff-controlled string field on
  export only; re-import keeps the leading quote, a one-time cosmetic
  cost for the rare real name that starts with one of those characters.
- **MEDIUM — an over-length field crashed with a raw 500 instead of a
  clean 422.** None of the string fields had a `max_length` matching
  their DB column width, so a value past it (e.g. a 5,000-character
  product name against `String(300)`) bypassed Pydantic and hit the
  database's own constraint, surfacing as an unhandled 500. Fixed by
  adding `max_length` to every string field across
  `Category`/`Product`/`Variant` create and update schemas, mirrored
  from `models.py`.
- **LOW — `limit=-1` slipped past validation.** The pagination `limit`
  query params had `le` but no `ge`, so `100000` correctly 422'd but
  `-1` didn't — Python silently turned it into a negative list slice,
  dropping the last row rather than erroring. Fixed with
  `ge=1` added to both `list_products` and `admin_list_products`.
- **INFO, not fixed — a stored `<script>` payload in a product name is
  not exploitable.** React's default JSX escaping renders it as inert
  text everywhere the PDP/PLP display a product's name, so the "stored
  XSS" a raw string search suggests never actually executes. Verified
  live with Playwright rather than assumed safe: zero `dialog` events,
  and the payload's `innerText` on the page reads as literal text, not
  markup. Left as-is; noted here as a defense-in-depth reminder for any
  future field that renders with `dangerouslySetInnerHTML`.
- **Fixed, tested, and re-verified live.** All five real findings got a
  targeted fix plus a regression test in the new
  `tests/test_products_security.py` (20 tests: schema-level
  `ValidationError` checks and full HTTP-level exploit reproductions),
  then every original exploit request was re-run by hand against the
  freshly-restarted server to confirm it now fails cleanly — 422s
  naming the actual problem, and the exported CSV cell reading
  `'=cmd|'/c calc'!A1` instead of executing. 389 backend tests
  (369 + 20 new), `tsc --noEmit`, `eslint`, and a clean production
  build all pass after regenerating the OpenAPI schema and API types
  from the fixed server.

## Architecture notes (Phase F42 — Customers module pentest)

- **Same adversarial pass, one module over.** Read
  `app/modules/customers/{models,schemas,service,router}.py` for
  exploitable gaps, then attacked the live API with real curl/Python
  requests, chaining each into a real outcome rather than noting "bad
  input is accepted" in the abstract — the standard set by the products
  pentest (F41). Per the user's instruction, fixed at minimum every
  CRITICAL/HIGH finding; the two HIGH findings here got fixed, and the
  MEDIUM ones (same well-understood class already fixed once in F41)
  were rolled in too since they're the same quick, low-risk pattern.
- **HIGH — no throttle at all on `POST /customers/login`.** The OTP
  login path has a documented rate limit (3 requests/10min plus 5
  wrong-guess attempts per code); the password path had none —
  proved live with 15 wrong passwords in a row against a real account,
  all cleanly rejected, then the correct password still logging in on
  the 16th try. Fixed with the same Redis INCR/EXPIRE shape already
  used for OTP, keyed per email: 5 attempts per 10 minutes, then a 429.
- **HIGH — the OTP anti-spam limiter was keyed on the raw phone
  string, not the real number.** `+919000000501` correctly hit its
  3-per-10-min cap on the 4th request — but `919000000501` (no `+`),
  `9000000501` (no country code), and even `+919000000501` with a
  stray leading/trailing space each got their own independent budget,
  proven live by exhausting one spelling's limit and then sailing
  through on three others for the byte-for-byte same real WhatsApp
  recipient. Beyond the spam/cost-abuse angle, it silently defeats this
  module's own documented design (IDN-1/IDN-3: "a verified OTP claims
  your guest order history") whenever the two flows spell a shopper's
  number differently. Fixed with a `normalize_phone()` helper
  (canonicalizes to the `+91XXXXXXXXXX` E.164 form every other
  `Customer.phone` in this codebase already assumes) called at every
  service-layer entry point that receives a raw phone string —
  `request_otp`, `verify_otp`, `register_email_password`,
  `complete_google_signup`, `get_or_create_guest_customer` — so the
  fix holds for the checkout/manual-order paths too, not just the ones
  this module's own router exposes.
- **MEDIUM — three more overlong-field-crashes-with-a-raw-500
  findings**, the identical bug class fixed in F41: `EmailRegisterIn`
  had no `max_length` on `name`/`phone`, and `AddressIn`/
  `AddressUpdateIn` had none on `label`/`line1`/`line2`/`landmark`/
  `city`/`state` — each bypassed Pydantic and hit the DB's own column
  width as an unhandled `DataError`. Fixed by adding `max_length`
  mirroring `models.py`'s column widths, same as F41.
- **MEDIUM — `PATCH /customers/me` had no duplicate-email check.**
  Setting your own email to one already registered to another customer
  hit the unique-constraint `IntegrityError` and crashed with a raw 500
  instead of a clean 409. Fixed by moving the route's logic into a new
  `service.update_profile()` that checks for an existing owner of the
  new email first.
- **MEDIUM — `GET /customers/admin?limit=-1` crashed instead of
  422ing**, again the F41 missing-`ge=1` bug — but worse here: the
  products list endpoint silently mis-sliced on a negative limit,
  while this one hits Postgres's own `LIMIT -1` directly and crashes
  with a raw 500. Fixed with `ge=1` on the query param.
- **Verified clean, not fixed (no bug found)**: address-book IDOR
  (an attacker's token gets a clean 404 on another customer's address
  ID), and cross-audience token isolation (a staff token 401s on
  customer-only routes and vice versa) — both proved live, not assumed.
- **LOW/INFO, flagged but not fixed**: `POST /customers/register`'s
  409 on an existing email/phone is a (common, low-severity) account-
  enumeration oracle; `POST /customers/me/avatar` reads an upload fully
  into memory with no content-type/size check before forwarding to
  Cloudinary — DoS-shaped, so not exploited, noted as a hardening item.
- **Fixed, tested, and re-verified live.** 14 new regression tests in
  `tests/test_customers_security.py` (service-level checks plus full
  HTTP-level exploit reproductions), then every original exploit —
  including the phone-formatting bypass, retested with three format
  variants each exhausting the same shared budget — re-run by hand
  against a freshly-restarted server. 403 backend tests (389 + 14 new),
  `tsc --noEmit`, `eslint`, and a clean production build all pass
  after regenerating the OpenAPI schema and API types from the fixed
  server.

## Architecture notes (Phase F43 — Customers module pentest, round 2)

- **A second, deeper adversarial pass on request**, going past the
  surface F42 covered into the OAuth/token/guest-cart identity
  plumbing — and, deliberately, into F42's own fix code, on the theory
  that a security fix deserves the same hostile read as the bug it
  closes.
- **HIGH — regression: F42's own phone-normalization fix had a unicode
  bypass, reopening the HIGH it was meant to close.**
  `normalize_phone()` stripped non-digits with `\D`, which runs in
  Python 3's default *unicode* mode and does not match unicode decimal
  digits — Arabic-Indic `٩٠٠٠٠٠٠٥٠١` and Bengali `৯০০০০০০৫০১` (both
  "9000000501") each normalized to a different string than the ASCII
  version, so the OTP rate-limit-bypass/identity-fragmentation bug F42
  reported as fixed was, for any unicode-digit input, still open.
  Fixed by matching the explicit ASCII class `[^0-9]` instead of `\D` —
  every non-ASCII-digit input now collapses to the same non-deliverable
  value rather than minting its own distinct "phone number". The
  lesson generalizes: a security fix needs the same live-server,
  re-run-the-exploit verification as the finding it closes, not just a
  unit test that only checks the inputs the finding used.
- **MEDIUM — unauthenticated 500 on `GET`/`POST /cart` via an
  over-length `X-Guest-Cart-Token` header.** The guest-cart identity
  header went straight into a `Cart.guest_session_token` `String(64)`
  INSERT with no length check — a 5,000-byte header crashed the app's
  single most-hit endpoint, no auth required, with a raw
  `StringDataRightTruncation` 500. Fixed with `max_length=64` on the
  FastAPI `Header(...)` parameter itself, so a real client's own token
  (always exactly `_new_guest_token()`'s length) is never affected and
  an over-length one now gets a clean 422 before the service layer
  even runs.
- **LOW — the F42 login rate limiter never reset on success.** A real
  shopper logging in 6 times in 10 minutes (a few devices, a flaky
  retry) would hit the same 429 meant for a guesser. Fixed by clearing
  the Redis key on a successful login — the budget exists to stop
  guessing, not to lock out someone who kept typing their own password
  correctly.
- **INFO, hardened**: `OTPVerifyIn.phone` had no `max_length` (unlike
  `OTPRequestIn.phone`) — harmless today since it only ever reaches a
  `SELECT`, but inconsistent for no reason; matched to the same bound.
  `POST /customers/me/avatar` (flagged in F42, not fixed then) now
  rejects a non-`image/*` content type and reads at most 5MB via
  `file.read(n)` rather than buffering an unbounded upload before
  checking it.
- **Verified live, no bug found**: a logged-in attacker who supplies a
  victim's `guest_session_token` at login does absorb that victim's
  unclaimed guest cart — confirmed by design, not a vulnerability,
  since the token is a 32-byte random bearer secret (same trust model
  as a session cookie) and only exploitable with a separate leak.
  Google Sign-In's server-stored, single-use signup token and its
  email-mismatch 409 on phone-claim held up under the same hostile
  read.
- **Fixed, tested, and re-verified live.** 6 new regression tests
  across `tests/test_customers_security.py`, `tests/test_cart.py`, and
  `tests/test_customer_avatar.py`, plus every exploit re-run by hand
  against a freshly-restarted server — including confirming the
  unicode-digit inputs no longer interfere with the real ASCII
  number's own rate-limit budget. 409 backend tests (403 + 6 new),
  `tsc --noEmit`, `eslint`, and a clean production build all pass
  after regenerating the OpenAPI schema and API types from the fixed
  server.

## Architecture notes (Phase F44 — Cart module pentest)

- **A third module pentested with the same methodology**, on request:
  read `app/modules/cart/{models,schemas,service,router,checkout}.py`
  adversarially, then attacked the live API with real HTTP requests —
  chaining findings into real cart state, checking whether they reach
  an order, not just noting "bad input is accepted."
- **MEDIUM — `PATCH /cart/items/{id}` bypassed the stock cap
  `POST /cart/items` enforces.** `add_item` caps at
  `min(quantity, max(stock_qty, 1))`; `update_item_quantity` just
  wrote `quantity` straight through. Proven live: `POST` with
  `quantity=999999` against a stock-1 variant correctly stored 1, then
  `PATCH quantity=99999` on that same line stored 99999 outright — the
  exact same asymmetry-between-sibling-routes pattern the products
  (F41) and customers (F42) pentests each found once. The checkout
  quote's stock gate meant this never reached a real order, but the
  cart itself held a quantity the app calls impossible. Fixed by
  applying the identical cap in `update_item_quantity`.
- **MEDIUM — unauthenticated 500 via integer overflow on the same
  route.** `UpdateItemIn.quantity` had `ge=1` and no upper bound;
  `cart_items.quantity` is a Postgres `Integer` (int4).
  `PATCH {"quantity": 2147483648}` → `NumericValueOutOfRange` → a raw,
  no-auth-required 500. Fixed with `le=999` on both `AddItemIn` and
  `UpdateItemIn` — far beyond any real single-line purchase, and a
  quantity that large would already 422 as a stock-cap violation
  either way now.
- **MEDIUM — unauthenticated 500 via an over-length coupon code.**
  `ApplyCouponIn.code` had no `max_length`; `carts.coupon_code` is
  `String(50)`. `POST /cart/coupon` with a 5,000-char code crashed
  with `StringDataRightTruncation` — `apply_coupon` writes the code
  and commits *before* validating it, so the crash lands on the write.
  Fixed with `max_length=50` mirroring the column.
- **LOW, verified but not fixed — a guest cart's coupon preview skips
  the per-customer usage limit.** `validate_coupon`'s per-user check is
  gated behind `if customer_id is not None:`, so an anonymous cart
  shows a coupon the same shopper already exhausted as freely
  reusable. Traced end-to-end: this can't be closed at cart/coupon-
  apply time because a guest isn't identified by phone until order
  placement — but `place_order` resolves the real customer from
  `guest_phone` *before* calling `get_cart_detail`/`redeem_coupon`
  again, under a `FOR UPDATE` lock, so the discount that actually
  reaches payment is always correctly gated. The bug is a misleading
  preview number, not a money-losing one; left as a documented
  limitation of the guest-identity design rather than patched.
- **INFO, hardened while in the area — a variant deactivated after
  being added to the cart showed no warning at all.** `_item_out`'s
  `stock_warning` only ever compared `quantity` to `stock_qty`, so a
  variant with plenty of stock left but `is_active=False` (a staff
  pull) looked like a perfectly normal line until checkout/order
  placement rejected it outright with no advance notice. Fixed by
  surfacing `"No longer available"` the same way an out-of-stock line
  already does — also means the checkout quote's stock-warning gate
  now correctly blocks it earlier than order placement's own check.
- **INFO, verified as intended, not a bug**: a sold-out variant can
  still be added at quantity 1 (`add_item`'s cap floor is
  `max(stock_qty, 1)`) — surfaced as a warning and blocked at
  checkout, matching the same "show it, don't silently refuse it"
  pattern the rest of the cart uses for stock problems.
- **Verified live, no bug found**: cross-cart item IDOR (an attacker's
  guest token gets a clean 404 on both `PATCH` and `DELETE` of another
  cart's item id), the checkout quote's stock/coupon gates, order
  placement's row-locked stock deduction and coupon redemption, and
  the DB pool recovering cleanly after every induced 500.
- **Fixed, tested, and re-verified live.** 4 new regression tests in
  `tests/test_cart.py`, plus every exploit re-run by hand against a
  freshly-restarted server, including the deactivated-variant warning
  end-to-end (add while active, deactivate, re-fetch the same cart).
  413 backend tests (409 + 4 new), `tsc --noEmit`, `eslint`, and a
  clean production build all pass after regenerating the OpenAPI
  schema and API types from the fixed server.

## Architecture notes (Phase F45 — Closing the cart pentest's LOW/INFO)

- **The two findings F44 left as "documented, not fixed."** F44
  reasoned the LOW coupon gap was money-safe (payment re-validates
  under a lock) and the INFO sold-out-addable-at-qty-1 was intended
  UX, but on request both got a real fix rather than staying notes.
- **LOW — a guest's checkout quote now honors the per-customer coupon
  limit, given their phone.** `validate_coupon`'s per-user check needs
  a real `customer_id`, and a guest cart has none until the checkout
  step collects a phone for guest delivery — the same
  `guest_phone` field `PlaceOrderIn` already takes. `CheckoutQuoteIn`
  now accepts the same optional field; a new `_resolve_coupon_identity`
  helper does a **read-only** lookup (never creates a `Customer` row)
  and, if a real account already exists for that phone, uses its id
  for the coupon check — a phone nobody's seen before has no
  redemption history by definition, so it correctly falls through to
  today's "can't tell, don't block" behavior. Wired through the
  frontend's existing `guestPhone` checkout-page state into both
  `getCheckoutQuote()` call sites, so the discount preview a guest
  sees right before "Place Order" now matches what payment will
  actually honor, instead of possibly promising a discount that's
  already spent.
- **INFO — a genuinely sold-out variant can no longer be added to the
  cart.** `add_item`'s old cap floor was unconditionally
  `max(stock_qty, 1)`, landing a 0-stock variant in the cart at
  quantity 1 regardless. There was no real reason for that —
  `OutOfStockBehavior.NOTIFY_ME` is this app's actual answer to "tell
  me when it's back," not a phantom cart line — so a brand-new line
  for a 0-stock variant is now rejected outright with a 400. An
  *existing* line that goes out of stock after the fact is untouched
  by a further `add_item` call (nothing new is being added, and the
  quantity is never grown past what's really available), matching the
  invariant `add_item`'s existing-item branch already had.
- **A real correctness bug found while making that INFO fix.**
  F44's own `update_item_quantity` fix capped at `max(stock_qty, 1)`
  — copied from `add_item`'s *new-item* branch, but `update_item_
  quantity` always modifies an *existing* line. That floor-of-1 meant
  a PATCH re-submitting a line's own current quantity (or any value at
  or above it) on a line that had since gone out of stock silently
  shrank it to 1, even when the shopper never asked for a reduction.
  Fixed to mirror `add_item`'s existing-item invariant instead —
  `max(stock_qty, item.quantity)` — so only an explicit lower value
  ever shrinks a line.
- **Fixed, tested, and re-verified live.** 5 new regression tests
  across `tests/test_cart.py` and `tests/test_checkout.py` (including
  one proving an unknown phone still shows the discount, and one
  proving the quantity-preservation fix specifically), plus every
  fix re-verified by hand against a freshly-restarted server — the
  coupon quote flipping from a real discount to `"You have already
  used this coupon"` the moment the already-redeemed phone is passed,
  and a live `POST /cart/items` against a zeroed-stock variant now
  returning a clean 400. 418 backend tests (413 + 5 new),
  `tsc --noEmit`, `eslint`, and a clean production build all pass
  after regenerating the OpenAPI schema and API types from the fixed
  server.

## Architecture notes (Phase F46 — Orders module pentest)

- **The highest-value target yet, on request**: orders is where money
  actually moves. Read `app/modules/orders/{models,schemas,service,
  router,notifications}.py` adversarially, tracing every path that
  touches `stock_qty` and every place a status transition happens,
  not just the request/response shapes.
- **HIGH — cancelling an order never returned its stock to
  inventory.** `_deduct_stock_or_raise` decrements `stock_qty` at
  placement for every order (self-service and staff-manual alike);
  `transition_order_status` and `self_service_cancel` only ever
  flipped the status and wrote a log row. A codebase-wide search
  confirmed the *only* other path that increases `stock_qty` is
  staff's manual `adjust_stock` — nothing automatic ever gave a
  cancelled order's units back. Made concrete by two facts already
  true of this store's config: `cod_token_advance_enabled` leaves a
  COD order at `PLACED` with no payment captured, and
  `PLACED → CANCELLED` is a legal transition — so placing and
  cancelling costs a shopper nothing while a real unit silently
  disappears from inventory every time. Verified live: one real
  order against a real product (register → add to cart → place COD →
  confirm stock dropped by the ordered quantity → cancel → confirm
  it came back to exactly the starting count), through the actual
  HTTP endpoints, not just at the service layer.
- **Fixed** with a `_restock_cancelled_order()` helper called from
  inside `transition_order_status` whenever `new_status ==
  CANCELLED` — covering every caller (self-service cancel *and* an
  admin status update) from one place, since both funnel through
  that same function. Row-locks each variant with `with_for_update()`
  the same way placement's own deduction does, so a restock racing a
  concurrent purchase can't lose an update. Idempotency is structural,
  not a flag: `CANCELLED` has no outgoing edges in
  `_ALLOWED_TRANSITIONS`, so this can only ever run once per order.
- **Verified live, no bug found**: address-book IDOR on
  `_resolve_or_create_address` (an order can't be placed against
  another customer's saved address), `get_order_or_404` + the
  customer-id check on `GET /orders/{id}` and `POST /{id}/cancel`
  (a stranger's order id returns a clean 404, not another shopper's
  order), and the COD-eligibility/value-cap checks holding under a
  manually-crafted payload.
- **Noted, not fixed — the same root cause reaches returns too.**
  `returns/service.py::resolve_return` refunds real money (gateway
  refund or a wallet credit) on an approved return but, like
  cancellation before this fix, never touches `stock_qty` either — a
  returned item is money-out with no unit back on the shelf. Flagged
  as a closely related but separate finding in a different module,
  not folded into this fix silently.
- **Fixed, tested, and re-verified live.** 3 new regression tests in
  `tests/test_orders.py`, including one that repeats the full
  place→cancel cycle three times and asserts stock returns to its
  starting count every time — proving the fix holds under repetition,
  not just once. 421 backend tests (418 + 3 new), `tsc --noEmit`,
  `eslint`, and a clean production build all pass (no OpenAPI/type
  changes — this fix is entirely internal to the service layer).

## Architecture notes (Phase F47 — Payments module pentest)

- **The highest-stakes target yet, on request**: payments is where
  real money is confirmed as captured. Read
  `app/modules/payments/{models,schemas,service,router,gateway}.py`
  adversarially — this pass stayed to a code-level read plus a single,
  narrowly-scoped live proof, rather than firing exploit payloads
  against the module that moves money.
- **HIGH — the webhook signature check failed open when
  `RAZORPAY_WEBHOOK_SECRET` is unconfigured.**
  `RazorpayGateway.verify_webhook_signature` computed
  `hmac.new(self._webhook_secret.encode(), payload_body,
  hashlib.sha256)` unconditionally — and the secret defaults to `""`
  (`config.py`) and ships blank in `.env.example`. HMAC over an empty
  key is still a well-defined function anyone can compute: an attacker
  who knows the payload can produce the exact digest the old code
  would accept as "proof this came from Razorpay." Since
  `handle_webhook_event` treats a valid signature as full
  authentication, a forged `payment.captured` delivery would confirm a
  real order and clear the cart with no payment ever captured — under
  the exact config this store ships with today, not a hypothetical
  misconfiguration.
- **Fixed** by failing closed: `verify_webhook_signature` now returns
  `False` immediately when `self._webhook_secret` is empty, before
  ever computing an HMAC with it. An unconfigured gateway now
  authenticates nothing rather than authenticating everything — the
  same "provisional, pending stakeholder confirmation" posture Risk R2
  already documents for Razorpay, just enforced instead of merely
  described.
- **Verified live against the exact deployed config**: with this
  environment's real (blank) `RAZORPAY_WEBHOOK_SECRET`, POSTed a
  forged `payment.captured` webhook to `/api/v1/payments/webhook`
  signed with the same empty-key HMAC the old code would have
  accepted — the live endpoint now returns a clean 400 `"Invalid
  webhook signature"`. The signature check runs before any database
  read or write, so the forged request left no artifacts to clean up.
- **Noted, not fixed — two related findings surfaced by the same
  read**: `create_payment_order` never re-asserts that `payment.amount`
  still matches the order total between placement and payment (no
  mutation path was found, but the invariant isn't checked either);
  and the webhook handler trusts a validly-signed `payment.captured`
  event without cross-checking its amount against `payment.amount`,
  so a partial or under-captured payment would still confirm the full
  order. Both are real gaps worth a follow-up pass, not folded into
  this fix.
- **Fixed, tested, and re-verified live.** 3 new regression tests in
  `tests/test_payments.py`: the forged-signature case directly against
  `RazorpayGateway` (using the same empty-key HMAC the old code would
  have accepted), a sanity check that a real configured secret still
  verifies correctly and still rejects a wrong one, and an end-to-end
  case through `handle_webhook_event` proving a forged webhook can no
  longer confirm an order. 424 backend tests (421 + 3 new),
  `tsc --noEmit`, `eslint`, and a clean production build all pass (no
  OpenAPI/type changes — this fix is entirely internal to the gateway
  class).

## Architecture notes (Phase F48 — Closing the payments pentest's remaining findings)

- **The two MEDIUMs F47 flagged but didn't fix**, closed on request:
  a validly-signed `payment.captured` webhook confirming an order for
  less than it owes, and `create_payment_order` trusting a stored
  `payment.amount` with no re-check against what the order actually
  owes.
- **Webhook amount cross-check.** `handle_webhook_event`'s
  `payment.captured` branch now compares the webhook entity's
  `amount` (paise — the same unit `RazorpayGateway.create_order`
  requested in the first place, so a legitimate full capture always
  matches exactly) against `payment.amount` before marking the
  payment `PAID` and confirming the order. A mismatch still
  acknowledges the delivery (it's genuine, signed Razorpay traffic)
  but leaves the order at `PLACED` and logs a `webhook_amount_mismatch`
  error for staff to reconcile by hand via the admin order-status
  route, rather than silently treating an under-capture as settled in
  full.
- **`create_payment_order` amount invariant.** Before quoting Razorpay
  an amount to charge, the function now recomputes the authoritative
  expected amount (`order.total` for a prepaid order,
  `settings.cod_token_advance_amount` for a COD-token-advance one) and
  asserts it matches `payment.amount`, raising a 409 and never
  reaching the gateway if it doesn't. No live path was found that
  drifts the two apart today — this is deliberately a "turn a future
  bug into a loud refusal, not a silently wrong charge" invariant, the
  same posture the codebase already takes toward untrusted client
  totals elsewhere (checkout quote, order placement).
- **Verified live, both fixes, through the real HTTP endpoints with a
  real HMAC signature** (a temporary non-empty webhook secret was
  configured for this verification only, then restored to this
  environment's actual blank default afterward — F47's fail-closed fix
  means a blank secret rejects every webhook outright, which would
  have masked the amount check from a live HTTP test): a genuinely
  signed `payment.captured` webhook reporting ₹1 less than owed left a
  real order at `PLACED`; the same webhook with the correct amount
  confirmed it. Separately, tampering a real order's `payment.amount`
  by ₹1 directly in the database and then calling
  `POST /payments/create-order` returned a clean 409 without ever
  reaching the gateway.
- **Test-fixture note**: the existing `_captured_webhook` test helper
  had no `amount` field at all — every prior webhook test in
  `tests/test_payments.py` and `tests/test_orders_router.py` would
  have started failing the moment the amount check landed. Fixed by
  making `amount_paise` a required (no-default) parameter on the
  helper and updating every call site to pass the real amount off the
  `create_payment_order` response — deliberately no convenient
  default, since a default could have hidden a real regression in the
  exact check this phase adds.
- **Fixed, tested, and re-verified live.** 3 new regression tests in
  `tests/test_payments.py`: an under-captured webhook leaving the
  order unconfirmed, a matching-amount sanity check alongside it, and
  a tampered-`payment.amount` case for `create_payment_order`. 427
  backend tests (424 + 3 new), `tsc --noEmit`, `eslint`, and a clean
  production build all pass (no OpenAPI/type changes — both fixes are
  entirely internal to the service layer).

## Architecture notes (Phase F49 — Coupons module pentest)

- **A fifth module pentested with the same methodology**: read
  `app/modules/coupons/{models,schemas,service,router}.py`
  adversarially, then chased the discount all the way through to the
  one place it can turn into real money leaving the store — a return.
- **HIGH — a discounted order refunded the full, undiscounted price.**
  `returns/service.py::resolve_return` computed
  `refund_amount = price_at_purchase * quantity` — the pre-discount
  list price — with no idea `order.discount` existed. Proved live: a
  2 × ₹1,000 order with a flat ₹400 coupon is paid at ₹1,696
  (post-discount + GST); returning one line credited the full ₹2,000
  list price. **Net gain ₹304 per buy-and-return cycle**, repeatable
  with any coupon, no special access needed — the `STORE_CREDIT` path
  (every COD order, per REV-3) posts straight to `wallet_ledger` with
  no external sanity check, so a staff member approving the return in
  good faith had no signal anything was wrong.
- **Fixed by snapshotting each line's own share of the discount at
  placement**, the same "freeze the truth now, read it back later"
  reasoning `price_at_purchase` itself already exists for — rather
  than re-deriving coupon scope eligibility against product/category
  data that may have changed by the time a return is requested months
  later. A new `OrderItem.discount_amount` column (migration
  `6a9245cd73bc`) is populated by a new
  `coupons/service.py::apportion_discount_by_scope()`, which splits an
  already-validated discount total across cart lines proportional to
  each line's share of the coupon's *eligible* subtotal — a line
  outside the coupon's scope gets exactly 0, not an unfair slice of a
  discount it was never eligible for. `resolve_return` now computes
  `price_at_purchase * quantity - discount_amount`, floored at 0 as a
  defensive guard against a separate, lower-severity finding (percent
  coupons have no upper-bound validation today, so a pathological
  >100% coupon could otherwise push a line's share past its own list
  price).
- **Verified live against the real Postgres database, migration
  applied.** Re-ran the exact original exploit end-to-end after
  `alembic upgrade head`: same order shape, same coupon — refund
  dropped from ₹2,000 to ₹1,600, now correctly *under* the ₹1,696
  paid (the remaining gap is GST, an existing, documented, unrelated
  simplification — a shortfall to the customer, not a new gain).
- **Existing orders are unaffected going forward, not retroactively
  fixed.** The new column defaults to 0 for every order placed before
  this migration — there's no way to recover a historical order's
  true per-line split after the fact, so a return against an old,
  pre-fix order still refunds full price. Only newly placed orders get
  an accurate split; noted in the migration's own docstring.
- **Noted, not fixed** (four lower-severity findings, all still
  open): a cancelled order never releases its coupon redemption
  (`used_count`/`CouponRedemption` only ever increment — the same
  never-undone pattern F46 found and fixed for stock, one module
  over); coupon `value`/`min_order_value`/`usage_limit`/
  `per_user_limit` have no upper or lower bounds, so a >100% percent
  coupon or a `per_user_limit=0` (silently bricking the coupon for
  everyone) can be created; coupon codes are exact-match with no
  case/whitespace normalization; and `CouponRedemption.order_id` has
  no foreign key, a stale "add once orders exist" TODO from WP06.
- **Verified clean, no bug found**: the CPN-4 concurrency guard
  (`SELECT … FOR UPDATE` on the coupon row, re-validated *and*
  incremented under the same lock — no double-redemption race);
  `redeem_coupon` re-validating rather than trusting the cart's
  earlier verdict; and `FLAT` discounts already correctly capped at
  the eligible subtotal.
- **Fixed, tested, and re-verified live.** 3 new regression tests in
  `tests/test_returns.py`: the exact exploit scenario now refunding
  under what was paid, a two-line order proving the discount splits
  proportionally to each line's own price, and a scoped coupon proving
  an out-of-scope line's return is untouched. 430 backend tests
  (427 + 3 new), `tsc --noEmit`, `eslint`, and a clean production
  build all pass (no OpenAPI/type changes — `discount_amount` isn't
  exposed in any API response).

## Architecture notes (Phase F50 — Wishlist module pentest + fixes)

- **A sixth module pentested with the same methodology**: read
  `app/modules/wishlist/{models,schemas,service,router}.py`
  adversarially, then followed both alert paths
  (`notify_restock_alerts`/`notify_discount_alerts`) and the
  move-to-cart path out into the products, cart, orders, and customers
  modules they actually touch. Kept to code review plus minimal,
  non-destructive live checks against self-created rows, cleaned up
  after — no live exploitation of real data.
- **HIGH — a product withdrawn from sale (`Product.is_active = False`)
  could still be bought.** Every stock/availability check in the
  purchase path only ever looked at `variant.is_active`, never the
  product it belongs to: `wishlist/service.py::add_to_wishlist`,
  `cart/service.py::_get_variant_or_404`, and
  `orders/service.py::_deduct_stock_or_raise` all let it straight
  through. Proved live: withdrew a test product, wishlisted its
  variant, and `move-to-cart`/direct `POST /cart/items` both added it;
  a cart line added *before* withdrawal checked out cleanly too.
  Fixed by checking `Product.is_active` alongside `variant.is_active`
  at all three points (wishlist add, cart add, and checkout's own
  stock deduction — so an already-in-cart line can't slip through
  either), plus `wishlist_item_out`'s `in_stock` flag and
  `cart/service.py::_item_out`'s `stock_warning` ("No longer
  available") now account for it too, so a shopper sees the same
  "gone" signal a deactivated variant already gave, not silence until
  checkout rejects it.
- **HIGH — the wishlist's alert opt-in let anyone spam a stranger's
  WhatsApp number.** `customers/service.py::register_email_password`
  (and Google sign-up) accept any caller-supplied phone number and
  mark the account `is_verified=True` with no OTP step ever confirming
  the registrant controls it. Proved live: registered with an
  arbitrary, never-seen phone number and it came back `is_verified:
  true` on the first request — no OTP anywhere in the flow. Combined
  with wishlist's `notify_on_restock`/`notify_on_discount`, an
  attacker could opt a real stranger's number into restock/price-drop
  alerts, making the store's own WhatsApp Business number send that
  stranger unsolicited messages indefinitely, at the store's expense
  and at real risk to the number's WhatsApp Business standing.
  Fixed with a new `Customer.phone_verified_at` column (migration
  `b3f4c9d2e1a7`), deliberately distinct from the existing
  `is_verified` (which register/Google sign-up already set True for
  unrelated reasons and other code may read) — set only by
  `verify_otp`'s own `_get_or_create_customer` call, the one path that
  actually proves phone ownership. `add_to_wishlist` now 400s a
  request to turn either alert flag on unless the phone is
  OTP-verified (saving without the flags still works for anyone); both
  `notify_restock_alerts` and `notify_discount_alerts` also recheck
  `phone_verified_at` at send time, not just at opt-in time, so a row
  that already had the flag set from before this fix can't fire
  either.
- **MEDIUM — a DPDP-deleted (anonymised) account's wishlist alerts kept
  firing.** `compliance/service.py::anonymize_customer` deletes
  addresses but never touches `wishlist` rows, and the alert senders
  only ever checked `customer is None`, not `customer.is_active`.
  Proved live via the test suite: anonymising a customer, then
  restocking a variant they'd wishlisted, still queued a
  `wishlist_back_in_stock` send to their now-synthetic placeholder
  phone. Fixed by having both alert senders also skip
  `not customer.is_active`, alongside the same `phone_verified_at`
  recheck above.
- **MEDIUM — a withdrawn product's wishlisters got "back in stock"
  alerts for something they still couldn't see or buy.**
  `notify_restock_alerts`/`notify_discount_alerts` only ever checked
  `product is None`, not whether it was still active. Fixed by
  skipping `not product.is_active` too, alongside `add_to_wishlist`
  itself now refusing to wishlist a withdrawn product's variant in the
  first place (see the HIGH above) — closing both the new-add and the
  already-wishlisted-then-withdrawn cases.
- **Noted, not fixed** (four lower-severity findings, all still open):
  re-adding an already-wishlisted item without the notify flags
  silently turns previously-on alerts off with no warning to the
  shopper (and returns `201` rather than `200` on the update path);
  `add_to_wishlist`'s check-then-insert isn't safe under true
  concurrency (two simultaneous adds of the same never-before-wishlisted
  variant can both pass the existence check and race the unique
  constraint into a raw 500 — Postgres-only, not reproducible against
  SQLite's single-writer test suite); no cap on wishlist size or
  pagination on `list_wishlist` (each item costs two extra queries);
  and stock returned by a cancelled order (`_restock_cancelled_order`,
  F46) doesn't trigger `notify_restock_alerts`, unlike a manual
  `adjust_stock` — a shopper waiting on an item that comes back this
  way never hears about it.
- **Verified clean, no bug found**: ownership checks on
  remove/move-to-cart (another customer's wishlist_id 404s); every
  endpoint requires customer auth; `MoveToCartIn.quantity` and the
  notify flags reject malformed input cleanly, not with a raw 500;
  and an unknown/garbage `wishlist_id` 404s rather than crashing.
- **Fixed, tested, and re-verified live.** 8 new regression tests
  across `tests/test_wishlist.py`, `tests/test_wishlist_router.py`,
  `tests/test_cart.py`, and `tests/test_orders.py` (2 new + 1 helper
  change each in the wishlist files' existing customer fixtures, to
  keep representing an OTP-verified customer post-fix). 441 backend
  tests (441 = 430 + 11 new/changed) all pass. Re-ran the exact
  exploits live against the real Postgres database with migration
  `b3f4c9d2e1a7` applied: the unverified-phone opt-in now 400s, the
  withdrawn-product wishlist/move-to-cart/direct-cart-add all now
  404/404/404 instead of succeeding; all test rows created for the
  live check were deleted afterward, no real data touched. No
  frontend changes — `phone_verified_at` isn't exposed in any API
  response, and no frontend UI currently sets the notify flags to
  `true` (both default `false`), so this fix is dormant, not
  breaking, for the current frontend.

## Architecture notes (Phase F51 — Closing the wishlist pentest's remaining LOW findings)

- **The four lower-severity findings F50 flagged but didn't fix**,
  closed on request:
  - **Re-adding without the notify flags silently turned previously-on
    alerts off, with no way to tell a request that wanted them off
    from one that just didn't mention them.** `WishlistAddIn.notify_on_restock`/
    `notify_on_discount` were plain `bool = False`, so an omitted flag
    and an explicit `false` were the same value by the time
    `add_to_wishlist` saw it. Fixed by making both `bool | None = None`
    — `None` now means "leave this flag as it is" (a brand-new save
    still defaults to off), and only a value actually sent overwrites
    it. `POST /wishlist` also always answered `201` even when it only
    updated an existing row's flags; the route no longer pins a fixed
    status code, so a genuine new save gets `201` and an update to an
    existing item gets `200`. `src/lib/api/wishlist.ts::addToWishlist`
    updated to match — it now omits a flag key entirely rather than
    coercing it to `false`, so a future caller that reuses it against
    an already-wishlisted item won't reset the shopper's alert
    preference; today's only caller (the heart-toggle stores) never
    hit this in practice, since they always remove-then-add rather
    than re-adding an existing item.
  - **`add_to_wishlist` was a plain check-then-insert, unsafe under
    real concurrency.** Two requests racing to wishlist the same
    never-before-saved variant could both pass the "does a row already
    exist" check and both attempt the insert; the loser hit the
    `(customer_id, variant_id)` unique constraint as a raw, unhandled
    `IntegrityError` -> 500 (Postgres-only — SQLite's single-writer
    test runs can't reproduce the interleaving). Fixed with the same
    `db.begin_nested()` SAVEPOINT pattern
    `payments/service.py::handle_webhook_event` already uses for its
    own replay guard: the losing insert's `IntegrityError` is caught
    without poisoning the outer transaction, and it falls back to the
    same upsert the "already existed" branch takes — the race resolves
    into the same state either request would reach running alone, not
    a crash. A new test simulates the exact interleaving by injecting
    a competing insert between the existence check and the real
    insert.
  - **No cap on wishlist size, and `list_wishlist` cost two extra
    queries per item.** Added a `_MAX_WISHLIST_ITEMS = 200` sanity cap
    at insert time (only blocks a genuinely *new* save — updating an
    existing item's flags is never blocked, even at a full wishlist),
    and rewrote `list_wishlist` to batch its variant/product lookups
    into two queries total instead of the old per-item N+1 (the
    per-item `wishlist_item_out` helper is kept for its one remaining
    caller, the `POST` response).
  - **Stock returned by a cancelled order never triggered a restock
    alert**, unlike a manual `adjust_stock`. `orders/service.py::_restock_cancelled_order`
    now runs the same 0 -> positive crossing check `adjust_stock`
    already does and calls `notify_restock_alerts` on it, so a shopper
    waiting on a variant that comes back via a cancellation hears
    about it the same way they would from a manual restock.
- **Verified live and via the test suite.** Re-ran the exploit for the
  silent-reset and status-code bugs against the real running API (a
  fresh save now 201s; re-saving without flags now 200s and keeps the
  alert on; an explicit `false` still turns it off) — all against
  self-created rows, cleaned up after, no real data touched. The
  concurrency fix, the size cap, and the cancelled-order alert are
  each covered by a dedicated test instead of a live check: the race
  isn't reliably reproducible on-demand against a single local
  Postgres instance, and the other two don't need a live server to
  prove.
- **6 new regression tests** across `test_wishlist.py` and
  `test_wishlist_router.py`. 447 backend tests all pass (441 + 6 new).
  `tsc --noEmit`, `eslint`, and a clean production build all pass.
  OpenAPI schema changed (`WishlistAddIn`'s two flags are now
  nullable; `POST /wishlist`'s documented success response is `200`)
  — `openapi.schema.json` and the generated `schema.d.ts` regenerated
  and committed alongside.

## Architecture notes (Phase F52 — Closing the wishlist pentest's last two findings)

- **The two findings F51 left open**, closed on request:
  - **`move_to_cart` deleted the wishlist entry even when nothing was
    actually moved.** `add_item`'s existing-line branch caps a cart
    line at the variant's real stock
    (`min(existing.quantity + quantity, max(stock_qty, existing.quantity))`)
    — if the cart already holds this variant at the full available
    stock, that's a silent no-op. `move_to_cart` deleted the wishlist
    row regardless, so the shopper lost their saved item and got
    nothing added to the cart in exchange. Fixed by comparing the
    cart line's quantity for this variant before and after the
    `add_item` call: no real increase now raises a 400
    ("Your cart already has all the available stock of this item")
    and leaves the wishlist entry alone; a partial add (capped below
    the requested quantity, but still real progress) still completes
    and removes the entry, same as before. An outright failure (a
    fully sold-out variant with no existing line) already raised
    inside `add_item` before reaching any of this, so that path was
    never actually broken. Verified live: filled a cart to a
    variant's full stock, wishlisted the same variant, attempted
    move-to-cart, got the 400, and confirmed the wishlist entry
    survived — self-created rows, cleaned up after.
  - **No suppression on repeat alerts, and a broker outage at send
    time turned an already-committed change into a 500.** Two
    separate gaps bundled under one finding:
    - *No suppression*: each 0 -> positive stock crossing or price
      decrease fired a fresh alert with zero de-duplication — a
      staff member toggling a price or stock value back and forth
      (testing, a correction) re-spammed every opted-in shopper on
      every single toggle. Fixed with a Redis TTL cooldown
      (`_claim_alert_cooldown`, atomic `SET key val NX EX`, same
      rate-limit idiom `customers/service.py`'s OTP/login throttling
      already uses) — 24 hours by default
      (`WISHLIST_ALERT_COOLDOWN_SECONDS`), independent per
      (customer, variant, alert kind), so a restock alert and a
      discount alert for the same variant don't share a cooldown
      slot. Deliberately a Redis key, not a DB column — this
      module's own docstring already explains why the schema has no
      "already notified" tracking. A misconfigured `0` (meant as
      "disable the cooldown") is guarded explicitly: Redis' `SET ...
      EX` rejects a non-positive expiry outright, so `0` now means
      "never suppress" instead of crashing every send.
    - *No failure isolation*: `send_whatsapp_template.delay(...)`
      publishes synchronously and can raise on a broker connection
      failure; that exception propagated straight up through
      `products/stock.py::adjust_stock` or
      `products/service.py::update_variant`, so a Redis/Celery
      outage turned an already-committed stock or price change into
      a raw 500 for the staff member who made it — the change had
      already saved, only the notification failed. Fixed by wrapping
      the send in `_send_wishlist_alert`, which logs and swallows a
      send failure instead of letting it escape — the same
      "API failure never blocks the primary action" principle
      `app/tasks/notification_tasks.py` already documents for
      WP07-T38, applied here to a staff action instead of a checkout
      one.
- **8 new regression tests.** The cooldown and failure-isolation
  fixes are covered by tests rather than a live check — a live
  broker outage would mean taking Redis down mid-session, and a live
  24-hour cooldown isn't practically provable on demand; both are
  exercised directly (a simulated `.delay()` failure that must not
  propagate; the cooldown key inspected/cleared directly to prove
  both the suppression and its expiry). 455 backend tests all pass
  (447 + 8 new). No OpenAPI/type changes — no route signature or
  response schema changed, only internal service logic and a new
  (unexposed) settings field.

## Architecture notes (Phase F53 — Returns module pentest: double-refund)

- **A seventh module pentested with the same methodology**: read
  `app/modules/returns/{models,schemas,service,router}.py` and
  `app/modules/reviews/{models,schemas,service,router}.py`
  adversarially, against self-created test-database rows — no live
  destructive/looped attacks. 13 findings; fixing the two HIGHs here,
  both of which move real money.
- **HIGH — a return request race let one item get refunded twice.**
  REV-2 ("at most one active return per order item") was only ever
  enforced in Python — `request_return`'s own select-then-insert
  check, with nothing in the database behind it. Proved live: two
  requests for the same item, submitted at once (a double-tap is
  enough), both pass the check and both insert; approving each one
  separately credited a shopper's wallet with the same ₹1000 item's
  refund *twice*. A later return request for that same item then
  crashed outright — `request_return`'s own existence check assumed
  at most one active row could ever exist, and a raw
  `MultipleResultsFound` isn't caught anywhere. Fixed at the actual
  source of truth: a partial unique index on `returns.order_item_id`
  (migration `c7e1a94f2b6d`) covering only the three "active"
  statuses (REQUESTED/APPROVED/REFUNDED) — REJECTED is deliberately
  excluded, so a rejected return doesn't block a genuine second
  attempt at the same item. `request_return` now wraps its insert in
  a `db.begin_nested()` SAVEPOINT (the same pattern
  `payments/service.py::handle_webhook_event`'s replay guard and
  `wishlist/service.py::add_to_wishlist`'s own insert-race fix
  already use) and turns the index's `IntegrityError` into the same
  clean 409 the non-racing check already gives; the existence check
  itself switched from `.scalar_one_or_none()` to `.first()` so
  historical bad data can't crash it either. **A first attempt at the
  index used `ReturnStatus`'s lowercase `.value`s
  (`'requested'`/`'approved'`/`'refunded'`) in its `WHERE` clause and
  silently created an index that matched zero rows** —
  `Enum(ReturnStatus, native_enum=False)` actually stores each
  member's `.name` (`'REQUESTED'`), not `.value` — caught only by
  inspecting a live row's stored value directly rather than assuming,
  before it ever shipped; the fix uses the uppercase names that
  actually land in the column.
- **HIGH — approving the same return twice could also double-refund.**
  `resolve_return` was a plain check-then-act with nothing
  serializing two concurrent approvals (a staff double-click, or two
  staff on the same moderation queue): both could read status
  REQUESTED, both send the refund, both mark it REFUNDED. Fixed by
  row-locking the return with `SELECT ... FOR UPDATE` before the
  status check — the same pattern
  `coupons/service.py::redeem_coupon` already uses to lock the coupon
  row before its own re-check — so a second concurrent approval
  blocks until the first transaction commits, then re-reads REFUNDED
  and hits the existing 409 instead of a second payout.
- **Verified live against the real Postgres database, migration
  applied.** Confirmed the partial index exists with the correct
  `WHERE` clause via `\d returns`; re-ran the exact exploit — a first
  return request, a duplicate through the service layer (409), a raw
  duplicate `INSERT` bypassing the Python check entirely
  (`IntegrityError` from the database itself), one approval (exactly
  one ₹1000 wallet credit), and a second approval attempt on the same
  now-REFUNDED return (409, wallet credits unchanged at one). All
  test rows created for the live check were deleted afterward, no
  real data touched.
- **3 new regression tests** in `test_returns.py`: the concurrent
  duplicate-request race (simulated by injecting a competing insert
  between the existence check and the real insert, the same
  interleaving technique used for the wishlist's own insert-race
  test), a rejected return correctly *not* blocking a new request for
  the same item, and the concurrent double-approval race (simulated
  by flipping the row's status mid-call, the outcome real Postgres
  row-locking would produce once the blocked second transaction's own
  re-read runs). 458 backend tests all pass (455 + 3 new).
- **Also found, not yet fixed** (11 more findings across returns and
  reviews, none moving money): a partially-refunded prepaid order's
  *second* item can't be refunded through the gateway at all (staff
  get pushed into store credit for money the shopper paid by card);
  a return's photo uploads before ownership/eligibility is checked,
  so a stranger's rejected attempt on someone else's order still
  leaves an orphaned file in that victim's folder, with no
  file-type/size cap either; an unbounded `return_window_days`
  crashes every return request with a raw 500; review photos accept
  any file of any size with no image-type check; a failed review
  photo upload leaves the shopper with an unremovable no-photo review
  and no way to retry; public reviews expose the customer's internal
  account ID and full name; a shopper can review an item they
  returned for a refund; review text accepts whitespace-only or
  multi-megabyte submissions; reviews of a withdrawn product stay
  public; and submitting the same review twice at once raises a raw
  500 instead of the intended 409 (the same unguarded race class as
  RT1, one module over).

## Architecture notes (Phase F54 — Closing the returns/reviews pentest's remaining findings)

- **All 10 remaining findings from F53's returns/reviews pentest**,
  closed on request.
- **RT3 — a partially-refunded prepaid order's second item couldn't be
  gateway-refunded.** `resolve_return`'s gateway path only ever
  accepted `PaymentStatus.PAID`; the first return on a multi-item
  order flips the payment to `PARTIALLY_REFUNDED`, so every return
  after that hit "no captured gateway payment to refund" and pushed
  staff into store credit for money paid by card/UPI. Fixed by
  accepting `PARTIALLY_REFUNDED` too — it's still a captured,
  refundable payment. Verified live: two items on one prepaid order,
  both refunded through the gateway, payment ends at `REFUNDED`.
- **RT4 — a return photo uploaded before any eligibility check, with
  no type/size validation.** Split `request_return`'s checks into a
  new checks-only `validate_return_eligibility` (returns the
  `OrderItem`, no writes) that the router now calls *before* touching
  the upload — an ineligible request (wrong owner, not delivered,
  window closed, duplicate) never reaches Cloudinary at all.
  `request_return` itself still re-validates before writing, the same
  "cheap re-check guards the race the pre-check can't close" reasoning
  as its own SAVEPOINT. The photo itself now goes through a new shared
  `core/media.py::read_and_validate_image_upload` (image-only,
  5MB cap — the same check `customers/router.py`'s avatar upload
  already had, just not shared) instead of an unchecked
  `await photo.read()`. Verified live: a stranger's request against
  someone else's order 404s with zero uploads made; a `.exe` renamed
  as a photo 400s.
- **RT5/RT7 — no bounds on `return_window_days` or a return's
  resolution note.** `return_window_days` set to 1_000_000_000
  overflowed Python's own `datetime` range and crashed every return
  request with a raw 500; a resolution note had no length cap at all.
  Fixed with Pydantic bounds (`return_window_days`: 1–365; `note`:
  2000 chars) plus, for the window, the same "belt and suspenders, not
  just the service layer" DB-level `CHECK` constraint
  (`store_settings`'s own `single_row` constraint already documents
  this reasoning) — migration `d4a8f1c3e9b2`.
- **RV1/RV2 — review photos had no validation, and a failed upload
  left the shopper permanently stuck.** Same shared image-upload
  helper as RT4 fixes the missing type/size check. Separately: the
  review row used to get created and committed *before* the photo
  upload, so a failed upload (Cloudinary down, a network blip) left a
  permanent, photo-less review with no way to retry — the duplicate
  check would 409 any second attempt. `submit_review` now takes
  `photo_url` directly rather than attaching it in a second write; the
  router validates eligibility, uploads the photo, *then* creates the
  review — a failed upload leaves nothing behind. Verified live and
  via a router-level test that a failed upload can be retried
  successfully afterward.
- **RV3 — public reviews leaked the customer's internal account ID
  and full name.** `ReviewOut.customer_id` is gone entirely — its one
  actual use (the admin moderation UI's per-review avatar colour) now
  hashes off the review's own `id` instead, which serves the identical
  purpose without ever needing the customer's ID on the wire.
  `_customer_display_name` now returns "Priya R." instead of "Priya
  Ramasamy" — first name plus last initial, the same compromise
  Flipkart/Myntra-style review sections already use. Verified live: a
  submitted review's response body has no `customer_id` key.
- **RV4 — a shopper could review an item they'd already returned for a
  refund.** `validate_review_eligibility` now blocks submission when a
  `REFUNDED` return exists for that order item — a merely
  `REQUESTED`/`APPROVED` (still-pending) return does *not* block it,
  so a shopper can still honestly review an item while an
  exchange/return is in flight.
- **RV5 — review text accepted whitespace-only or multi-megabyte
  submissions.** `ReviewCreateIn.review_text` gained `max_length=5000`
  and a validator that strips the text and rejects an empty result;
  the router's own raw `Form(...)` declaration (kept separate on
  purpose — see its own comment on why a hand-built Pydantic model's
  `ValidationError` isn't caught the way a declared parameter's is)
  got the matching `max_length` plus an explicit pre-check for the
  whitespace-only case a `Form()` constraint can't express.
- **RV6 — a withdrawn product's reviews stayed public.**
  `GET /products/{slug}/reviews` now 404s when `not product.is_active`,
  folded into the same "withdrawn = not found" shape the wishlist
  pentest's own W1 fix already established for this product elsewhere
  (PDP, PLP, wishlist). Verified live: the same product's reviews 200
  before withdrawal, 404 after.
- **RV7 — a concurrent duplicate review submission 500'd instead of
  409ing.** The same race class as RT1, one module over.
  `submit_review` now wraps its insert in a `db.begin_nested()`
  SAVEPOINT and turns the resulting `IntegrityError` into the intended
  409, same pattern as `request_return`'s own fix.
- **17 new regression tests** across `test_returns_router.py` (5),
  `test_reviews.py` (8), and `test_reviews_router.py` (4). 475 backend
  tests all pass (458 + 17). `tsc --noEmit`, `eslint`, and a clean
  production build all pass. OpenAPI schema changed
  (`ReviewOut.customer_id` removed; `max_length`/bounds added to
  `review_text`, `note`, and `return_window_days`) —
  `openapi.schema.json`/`schema.d.ts` regenerated, and the admin
  reviews page's avatar-colour hash switched from `review.customer_id`
  to `review.id` to match. Re-verified live against the real Postgres
  database with both migrations applied (the `CHECK` constraint and
  the partial unique index from F53): withdrawn-product-reviews 404,
  return-photo-before-check blocked with zero uploads, non-image photo
  rejected, and a submitted review's response carries no `customer_id`
  — all against self-created rows, cleaned up after, no real data
  touched.

## Architecture notes (Phase F55 — Staff module pentest: session revocation + login throttle)

- **An eighth module pentested with the same methodology**: read
  `app/modules/staff/{models,schemas,service,router}.py`,
  `app/api/deps.py`, and `app/core/security.py` adversarially — this
  is the module everything else's RBAC rests on, so getting it wrong
  is the highest-leverage finding in the whole app. Fixed the two
  HIGHs; re-verified both live against the real running API with
  self-created staff rows, cleaned up after.
- **HIGH — logging out never actually ended a staff session.**
  `staff/router.py`'s `/auth/logout` blacklists the access and refresh
  token's `jti`s (Redis, keyed by `jti`), and `refresh_staff_tokens`
  itself blacklists the refresh token it just consumed as part of its
  own rotation — but nothing anywhere ever *checked* that blacklist
  before honouring an incoming refresh token. The consequence was
  two-fold: (1) a logged-out session's refresh token kept minting
  fresh access/refresh pairs indefinitely — logout was cosmetic; (2) a
  refresh token replayed *after* its own legitimate rotation (a
  network log, a stale browser tab, a copy made before rotation) also
  kept working, defeating the entire point of single-use rotation.
  Fixed with one check — `is_blacklisted(decoded.jti)` — added to
  `refresh_staff_tokens` right after decoding, before anything else
  runs; same 401 shape as an invalid/expired token, so a revoked token
  isn't distinguishable from a garbage one. Proved live: logged in,
  logged out (sending the refresh token), replayed it — 401. Logged in
  again, refreshed once (succeeds), replayed the same now-rotated
  refresh token — 401.
- **HIGH — staff login (which protects the Owner account) had no
  throttle at all.** Customer email/password login already has a
  Redis-backed rate limit
  (`customers/service.py::_check_and_bump_login_rate_limit`, added in
  an earlier pentest pass); staff login was never given the same
  treatment, so unlimited password guesses were possible against any
  known staff phone or email — the only friction was bcrypt's own
  cost. Fixed by mirroring that exact function
  (`_check_and_bump_staff_login_rate_limit`) — same
  `LOGIN_MAX_ATTEMPTS_PER_WINDOW`/`LOGIN_RATE_LIMIT_WINDOW_SECONDS`
  settings (already audience-agnostic names), a separate Redis key
  prefix so a staff account's attempt budget is never shared with a
  customer's, and the same "a successful login clears the budget"
  behaviour so a legitimate staff member logging in from several
  devices doesn't get locked out. Covers both accepted login
  identifiers (phone and email), keyed by the identifier itself.
  Proved live: 6 wrong-password attempts against a real staff account
  — the 6th 429s before the password is even checked; the *correct*
  password submitted immediately after still 429s (the lockout isn't
  bypassable by finally getting it right).
- **Noted, not fixed** (seven lower-severity findings, flagged for a
  future pass): the last active Owner can demote or deactivate
  themselves with nothing stopping it, locking everyone out of admin
  short of a direct database edit; there's no way for a staff member
  to change their own password or for the Owner to reset someone
  else's; creating a staff member only checks for a duplicate phone,
  not email, so a duplicate email hits the database's own uniqueness
  constraint as a raw 500 (same for changing an existing member's
  email); `name`/`phone` have no length caps in the request schema,
  so a value too long for the column also raw-500s on Postgres; staff
  phone numbers aren't normalised the way customer phones are
  (`+91 98…` and `98…` count as different accounts); login timing
  leaks whether an identifier exists (an unknown one skips the
  password-hash comparison entirely); and staff logins (successful or
  failed) aren't written to the audit log, unlike staff creation and
  edits.
- **Verified clean, no bug found**: staff and customer tokens are
  signed with different secrets, so one can never be accepted where
  the other is expected (the actual RBAC-4 boundary, not just a claim
  check); every admin route explicitly names its allowed role(s) with
  no default-allow path; and a role change or deactivation takes
  effect on the very next request, since every check re-reads the
  staff row from the database rather than trusting a cached token
  claim.
- **7 new regression tests** in the new `test_staff_security.py`
  (mirroring `test_customers_security.py`'s own structure for the
  earlier customer login-throttle fix): logout-then-replay, rotate-
  then-replay, a normal not-yet-used refresh token still working
  (guards against an over-eager fix), the 429 threshold, per-identifier
  isolation, the budget resetting on success, and the throttle
  covering the email identifier as well as phone. 482 backend tests
  all pass (475 + 7 new). No OpenAPI/type changes — no route
  signature or response schema changed, only internal service logic.

## Architecture notes (Phase F56 — Closing the staff pentest's remaining findings)

- **All seven findings F55 left open**, closed on request.
- **MEDIUM — the last active Owner could lock everyone out.** Nothing
  stopped an Owner demoting or deactivating themselves — or another
  Owner doing the same to the last other Owner — leaving the store
  with no one able to manage staff/settings short of a direct
  database edit. Fixed with `_would_remove_the_last_active_owner`:
  before any update that would take a staff row out of the
  active-Owner set (role changed away from `OWNER`, or deactivated),
  it counts *other* active Owners and blocks the change at 400 if
  there are none. Deliberately not "you can never touch your own
  row" — a second Owner makes the first's self-demotion safe, and the
  guard only fires on the specific row that would leave the count at
  zero. Verified by 5 new tests (both directions, self and
  other-Owner, plus the case where a second Owner makes it safe) —
  not live: the real dev database already has nine active Owner rows
  from earlier phases, so there's no safe way to construct a genuine
  "last Owner" scenario against it without touching real accounts.
- **MEDIUM — no way to change a staff password.** Added
  `POST /staff/me/password` (self-service, requires the current
  password) and `POST /staff/{id}/password/reset` (Owner-only, no
  proof of the old one needed — for a leaked-credential report or
  onboarding). Neither writes password material into the audit row,
  only that a reset happened and by whom. Verified live: reset a
  target's password as Owner, logged in with it; the target then
  changed it again themselves and logged in with the new one.
- **LOW — duplicate email, over-length fields, and unnormalised
  phones all raw-500'd instead of a clean error.** `create_staff` only
  ever checked for a duplicate *phone*; a duplicate email hit the
  column's own unique constraint as a raw `IntegrityError`. Fixed by
  checking email too (on both create and update), wrapped in the same
  `db.begin_nested()` SAVEPOINT pattern used throughout this pentest
  series for the race the check-then-insert can't close on its own.
  `name`/`phone`/`email` gained `max_length` bounds matching their
  actual column widths (a value too long for the column was the exact
  same class of raw-500 the wishlist and returns pentests already
  fixed elsewhere). Phone now runs through
  `customers/service.py::normalize_phone` — reused directly, not
  reimplemented — so "+91 9000000501" and "9000000501" are recognised
  as the same staff member instead of silently creating two. Verified
  live: a duplicate email 409s cleanly; an over-length name 422s; the
  same real number in two different formats is caught as a duplicate
  on the second create.
- **LOW — login timing leaked whether an identifier exists.**
  `verify_password` (a deliberately slow bcrypt comparison) only ever
  ran when a matching `Staff` row was found, so an unknown identifier
  returned measurably faster than a known one with a wrong password —
  enough to enumerate real staff phones/emails with no password
  needed at all. Fixed by running `verify_password` against a
  pre-computed dummy hash even when no row matches, closing the gap
  without ever touching real credential data. Verified by a test that
  spies on `verify_password` to confirm it actually runs for an
  unknown identifier (wall-clock timing isn't reliably assertable in
  a unit test); the functional path (still a clean 401, no crash) was
  also checked live.
- **LOW — staff logins weren't audit-logged.** Successful and failed
  (wrong-password, against a real account) logins now write
  `staff.login_success`/`staff.login_failed` audit rows, alongside
  the existing `staff.create`/`staff.update` ones. A rejection because
  the account is deactivated isn't logged — that's an existing
  permission gate working as intended, not a credential guess worth a
  security record. Verified live: one row each for a successful login
  and a wrong-password attempt against the same account.
- **16 new regression tests** in `test_staff_security.py` (23 total in
  the file now, up from 7). 498 backend tests all pass (482 + 16).
  `tsc --noEmit`, `eslint`, and a clean production build all pass.
  OpenAPI schema changed (two new endpoints; `max_length` added to
  `StaffCreateRequest`/`StaffUpdateRequest`) —
  `openapi.schema.json`/`schema.d.ts` regenerated; no frontend UI
  added for the new password endpoints (out of scope for this pass —
  the API is usable directly in the meantime). Re-verified live
  against the real running API with self-created staff rows, cleaned
  up after; the last-Owner guard is covered by tests only, for the
  reason given above.

## Architecture notes (Phase F57 — Wallet module pentest: concurrency fix)

- **Wallet pentested**: seven findings (W1–W7). Two fixed on request as
  the priority pair; the other five (amount/reason bounds, staff-ID
  leak to customers in `WalletLedgerOut`, deletion-request wallet
  handling, statement pagination) flagged for a later round.
- **HIGH — `post_wallet_entry` was a plain read-check-write with no
  lock.** `customers.wallet_balance` is a denormalised cache the
  module's own docstring says "can never drift from the sum of its
  ledger entries" — but the function that's the *sole* place it's
  mutated read the customer with a plain `db.get()`, no lock. Two
  overlapping adjustments for the same customer (two debits racing the
  same "enough balance?" check, or two credits each computing their
  new total from the same stale read) could overdraw the wallet or
  silently lose one side's credit. Fixed the same way
  `returns/service.py::resolve_return` locks the `Return` row before
  its own re-check: `select(Customer)...with_for_update()`.
- **A second bug surfaced only by testing live against real
  Postgres, not by the fix itself or the SQLite test suite**: the
  lock alone wasn't enough. `wallet/router.py`'s `admin_adjust_wallet`
  already loads the same `Customer` (unlocked, via
  `get_customer_or_404`) *before* calling `post_wallet_entry` — so by
  the time the locked `SELECT` ran, the row was already sitting in the
  session's identity map, loaded but not expired. SQLAlchemy's default
  behaviour is to hand back that already-cached object as-is once the
  lock clears, rather than overwrite it with the row the lock's own
  `SELECT` just read — silently reintroducing the exact stale-balance
  race the lock exists to close. A first live test (two real HTTP
  requests, two real threads, two real Postgres connections, racing a
  60 debit each against a 100 balance) proved it: both succeeded,
  landing at 40 instead of one being correctly rejected. Fixed by
  adding `.execution_options(populate_existing=True)` to the locked
  `SELECT`, forcing it to refresh the cached object's attributes from
  the row it just (re-)read. Re-ran the same live two-connection race
  after the fix: exactly one debit succeeded (400/200), final balance
  40, one ledger entry — correct.
- SQLite's single-writer model can't reproduce either race live (the
  same limitation established in the returns/wishlist/staff pentest
  rounds), so both are covered by monkeypatch/second-session injection
  tests instead: one pins the fix at the query level (the customer
  lookup must carry `FOR UPDATE`), one simulates a concurrent debit
  committing between the lock-acquire and the balance check via a
  second real session on the same test engine (mirroring
  `test_returns.py`'s own concurrent-approval tests), and one
  specifically reproduces the identity-map staleness bug — a real
  second session commits a change after this call's own unlocked
  pre-load, and the locked re-read must still see it.
- **3 new regression tests** in `test_wallet.py` (9 total in the file
  now, up from 6); confirmed each one actually fails without its
  corresponding fix (temporarily reverted both the lock and
  `populate_existing()` in turn and re-ran) before restoring. 501
  backend tests all pass. No schema/model change, so no migration and
  no OpenAPI/type-generation step this round. Re-verified live against
  the real running API with self-created customer/staff rows (real
  threads, real concurrent HTTP requests, real Postgres row lock),
  cleaned up after (customer, wallet ledger, and audit log rows all
  deleted; confirmed zero stray rows).
- **W2 (no wallet-redemption path at checkout) remains open** — it's a
  new checkout feature, not a patch, so it needs a design decision
  (which order types, partial vs. full redemption, coupon interaction)
  before it's built, not assumed.

## Architecture notes (Phase F58 — Wallet redemption at checkout)

- **Closes W2**, on request, after confirming the design: both prepaid
  and COD orders can redeem wallet balance; the shopper chooses a
  partial amount (not forced to max it out); it combines with a
  coupon on the same order; and an order the wallet covers in full
  skips the payment step entirely — no gateway charge, no COD
  collection, whichever `delivery_method` was chosen.
- **`orders/service.py::place_order`** now clamps the requested
  `wallet_amount` to the order total and debits it through
  `wallet/service.py::post_wallet_entry` — the same single mutation
  point every other wallet change already goes through — inside the
  order's existing single transaction, right alongside the coupon
  redemption it already had. A request for more than the real balance
  fails the whole placement atomically (400, nothing committed), the
  same way a coupon that went stale between quote and placement
  already did, rather than silently applying less than asked.
- **A new column, `orders.wallet_amount_used`**, snapshots how much
  was redeemed, kept deliberately separate from `discount` (the
  coupon's own share) since `order.total` stays the full pre-wallet
  order value — what a gateway or courier actually collects is
  `total - wallet_amount_used`, computed fresh wherever it matters
  (`payments/service.py::create_payment_order`'s own amount
  cross-check, `logistics/service.py::expected_collection_amount`'s
  COD-collection figure) rather than trusted from a single cached
  number.
- **Full coverage skips payment for either delivery method**: when
  wallet balance covers the whole order, `place_order` marks the
  `Payment` row `PAID` with `amount` 0 and transitions straight to
  `CONFIRMED` — the same immediate-confirm path plain COD already
  had, now shared by a "prepaid" order with nothing left to charge
  and a COD order with nothing left to collect (no `CODRemittance`
  row is created for either). Partial coverage instead reduces what's
  actually asked for: a prepaid order's gateway charge, a COD order's
  on-delivery collection, or — a case unique to this round — a
  COD_TOKEN_ADVANCE order's advance itself, capped at whatever's left
  payable so it's never asked to advance more than the order still
  owes.
- **`wallet_ledger.created_by_staff_id` is now nullable** (new
  migration): every wallet entry before this feature was
  staff-attributable, but a customer redeeming their own balance at
  checkout has no staff behind it — `post_wallet_entry`'s `staff_id`
  parameter is `None` for this call site, the same "NULL means
  system- or self-service-triggered" convention
  `order_status_log.changed_by_staff_id` already uses.
  `WalletLedgerOut.created_by_staff_id` (surfaced on a customer's own
  `GET /wallet`) updated to match.
- **A genuine bug, not just an untested path, caught only by testing
  live against real Postgres**: the very first live run of a fully
  wallet-covered order landed on the correct numbers by coincidence of
  how the test was shaped, but a follow-up check with a partial
  redemption on a COD order surfaced that the real dev database
  already had `cod_token_advance_enabled` on from an earlier round —
  exercising a branch (the advance amount itself needing to shrink to
  match a reduced payable total) the unit test suite's fresh-database
  defaults never would have hit. Fixed by capping the advance at
  `min(cod_token_advance_amount, payable_total)`, covered by a new
  regression test that explicitly enables the setting rather than
  relying on incidental defaults.
- **Checkout quote preview** (`POST /cart/checkout/quote`) gained
  matching fields — `wallet_balance`, `wallet_amount_applied`,
  `payable_total` — computed with the same clamp-and-never-trust
  posture the rest of the quote already uses; a guest with no matching
  phone (or none given) sees balance 0, never an error. Frontend:
  `checkout/page.tsx` gained a wallet redemption block (shown only
  when balance > 0) with an amount input and an "Apply" button that
  re-quotes, an updated order summary showing what's redeemed vs. what's
  actually payable, and gating on `initiatePayment` so Razorpay is
  never opened once a quote or placed order shows nothing left to pay.
  The amount actually sent at placement is the last quote's own
  server-clamped figure, not the raw text input, so there's no gap
  between what's previewed and what's charged.
- **11 new regression tests** across `test_orders.py` (8, covering
  partial/full/clamped/insufficient-balance/coupon-combination/
  token-advance-reduction), `test_checkout.py` (3, the quote preview),
  and `test_orders_router.py` (1, full HTTP round-trip including the
  post-order `/payments/create-order` 409 and the wallet balance
  actually landing at the right number). 513 backend tests all pass
  (501 + 12, net of one router test folded in with the others' count).
  `tsc --noEmit`, `eslint`, and a clean production build all pass.
  Migration applied and verified against the real Postgres schema
  (`\d orders`, `\d wallet_ledger`). OpenAPI schema and `schema.d.ts`
  regenerated (surgical patch — only the five touched schemas). Full
  round re-verified live end-to-end against the real running API: the
  checkout quote's clamping, a fully-wallet-covered prepaid order
  (confirmed immediately, no gateway call, `create-order` correctly
  409s afterward), and a partially-covered COD_TOKEN_ADVANCE order
  (reduced advance, reduced `expected_collection_amount`) — plus a
  real-browser check (Playwright, screenshots) of the checkout page
  itself for both the partial-redemption and full-coverage paths, the
  latter confirming Razorpay is never invoked. All self-created rows
  cleaned up after; zero stray rows confirmed.

## Architecture notes (Phase F59 — Compliance module: C1–C8 fixes)

- **Eight findings from an external pentest report (C1–C8), fixed on
  request** — the compliance module (DPDP export/deletion requests,
  Module 5.4) had not been pentested in this session before now.
- **C1 (HIGH) — deletion raw-500'd for any customer with an order.**
  `anonymize_customer` unconditionally deleted every address row, but
  `orders.address_id` is NOT NULL with no cascade — deleting an
  address an order still points to hit that foreign key, and the
  whole request stayed PENDING with the account still active. Fixed
  by only deleting addresses no order references; a referenced
  address is redacted in place instead (its free-text fields blanked,
  `city`/`state`/`pincode` left — needed for the retained order's own
  tax/GST jurisdiction, same reasoning already applied to the order
  itself).
- **C2 (Medium) — concurrent submissions bypassed the "one pending
  request per type" rule**, the same select-then-insert race this
  session's pentest series has found and fixed in returns/wishlist/
  staff/data-requests-adjacent modules before: two double-tapped
  submissions both passed the check and both inserted, and a third
  request afterward crashed outright. Fixed with a new partial unique
  index (`uq_data_requests_pending_per_customer_type`, migration
  applied) plus a SAVEPOINT catching the resulting `IntegrityError`
  into a clean 409 — the same pattern, not a new one. Regression-
  tested with a genuinely separate database session (same technique
  as the wallet round's own identity-map test): a same-session
  injection can't actually isolate this fix from the pre-existing
  Python-level check, so it wouldn't have proven the constraint or the
  SAVEPOINT were doing anything.
- **C3 (Medium) — a concurrent reject and anonymize on the same
  request could both land**, proved live: a request left the account
  anonymised while its own status still read "Rejected." Fixed by
  row-locking the `DataRequest` before any of reject/export/anonymize
  act on it (`with_for_update()` + `execution_options(populate_existing=True)`
  — the second part matters here for the exact reason the wallet
  round's own live-Postgres run found it matters: nothing else
  pre-loads this row unlocked before these callers run today, but
  omitting it would silently reintroduce the same race the lock
  exists to close for any future caller that does).
- **C4 (Medium) — anonymization left two identifying things behind**:
  the account's avatar photo, and the *original* email/phone on this
  customer's own notification send logs (`EmailLog.to_email`,
  `WhatsAppLog.phone` snapshot their own contact info independently
  of the customer row). Fixed by clearing `avatar_url` and redacting
  (not deleting — the send itself is a legitimate audit record, same
  "retain but scrub" reasoning as orders/returns/reviews) the
  contact value on every log row tied to the customer.
- **C5 (Medium) — a lost/interrupted download after the first
  successful export had no way back** — every retry 409'd once
  completed. Fixed: a `COMPLETED` export request is now
  re-downloadable (rebuilds the export fresh from current data,
  without re-running the completion transition a second time);
  `REJECTED` still correctly refuses. Admin UI gained a "Re-download
  export" button for a completed export request (previously the
  export button only ever showed while pending).
- **C6 (Medium) — exports omitted data the customer had actually
  stored**: their avatar, and their wishlist notify-on-restock/
  discount opt-ins. Both added to `build_customer_export`.
- **C7 (Low) — rejection reasons had no real validation** — a
  whitespace-only reason passed `min_length=1`, and nothing capped
  length (a 100,000-character reason was accepted outright). Fixed
  with the same `max_length` + strip-and-reject-whitespace-only
  validator pattern already used for `ReviewCreateIn.review_text`.
- **C8 (Low) — a customer had no way to see why their own request was
  rejected**, despite the API already returning `resolution_note` on
  their own `GET /data-requests` — the account page just never
  rendered it. Fixed with one line on the data-request page.
- **20 new backend regression tests** (14 service-level, 6 HTTP-level)
  across `test_compliance.py`/`test_compliance_router.py`; each
  confirmed to actually fail without its corresponding fix (reverted
  and re-ran every one) before restoring. 526 backend tests all pass
  (513 + 13, net of the C2/C3 tests sharing infrastructure with
  existing ones). `tsc --noEmit`, `eslint`, and a clean production
  build all pass. Migration applied and verified against the real
  Postgres schema (`\d data_requests`). OpenAPI schema/`schema.d.ts`
  regenerated (one touched schema — `RejectDataRequestIn`'s new
  `max_length`; not visible in the generated TS types, since
  JSON-Schema length constraints aren't representable there, but
  kept in sync regardless). Re-verified live end-to-end against the
  real running API with self-created customer/staff/order/address
  rows — including a genuine two-request race for C2 fired via real
  concurrent HTTP requests over real threads, not simulated — all
  cleaned up after, zero stray rows confirmed.

## Architecture notes (Phase F60 — Notifications module pentest: N1–N8 fixes)

- **Eight findings from an external pentest report (N1–N8), fixed on
  request** — the WhatsApp/email/marketing/abandoned-cart notification
  path (Modules 4.5, 4.6, WP20, WP21) had not been pentested in this
  session before now.
- **N1 (HIGH) — SMTP TLS verified nothing.** `SMTPEmailSender.send()`
  called `server.starttls()` with no `context=` argument; smtplib's own
  default in that case is `ssl._create_stdlib_context()`, not
  `ssl.create_default_context()` — the stdlib context disables both
  certificate and hostname verification. Anyone on the network path to
  the mail server could present any certificate at all, even a
  self-signed one for an unrelated host, and this happily handed over
  SMTP credentials and email bodies over what looked like TLS but
  authenticated nothing. Fixed by passing an explicit
  `ssl.create_default_context()` — the same context `httpx`/`requests`
  already use by default elsewhere in this codebase.
- **N2 (Medium) — a WhatsApp network failure escaped the retry path
  entirely.** `MetaWhatsAppClient.send_template_message()` only checked
  `response.status_code >= 400`; a connection-level failure (timeout,
  DNS failure, refused connection — anything short of an actual HTTP
  response) raised a raw `httpx` exception straight past
  `whatsapp/service.py`'s own `except WhatsAppSendError` and the Celery
  task's identical handler, so `self.retry()` never ran — the message
  stayed logged QUEUED, not FAILED, not retried, just silently
  abandoned. Fixed by wrapping the `httpx.post()` call in
  `except httpx.HTTPError`, routing every network failure mode through
  the same FAILED-and-retry path a bad response already takes.
- **N3 (Medium) — a notification-queue failure could 500 an
  already-committed order change.** `notify_order_status()` called
  `.delay()` — a synchronous call to the broker, not fire-and-forget —
  with nothing guarding it: a broker failure (Redis down, a network
  blip) raised straight out of a function always called *after* the
  order's own status change had already committed, surfacing as a 500
  to whoever triggered it. Retrying then hit the order's own state
  machine on an already-transitioned order and got a 409 instead — and
  since the WhatsApp `.delay()` always ran first, its failure meant the
  email backup right below it never even got a chance to queue. Fixed:
  each queue attempt (WhatsApp, email) is now independently wrapped in
  its own `try/except Exception: logger.exception(...)`, so a failure
  to queue one channel is logged and never blocks the other, and
  neither can ever propagate back to a caller for whom the order
  change is already durable.
- **N4 (Medium) — task redelivery sent duplicate notifications.**
  Celery's own at-least-once delivery guarantee (a worker crash after a
  send succeeds but before the broker gets the ack redelivers the exact
  same task, same task id) had nothing in `whatsapp_logs`/`email_logs`
  to catch it — dispatch had no dedup check at all. Fixed with a new
  nullable, indexed `celery_task_id` column on both log tables
  (migration applied), set from the bound task's own `self.request.id`.
  `whatsapp/service.py::send_template` and
  `notifications/service.py::send_email` now check for an existing row
  with the same `celery_task_id` already marked SENT before sending
  again; a QUEUED row from a prior attempt that never reached SENT
  (crashed before calling the client) is correctly retried, not
  skipped.
- **N5 (Medium) — an unverified phone number could be subscribed to
  reminders and broadcasts.** Registration by email/password takes an
  arbitrary phone number with no OTP step (only `POST /auth/otp/verify`
  proves ownership, setting `Customer.phone_verified_at`); neither the
  abandoned-cart reminder scan nor the broadcast target-customer query
  checked it, so a stranger's real WhatsApp number could end up
  receiving reminders and opted-in broadcasts once *any* account had
  it. Fixed by adding the same `phone_verified_at is not None` gate
  `wishlist/service.py::notify_restock_alerts` already uses, to both
  `cart/service.py::send_abandoned_cart_reminders` and
  `marketing/service.py::_target_customers`.
- **N6 (Medium) — a broadcast could get permanently stuck at
  SCHEDULED with nothing left to send it.** `dispatch_broadcast()`
  queued the Celery send before its own SCHEDULED status change had
  committed; a fast worker could see the row still DRAFT (the
  function's own `flush()` isn't visible outside that transaction) and
  treat "not SCHEDULED" as an already-handled no-op, exiting
  immediately. The broadcast then committed to SCHEDULED moments
  later, but with nothing left to run it — and a redispatch attempt
  409s, since it's no longer DRAFT. Fixed by splitting the function:
  `dispatch_broadcast()` now only flips the status and never touches
  Celery at all; a new `queue_broadcast_send()` does the actual
  `.delay()`/`.apply_async()` call, and the caller
  (`marketing/router.py`) invokes it only after its own `db.commit()`
  is durable. Caught a self-introduced ordering bug while writing the
  regression test for this: refreshing the broadcast *before* queuing
  showed the stale pre-send SCHEDULED status instead of the real
  post-send state in eager/test mode — fixed by refreshing *after*
  queuing instead, which is correct in both eager/test mode (shows the
  real outcome) and production/async mode (still correctly shows
  SCHEDULED, since the worker genuinely hasn't run yet at response
  time).
- **N7 (Medium) — a broadcast ignored consent withdrawn mid-delivery.**
  A large campaign's send loop can span many batches and
  `BATCH_DELAY_SECONDS` pauses; a recipient who withdrew consent after
  being selected into the target list but before their own turn in the
  loop still received the message, since nothing re-checked consent at
  send time. Fixed with an explicit `db.refresh(customer)` plus a
  `marketing_consent`/`is_active` re-check immediately before each
  send — a real forced read, not a reliance on SQLAlchemy's incidental
  expire-on-commit behaviour between batches as an implicit, unaudited
  consent check.
- **N8 (Medium) — a queued message could still send after account
  deletion.** A queued cart reminder or broadcast send used the phone
  number/email baked into the Celery task's own arguments at queue
  time, even after the account had since been anonymised/deactivated
  (DPDP deletion, Module 5.4, Phase F59) between queue time and the
  worker actually running — nothing re-checked account status at send
  time. Fixed: `whatsapp/service.py::send_template` and
  `notifications/service.py::send_email` now re-derive the destination
  from the customer's *current* row when a `customer_id` is given — an
  inactive/deleted account gets no send at all regardless of what was
  queued, and an active customer's possibly-since-changed contact
  info is what actually gets used, not the caller's stale copy.
- **New `celery_task_id` column (N4)** on `whatsapp_logs` and
  `email_logs` (migration `723b73d94310`, nullable + indexed on both)
  is the only schema change this round; nothing here is exposed
  through any router's `response_model`, so no OpenAPI/`schema.d.ts`
  regeneration was needed.
- **26 new backend regression tests** across `test_notifications.py`,
  `test_whatsapp.py`, `test_order_notifications.py`,
  `test_cart_abandonment.py`, and `test_marketing.py`/
  `test_marketing_router.py`; every one of the eight fixes was
  individually reverted and confirmed to reproduce its exact reported
  symptom (a raw exception escaping instead of a wrapped one, a second
  send instead of a skip, a stale contact instead of the current one,
  a stuck SCHEDULED broadcast, a consent-withdrawn recipient still
  receiving a message) before being restored. 543 backend tests all
  pass. Migration applied and verified against the real Postgres
  schema (`\d whatsapp_logs`, `\d email_logs`). No frontend changes —
  confirmed via grep that no page or generated type references either
  log table. Verified live end-to-end against the real running API and
  real Postgres database: real dedup across two live calls with the
  same `celery_task_id` (one row persisted, not two), a real inactive-
  customer skip, a real stale-vs-current phone re-derivation, the real
  `dispatch_broadcast`/`queue_broadcast_send` split (no Celery call
  until after commit), a real broker-down `notify_order_status` that
  never raised, a real network call to the Meta Graph API wrapped as
  `WhatsAppSendError` instead of a raw exception, and the real SMTP TLS
  context verifying certs and hostname — all self-created rows cleaned
  up, zero left behind (including one stray row found left over from
  an earlier round's live-verification pass, cleaned up in the same
  pass).

## Architecture notes (Phase F61 — Settings/orders/payments pentest: nine findings fixed)

- **Nine findings from a local pentest run, fixed on request** — store
  settings, pincode serviceability, COD eligibility, and the payment
  amount anti-drift check (Modules 2.6, 2.7/3.2, 4.3, WP06-T32). Settings
  changes remain Owner-only; no permission bypass was found or is
  claimed here.
- **N1 (Medium) — pincode-specific COD limits were ignored.**
  `orders/service.py::_check_cod_eligibility` only ever enforced the
  store-wide `cod_max_order_value`; a pincode's own, tighter
  `cod_max_order_value_override` was never read at checkout at all, so a
  ₹1,050 COD order sailed through on a pincode configured with a ₹100
  local cap. Fixed in two parts: `ServiceabilityCheckOut` (returned by
  `check_serviceability`) now carries the override, and the eligibility
  check uses it as the effective cap whenever it's set, falling back to
  the store-wide value only when it isn't — the override wins in both
  directions, not just as an extra restriction on top.
- **N2 (Medium) — changing the COD advance setting retroactively
  blocked existing orders.** `payments/service.py::create_payment_order`
  recomputed its anti-drift check from the *current*
  `cod_token_advance_amount` setting rather than what was actually
  frozen onto the order's own Payment row at placement — an order placed
  with a ₹50 advance got a 409 on payment the moment the owner changed
  the setting to ₹100, even though nothing about what that specific
  order owed had changed. Fixed: for a COD_TOKEN_ADVANCE payment, the
  check now only enforces that `payment.amount` is positive and never
  exceeds the order's own payable total — the real invariant this check
  exists for — rather than pinning a historical payment to a setting
  that was never meant to be static.
- **N3/N4 (Medium) — negative tax rate / negative COD advance amount
  accepted.** Neither `default_tax_rate_percent` nor
  `cod_token_advance_amount` had a lower bound: -50% tax *reduced* an
  order's total instead of rejecting the configuration, and a -50
  advance reached `min(cod_token_advance_amount, payable_total)`
  unclamped in `place_order`, creating a negative-amount Payment row and
  passing negative paise to the gateway. Fixed at both layers (same
  "belt and suspenders" reasoning as the existing `return_window_days`
  bound): Pydantic `Field(ge=0, le=99.99)` / `Field(gt=0)` in
  `StoreSettingsUpdateIn`, plus two new DB-level `CHECK` constraints
  (migration applied) — the tax rate's upper bound is capped just under
  100 rather than at it, since the column is `Numeric(4, 2)`, which
  can't store a value that rounds to 100.00 in the first place.
- **N5 (Medium) — a settings or pincode change could persist without
  its audit record.** `update_settings`/`create_pincode`/
  `update_pincode` each committed on their own, before the router's own
  `record_audit` call; a simulated audit-logging failure returned a 500
  but left the mutation durably saved with no audit trail for it at
  all. Fixed by having each service function `db.flush()` instead of
  `db.commit()` — the router already paired the mutation with its
  `record_audit` write in one `db.commit()` (the RBAC-3 pattern this
  codebase already uses everywhere else), it just didn't get the chance
  to, since the service layer had already committed first.
- **N6 (Medium) — a saved cancellation cutoff could be silently
  ignored.** `cancellation_cutoff_status` accepted `returned`,
  `cancelled`, and outright invalid strings, but
  `orders/service.py::self_service_cancel`'s own `_FORWARD_SEQUENCE`
  (the sequence a cancellation cutoff is measured against) doesn't
  include CANCELLED/RETURNED at all — any of these silently fell back
  to the default "packed" cutoff at cancellation time, so the owner's
  actually-saved setting was quietly ignored, not applied. Fixed with a
  schema-level validator restricting the field to the six real
  forward-sequence values; the service-layer fallback stays in place as
  defense-in-depth for any row saved before this fix.
- **N7 (Low) — null for a required field crashed settings updates.**
  Sending JSON `null` for `business_name`, `home_state`, or
  `return_window_days` returned a raw 500: these back NOT NULL columns,
  and `exclude_unset=True` (the partial-update mechanism) only drops an
  *omitted* field — an explicit null still reached `setattr()` and then
  a raw, uncaught `IntegrityError`. Fixed with a `field_validator` that
  rejects an explicit null for every NOT NULL-backed field while still
  allowing the field to be omitted entirely.
- **N8 (Low) — invalid pincodes and delivery estimates were accepted.**
  `"ABCDEF"` (six characters, so it passed the length-only check) was
  saved and then publicly reported serviceable; a delivery estimate of
  `-365` days was accepted outright. Fixed with a digits-only validator
  on `pincode` and a `[0, 365]` bound on `standard_delivery_days`,
  mirroring `return_window_days`'s own real-world ceiling.
- **N9 (Low) — concurrent duplicate pincode creation crashed instead of
  a clean 409.** `create_pincode`'s existence pre-check is a fast-path
  UX nicety, not the real guarantee: two simultaneous submissions for
  the same pincode both pass it (a plain SELECT-then-INSERT race) and
  both attempt the insert — the loser hit the column's own DB-level
  UNIQUE constraint as a raw, uncaught `IntegrityError`. Fixed with a
  SAVEPOINT (`db.begin_nested()`) around the insert, catching the
  collision into a clean 409 — the same pattern this session's
  compliance-module round (C2) already established for an identical
  race elsewhere.
- **New `default_tax_rate_percent_non_negative` and
  `cod_token_advance_amount_positive` CHECK constraints** on
  `store_settings` (migration `e2a5c8f14d7b`) are the only schema
  change this round. `ServiceabilityCheckOut` gained a new
  `cod_max_order_value_override` field (N1) — the only OpenAPI-visible
  change; `openapi.schema.json`/`schema.d.ts` regenerated. No other
  frontend changes: the pincode override field already had a full admin
  UI (built in an earlier phase) — this round only made the backend
  actually enforce the value that UI was already collecting.
  `tsc --noEmit`, `eslint`, and a clean production build all pass.
- **26 new backend regression tests** across `test_settings.py`,
  `test_orders.py`, and `test_payments.py`; every one of the nine fixes
  was individually reverted and confirmed to reproduce its exact
  reported symptom (a silently-ignored pincode cap, a false 409 on an
  existing order, an accepted negative rate, a settings change
  surviving a simulated audit failure, a raw `IntegrityError` from a
  concurrent pincode race) before being restored. One test-only fix
  along the way: the SAVEPOINT-based N9 regression test surfaced a
  genuine pysqlite driver quirk (a released SAVEPOINT staying durable
  across a later rollback, SQLite-only — Postgres has no such issue),
  isolated to that one test's own local engine rather than widened onto
  the shared test fixture, which would have changed transaction timing
  broadly enough to break unrelated tests. 565 backend tests all pass.
  Migration applied and verified against the real Postgres schema
  (`\d store_settings`). Verified live end-to-end against the real
  running API and database — including a real two-request race for N9
  fired over real threads, a real order blocked by a pincode-specific
  cap, and a real advance-amount setting change that no longer 409'd an
  existing order — all self-created rows cleaned up, zero left behind.

## Architecture notes (Phase F62 — Analytics module pentest: nine findings fixed)

- **Nine findings from an adversarial pentest pass, fixed on request** —
  the storefront analytics module (F20: visit/conversion tracking behind
  the admin dashboard's Shop Visitor and conversion-rate KPIs).
- **Medium — the per-visitor rate limit was trivially bypassed.**
  `visitor_id` on `POST /analytics/visit` and `/analytics/order-placed`
  is entirely caller-supplied; the only abuse guard was a 20-events/hour
  cap keyed on it, so rotating the id on every request (free for a
  scripted attacker, something the real frontend never does) bypassed
  the cap completely. Fixed with a second, coarser limit keyed on the
  request's own IP (100/hour — generous enough that a real shared IP,
  an office or campus NAT, isn't falsely blocked).
- **Medium — `order-placed` recorded a "conversion" with no real order
  behind it.** The endpoint took the caller's word for it that a sale
  happened — no order id, no validation at all — so an unlimited number
  of fabricated conversions could be POSTed, pushing the dashboard's
  conversion rate past 100%. Fixed: `OrderEventIn` now requires a real
  `order_id`, validated server-side (`analytics/service.py::
  record_order_placed`) against the real `orders` table — a forged
  conversion now costs an attacker a fake order in the same database the
  store owner already watches, not a free POST. A new partial unique
  index on `AnalyticsEvent.order_id` (migration applied) makes it
  idempotent too: replaying the same real order id is a clean 409, not
  another counted conversion.
- **Medium — a COD-token-advance order counted as a sale before anyone
  paid** (and, digging into why: the storefront checkout page never let
  a shopper pay one at all). `orders/service.py::place_order` requires
  a real gateway payment for the advance on a `cod_token_advance` order,
  exactly like `prepaid_full` — but checkout/page.tsx's own
  "does this need Razorpay?" check only ever tested for
  `prepaid_full`, so a token-advance order fell into the
  already-confirmed branch and fired a conversion immediately, while
  the shopper had no way to actually pay the advance from the page.
  Fixed on both sides: the checkout page now opens Razorpay for
  `cod_token_advance` too (with its own "advance received, rest due on
  delivery" messaging once paid), and `get_customer_overview`'s
  conversion count now re-checks each order's *current* status at read
  time — not a snapshot frozen when the event was recorded — excluding
  anything still PLACED (unpaid) or CANCELLED. This is also what closes
  the two Low findings below without needing to change *when* the
  ping fires: a webhook race (the client's own success ping can arrive
  before the async webhook confirms the order) no longer risks losing a
  real conversion, since the read-time check simply waits for the order
  to actually reach CONFIRMED; and an order cancelled *after* being
  counted correctly stops counting from that point on.
- **Low — `total_customers` counted guest-checkout rows and DPDP-deleted
  accounts.** `new_customers` was already careful to exclude
  `is_guest` rows; the running total wasn't, and also didn't exclude
  accounts a deletion request had anonymised
  (`compliance/service.py::anonymize_customer` sets `is_active=False`).
  Both inflated the headline number with people who either never
  signed up or explicitly asked to be forgotten. Fixed by applying the
  same `is_guest`/`is_active` filter consistently to both the current
  total and its own period-over-period baseline.
- **Low — a NUL byte (or any control character) in `visitor_id` reached
  Postgres as a raw, uncaught error.** The frontend only ever generates
  a `crypto.randomUUID()`; the schema accepted any string of the right
  length. Fixed with a charset validator matching that actual shape.
- **Low — `crypto.randomUUID()` and localStorage/sessionStorage access
  had nothing catching a real failure.** `crypto.randomUUID` isn't
  available on a plain-HTTP origin in several real browsers (not just a
  hypothetical old one), and a browser blocking storage (private mode,
  a locked-down policy) throws on read/write — neither was wrapped, so
  either reached a page-level error boundary for what's meant to be a
  best-effort, silent ping. Fixed with a same-shape fallback id
  generator and a try/catch around every storage access in
  `lib/analytics/visitor-id.ts` and `lib/analytics/track.ts`.
- **Low — the rate limiter's own INCR-then-EXPIRE could leave a counter
  with no expiry forever.** A crash between the two Redis calls (this
  process's own crash, not Redis's) left the key permanently un-expiring
  — the same shape the OTP/contact-form/staff-login limiters elsewhere
  in this codebase still use, not fixed here since only this module was
  in scope this round. Fixed in this module with `SET ... NX EX` before
  the first `INCR`, so the counter is never observably created without
  its TTL.
- **New `order_id` column + partial unique index on `analytics_events`**
  (migration `b7f3d9a1c542`) — the only schema change this round, same
  pattern as `data_requests`' own "one PENDING per (customer, type)"
  index from the compliance round. `OrderEventIn` gained a required
  `order_id` field; `openapi.schema.json`/`schema.d.ts` regenerated to
  match, though nothing currently type-checks against it directly
  (the frontend calls this endpoint through a plain axios `.post`, not
  a generated-type wrapper) — kept in sync regardless, same reasoning
  as the compliance round's own C7 fix.
- **26 new backend regression tests** across `test_analytics.py` (plus
  two call-site updates in `test_reporting.py`); every one of the nine
  fixes was individually reverted and confirmed to reproduce its exact
  reported symptom — the rate-limit bypass via rotating visitor_id, a
  raw `IntegrityError` from an unvalidated fake/cancelled/replayed
  order id, a still-unpaid order counting as a sale, a cancelled order
  still counting, guest/deleted accounts inflating the customer total —
  before being restored. 576 backend tests all pass. `tsc --noEmit`,
  `eslint`, and a clean production build all pass (no frontend test
  harness exists in this project — the storefront's own tracking code
  has no unit tests to update, verified instead by the type system and
  a live backend run). Migration applied and verified against the real
  Postgres schema (`\d analytics_events`). Verified live end-to-end
  against the real running API and database: a real NUL-byte rejection,
  a real fake-order 404, a real confirmed-order conversion recorded
  exactly once in Postgres, a real concurrent-request race on the same
  order id resolving to one 204 and one clean 409, and the IP-based
  limit actually tripping under 105 requests with a fresh visitor_id
  each time — all self-created rows cleaned up, zero left behind.

## Architecture notes (Phase F63 — Logistics module pentest: eleven findings fixed)

- **Eleven findings from an adversarial pentest pass, fixed on request** —
  the courier-assignment and COD cash-reconciliation module (Module
  10.4/10.5, WP11): `logistics/service.py`, its router, and the two
  order-service entry points that call into it (`assign_courier`,
  `create_manual_order`'s token-advance handling).
- **High — a short-paid COD collection could be laundered into a clean
  REMITTED.** Neither `mark_collected` nor `record_remittance` checked
  the remittance's *current* status before running — re-running
  `mark_collected` after a DISCREPANCY (or a REMITTED) had already been
  recorded silently overwrote the collected amount, and from there a
  matching remit call cleared it to REMITTED with nothing left showing
  the original shortfall ever happened. Fixed: `mark_collected` now only
  runs from PENDING or COLLECTED, and `record_remittance` only from
  COLLECTED — once a discrepancy is flagged, it's a terminal, reviewed
  record, not another unaudited overwrite of it (this same status check
  also closes finding #6 below, since a re-run "second remittance" is
  exactly the same shape of bug).
- **High — the collected amount was never compared against what the
  order actually owes.** A ₹1 collection on a ₹5,000 order was recorded
  as a clean COLLECTED, identical in every way to a correct one, with no
  signal anywhere that anything was wrong — COD-5's own mismatch check
  only ever ran at the *remit* step, one step too late. Fixed:
  `mark_collected` now flags DISCREPANCY immediately when the collected
  amount doesn't match `expected_collection_amount`, the same COD-5
  philosophy the remit step already used.
- **Medium — cash could be "collected" before the order had even
  shipped.** The only status check was "not CANCELLED" — an order still
  PLACED/CONFIRMED/PACKED/SHIPPED (nothing had reached the customer yet)
  could still have cash recorded against it. Fixed with a
  `_COLLECTABLE_STATUSES` gate (OUT_FOR_DELIVERY or DELIVERED only);
  this also closes a second gap for free, since a COD_TOKEN_ADVANCE
  order can only reach either status after its advance is actually paid.
- **Medium — cancelling an order left its COD remittance stranded at
  PENDING forever**, permanently visible in the "pending collection"
  queue for cash that would now never be collected. Fixed with a new
  `CODRemittanceStatus.VOIDED`, set by a new
  `void_pending_remittance(db, order)` called from
  `transition_order_status` on the move to CANCELLED — only ever touches
  a remittance still PENDING; once cash has actually been recorded
  against it, cancelling the order afterward doesn't erase that history.
  No migration needed: `cod_remittances.status` has no DB-level CHECK
  constraint, just a plain `VARCHAR` sized for `"discrepancy"`, so the
  new value fits as a pure code-level change.
- **Medium — a second (or partial) remittance silently overwrote the
  first instead of being rejected.** A courier paying in two
  installments had the second entry replace, not add to, the first, with
  nothing left showing it ever came in two parts. Multi-installment
  remittances are a genuine feature this module doesn't support (not
  built here, same "don't half-build an undecided feature" scope
  decision as `create_manual_order`'s own "no coupon support" comment);
  fixed by converting the silent overwrite into a clean rejection — see
  the status-check fix above.
- **Medium — `create_manual_order`'s token-advance amount was never
  capped at the order's own total.** `place_order`'s own COD_TOKEN_ADVANCE
  handling already clamps to `min(advance_setting, payable_total)`; the
  staff-facing manual-order path used the raw, unclamped setting, so a
  ₹30 manual order against a ₹50 advance setting created a Payment for
  more than the order actually owed — which `payments/service.py::
  create_payment_order` then permanently refused to quote (it never lets
  a gateway payment exceed the payable total), leaving the order stuck
  with no way to actually pay the advance. Fixed with the same
  `min(...)` clamp `place_order` already uses.
- **Medium — courier assignment had no cancelled-order guard and
  accepted whitespace-only names.** `assign_courier` let a courier be
  assigned to an already-cancelled order (fulfillment data the order
  would never need again); `CourierAssignIn.courier_partner`'s
  `min_length=1` was satisfied by a single space. Fixed with an explicit
  CANCELLED check (same reasoning as `mark_collected`'s own cancelled
  check) and a validator that strips and rejects an all-whitespace value
  (same pattern as `compliance/schemas.py::RejectDataRequestIn.reason`).
- **Low — no upper bound on collected/remitted amounts or courier
  fields.** `collected_amount`/`remitted_amount` had no ceiling — the
  backing columns are `Numeric(10, 2)`, so a value at or above `10**8`
  overflowed at the database level as a raw, uncaught error instead of a
  clean validation one; `courier_partner`/`tracking_number`/`awb_number`
  had no `max_length` against their `varchar(100)` columns, same
  failure mode. Fixed with `le=99_999_999.99` and `max_length=100`
  everywhere the columns require it.
- **Low — collected/remitted amounts compared as raw, unrounded
  floats.** 100.004 collected vs. 100.001 remitted both store as
  ₹100.00 once actually saved (the columns are `Numeric(10, 2)`) but
  compared as different numbers, flagging a false DISCREPANCY for two
  amounts that are the same in the database. Fixed with a `_round2`
  helper that quantizes both sides to the column's own precision before
  comparing.
- **Info — `list_remittances` had no pagination and ran two extra
  queries per row.** Every remittance ever created was returned on one
  request, each with its own separate order and payment lookup — no
  limit at all, and O(n) queries for n rows. Fixed with `limit`/`offset`
  query params (default 100, capped at 500) and batch-loading the orders
  and paid-advance totals for the whole page in two queries total,
  instead of two per row.
- **New `CODRemittanceStatus.VOIDED` enum member** — no migration, per
  above. `CourierAssignIn`, `MarkCollectedIn`, and `RecordRemittanceIn`
  all gained field-level bounds; `list_cod_remittances` gained `limit`/
  `offset` query params — `openapi.schema.json`/`schema.d.ts`
  regenerated to match. The admin COD page's `STATUS_LABEL`/
  `STATUS_STYLE`/`STATUS_TABS` maps (all keyed by the full
  `CODRemittanceStatus` union, so `tsc` itself catches a missing status)
  gained a muted "Voided" entry and its own filter tab. Its own
  `listRemittances` call was replaced with a new `listAllRemittances`
  that pages through the endpoint's new default limit — the page's KPI
  totals and its own client-side pagination both depend on seeing every
  remittance, not the first 100, and the fix would otherwise have
  silently truncated both once a store passed 100 COD orders.
- **28 new backend regression tests** across `test_logistics.py` (plus a
  status-advancement fixture update in `test_logistics_router.py`);
  every one of the ten testable fixes was individually reverted and
  confirmed to reproduce its exact reported symptom — the laundered
  discrepancy, the uncompared under-collection, cash collected before
  shipping, a remittance stranded on a cancelled order, a silently
  overwritten second remittance, an uncapped manual-order advance, a
  courier assigned to a cancelled order or given a whitespace-only name,
  the missing field bounds, the rounding false-positive, and pagination
  not actually limiting results — before being restored; the row-lock
  fix (`with_for_update()`, same pattern as the wallet/compliance
  modules) is a no-op on SQLite by design and was instead verified
  functionally during the live-Postgres pass below. 592 backend tests
  all pass. `tsc --noEmit`, `eslint`, and a clean production build all
  pass. No migration needed (verified against the real Postgres schema —
  `cod_remittances.status` has no CHECK constraint). Verified live
  end-to-end against the real running API and database: a real 400 on
  collecting before dispatch, a real immediate DISCREPANCY on
  under-collection, a real 400 re-collecting after a discrepancy and
  re-remitting after one, a real VOIDED transition on cancelling a
  PENDING order, a real 400 assigning a courier to a cancelled order and
  a real 422 on a whitespace-only one, real 422s on the new field
  bounds, a real capped manual-order advance payment, and real
  pagination actually limiting a result set — all self-created rows
  cleaned up, zero left behind. Also manually verified in a real
  browser against the admin COD page: signed in as a real staff
  account, filtered to the new "Voided" tab, and confirmed the muted
  status pill renders correctly with no stray action buttons and
  accurate KPI totals.

## Architecture notes (Phase F64 — Reporting module pentest: five findings fixed, plus a repo-wide CSV-injection sweep)

- **Five findings from an adversarial pentest pass, fixed on request** —
  the owner-only dashboard/sales/returns reporting module (WP09/WP22):
  `reporting/service.py` and the two CSV/XLSX export pairs it renders.
  A large batch of other reported findings for this codebase turned out
  to describe bugs already fixed in earlier rounds here (COD pincode
  overrides, negative tax rates, settings-commit-before-audit, analytics
  fake conversions, the analytics rate-limit bypass, marketing consent/
  concurrency) — verified against this repo's current code before
  touching anything, so no time was spent re-fixing already-fixed code.
- **Medium — an unpaid order counted as real revenue everywhere it was
  aggregated.** Every dashboard/sales-report query excluded CANCELLED
  orders but nothing else — a PREPAID_FULL order still sitting at
  PLACED (the gateway webhook hasn't confirmed payment yet) counted as
  a real sale, identical to a paid one. Fixed: `_COUNTS_AS_SALE` now
  also excludes PLACED. (A COD order never reaches this table still
  PLACED — plain COD moves straight to CONFIRMED, and COD_TOKEN_ADVANCE
  only reaches CONFIRMED once its advance is paid — so this only ever
  affected prepaid orders.) A RETURNED order deliberately still counts
  here — a delivered-then-refunded order is a real, completed sale; the
  Returns & Refunds report is where that money gets reconciled back
  out, not this one.
- **Medium — report date filters compared against raw UTC midnight
  instead of the IST calendar day the owner actually meant**, misfiling
  up to 5.5 hours of orders/returns into the wrong day — the exact bug
  `ist_today_utc_bounds` already exists to prevent for the dashboard,
  just never applied to a caller-supplied date range. Fixed with a new
  `ist_date_to_utc_bounds(date)` helper (`app/core/time.py`), used by
  both the sales and returns report's date_from/date_to filters.
- **Low — the Returns & Refunds report overstated every refund on a
  discounted order.** Its own docstring claimed to recompute the refund
  "the same way `resolve_return` does," but it had drifted: it used the
  pre-discount line total alone, while `resolve_return` (the function
  that actually moves money) already subtracts the line's own
  snapshotted coupon-discount share. A Rs 2,000 line discounted to
  Rs 1,600 showed as a Rs 2,000 refund in this report, while the
  customer's wallet only ever actually received Rs 1,600. Fixed by
  applying the identical subtraction (and defensive floor at 0) here.
- **Low — CSV/XLSX exports had no formula-injection guard.** Staff-
  entered product/category/size/color text went straight into export
  cells — a product named `=1+1` (or `=cmd|'/c calc'!A1`) became a live
  formula the moment the owner's own spreadsheet opened the file. The
  catalog CSV export (WP10) already had this exact defense
  (`_csv_safe`/`_FORMULA_PREFIXES`); centralized it into a new shared
  `app/core/export_safety.py::sanitize_export_cell` (products/csv_io.py
  now imports it too, one line, no behavior change) and applied it to
  all four sales/returns CSV and XLSX renderers.
- **Low — an extreme `date_to` (e.g. `9999-12-31`) crashed every report
  and export endpoint with a raw 500** — building the exclusive upper
  bound as `+timedelta(days=1)` overflowed past `datetime.max`.
  `ist_date_to_utc_bounds` special-cases `date.max`, capping the bound
  at `datetime.max` instead of overflowing past it.
- **Repo-wide follow-on: the same CSV formula-injection gap, duplicated
  six times on the frontend.** While centralizing the backend's
  defense, the same unguarded `csvCell` (quote-escaping only, no
  formula-prefix check) turned up copy-pasted identically across the
  audit-log, coupons, marketing, orders, reviews, and staff admin
  pages' own client-side CSV exports. Extracted into a single shared
  `frontend/src/lib/csv.ts::csvCell` (same defense, same reasoning as
  the backend's `sanitize_export_cell`) and all six pages now import it
  instead of each carrying its own copy.
- **34 new backend regression tests** across `test_reporting.py`; every
  one of the five fixes was individually reverted and confirmed to
  reproduce its exact reported symptom (including the real
  `OverflowError: date value out of range` for the extreme-date crash)
  before being restored — the shared export-safety helper's revert was
  confirmed against both this round's new tests *and* the pre-existing
  catalog-export test suite (`test_products_security.py`), proving the
  reuse actually took effect rather than silently duplicating logic.
  603 backend tests all pass. `tsc --noEmit`, `eslint`, and a clean
  production build all pass. No schema changes, no migration. Verified
  live end-to-end against the real running API and database: a real
  unpaid prepaid order excluded from both the dashboard and sales
  report, a real 200 (not a 500) on every report/export endpoint given
  `date_to=9999-12-31`, and a real defused `'=1+1` in a live CSV export
  instead of a live formula — all self-created rows cleaned up, zero
  left behind.

## Architecture notes (Phase F65 — Returns module pentest, round 2: five more findings fixed)

- **Five more findings from an adversarial pentest pass, fixed on
  request** — `returns/service.py::resolve_return`, on top of the
  earlier F53/F54 rounds' own fixes (double-refund prevention, the
  coupon-discount subtraction). This pass focused on what happens once
  money actually has to move: gateway refunds, wallet-paid orders, and
  what a return leaves behind in inventory and order status.
- **High — a wallet-paid order couldn't be refunded correctly.** F57
  added wallet redemption at checkout, but `resolve_return` never
  accounted for it. A prepaid order fully covered by wallet balance
  (`payment.amount == 0`, never captured by the gateway at all) hit
  "This order has no captured gateway payment to refund" under REV-3's
  own default — forcing staff to notice and manually switch to store
  credit for what is actually a completely ordinary refund. A *partly*
  wallet-covered order was worse: it asked the gateway to refund more
  than it had ever actually captured, which Razorpay rejects, surfacing
  as a misleading "gateway unreachable" 502 no retry could fix. Fixed
  with a single, uniform mechanism: cap what's asked of the gateway at
  what it can actually give back (tracked across repeat returns on the
  same order too, so a second item's return can't over-draw an
  already-partly-refunded payment), and send the rest — the customer's
  own wallet money — back to their wallet in the same resolution,
  automatically. `RefundType` stays a two-value enum; the stored value
  reflects whether any real gateway portion happened.
- **Medium — an approved return never restocked inventory or moved the
  order to RETURNED.** Every genuine return permanently shrank stock
  (the same class of bug `_restock_cancelled_order` already closed for
  cancellations) and left the order sitting DELIVERED forever, even
  once every item on it had been returned. Fixed: `resolve_return` now
  restocks the returned line (same row-locked, restock-alert-on-
  crossing pattern as the cancellation fix) and moves the order to the
  terminal RETURNED status once every item has been refunded — a
  partial return (some items kept) correctly leaves the order at
  DELIVERED.
- **Medium — a refund could be paid twice on a commit failure right
  after the real payout, with no trail to reconcile it either.** The
  gateway refund call happened before any commit, relying entirely on
  the caller's own later commit (paired with its audit-log write, per
  RBAC-3) to make the refund durable — a failure in that later step
  rolled the return back to REQUESTED with the money already sent, and
  a retry then sent a second real refund. Razorpay's own refund id was
  also discarded, so there was no way to reconcile a resolved return
  against Razorpay's own records after the fact. Fixed: the
  gateway-refund path now commits itself immediately after recording
  the gateway's own refund id (new `Return.gateway_refund_id` column,
  migration applied, shown on the admin return card) — before doing
  anything else (restock, the RETURNED check) — so a later failure can
  at worst leave bookkeeping to redo, never send a duplicate payout.
  Every other path (a rejection, a pure store-credit resolution) keeps
  the original "caller commits" contract, since neither has an
  external, irreversible side effect to protect.
- **Low — GST was never refunded.** The refund was price × quantity
  minus the coupon share, with no tax — a shopper who paid price + GST
  got back only the pre-tax price. No per-line tax snapshot exists
  (unlike the coupon discount, which is snapshotted per line at
  placement), so it's apportioned the same way: by this line's own
  share of the order's taxable subtotal. `_line_refund_amount` — the
  one real implementation of "what does this line actually owe back" —
  is now a shared, public function (`returns/service.py::
  line_refund_amount`) that `reporting/service.py::get_returns_report`
  imports directly instead of carrying its own, second copy of the
  same math, which had already drifted out of sync twice before (first
  missing the discount subtraction, now this GST fix) — importing the
  one real implementation closes both drifts at once and any future one
  the same way.
- **Low — a mixed-channel refund could mark the gateway payment fully
  refunded when most of it still wasn't.** Whether "the gateway payment
  is now fully refunded" counted *any* REFUNDED return regardless of
  channel — including one explicitly resolved via store credit, money
  that never touched the gateway payment at all. Fixed: only a return
  whose money actually came from the gateway counts toward that
  completeness check now.
- **26 new backend regression tests** across `test_returns.py` (plus
  hardcoded pre-tax refund-amount assertions in `test_reporting.py` and
  `test_reporting_advanced.py` updated to the correct, tax-inclusive
  figures now that `resolve_return`'s own math changed); every one of
  the five fixes was individually reverted and confirmed to reproduce
  its exact symptom before being restored — including a genuinely
  broken first attempt at the double-refund test, which passed even
  with the early-commit fix reverted (both `resolve_return` calls
  shared the same uncommitted transaction, so the second call still saw
  the first's in-memory state) until rewritten to insert a real
  `db_session.rollback()` between them, which finally caught it. 613
  backend tests all pass. `tsc --noEmit`, `eslint`, and a clean
  production build all pass. Migration applied and verified against the
  real Postgres schema. Verified live end-to-end against the real
  running API and database — restock, the RETURNED transition, and a
  GST-inclusive refund on a real manual order; a fully wallet-covered
  order's refund resolving cleanly with no gateway error — all
  self-created rows cleaned up, zero left behind. The gateway-touching
  paths (the partial-wallet split, the double-refund protection, the
  mixed-refund-type Payment.status fix) aren't exercised live — no real
  Razorpay credentials exist in this environment — and rely instead on
  the test suite's `FakePaymentGateway`, already individually
  revert-confirmed above.

## Architecture notes (Phase F66 — CMS module pentest: eleven findings fixed)

- **Eleven findings from an adversarial pentest pass, fixed on
  request** — the Content & Marketing module (WP17): banners, static
  policy pages, and the Contact Us submission form.
- **Medium — one page edit could overwrite a different, unrelated
  page.** Slugs had no character rules at all, so `terms?draft` or
  `terms#draft` saved fine, and the admin editor's own PATCH URL builder
  (`lib/api/admin-cms.ts`) put the slug into the URL unencoded — saving
  `terms?draft` actually hit the real `terms` page (a live legal policy
  page). A slug of literally `admin` also saved fine but was then
  permanently unreachable at its own public URL, since FastAPI matches
  the staff-only `GET /pages/admin` route first; `Terms` and `terms`
  saved as two separate pages. Fixed with a slug format validator
  (lowercase kebab-case only, via a regex) plus a reserved-slug check
  for `admin`, and `encodeURIComponent` on the admin editor's PATCH URL
  as defense-in-depth for any slug already in the database.
- **Medium — a page or banner change stayed saved even when its audit
  record failed to write.** `create_page`/`update_page`/`create_banner`/
  `update_banner`/`set_contact_message_read` all called `db.commit()`
  themselves, inside the service layer, before the router got a chance
  to add the audit row — the exact same RBAC-3 gap already found and
  fixed in the settings module (F61). A failed audit write still
  returned a 500, but the content change was already durably saved with
  no record of who made it. Fixed: every one of these now only
  `db.flush()`es, leaving the commit to the router's existing
  `record_audit(...)` + `db.commit()` pairing, same as every other
  RBAC-3-compliant module.
- **Medium — a policy page edit kept no record of what it replaced.**
  `cms_page.update`'s own audit row only ever recorded `after`, never
  `before` — a staff member could quietly rewrite Terms or the Return
  Policy with nothing showing what it said beforehand, even though
  customers had agreed to that earlier text. The audit trail already
  has `before`/`after` columns for exactly this (same shape as
  `product.update`/`staff.update`); the page and banner update routes
  now populate `before` from a snapshot taken right before the write.
- **Medium — Tamil pages could never actually be shown.** The backend
  has supported `GET /pages/{slug}?lang=ta` since F19, but the
  storefront's own page viewer (`(shop)/pages/[slug]/page.tsx`) called
  `getPublicPage(slug)` with no second argument at all — Tamil content
  saved in the admin editor was unreachable regardless of the query
  param. Fixed with the same `searchParams`/`resolveLang` plumbing the
  PDP (`products/[slug]/page.tsx`) already has.
- **Medium — a banner's link/image could point anywhere, including
  `javascript:`.** Neither `link_url` nor the required `image_url` had
  any scheme restriction — a malicious or compromised staff account
  could point the storefront's own homepage hero or Contact-page banner
  at an external phishing site, or load `image_url` from an attacker's
  own server to log every visitor who saw it; a `javascript:` URL was
  only ever stopped by React 19's own href sanitizer, not by anything
  the API checked. Fixed with a scheme validator requiring `http://` or
  `https://` on both fields.
- **Medium — editing one banner date could 500.** Pydantic parses an
  ISO string ending in `"Z"` (what the admin editor always sends) into
  a tz-aware datetime, while the DB column is naive UTC — a partial
  update comparing the two raised an unhandled "can't compare
  offset-naive and offset-aware datetimes" 500, and the same mismatch
  meant stored times could drift by IST's 5.5-hour offset depending on
  which side got compared. Fixed with a new `to_naive_utc()` helper
  (`app/core/time.py`) applied to both dates in both `create_banner` and
  `update_banner` before comparing or storing.
- **Medium — the contact form's spam limit was trivially bypassed.**
  The 5-per-hour limit was keyed only on the caller-supplied `email`
  field, with no IP-based backstop — rotating the email on every
  submission let an attacker flood the staff inbox without limit. It
  also used the same plain `INCR`-then-`EXPIRE` pattern already found
  and fixed in analytics (F62), which can leave a counter stuck without
  a TTL if a crash lands between the two calls. Fixed by extracting
  analytics's own atomic `SET NX EX` + `INCR` helper and IP-extraction
  helper into a new shared `app/core/rate_limit.py` (analytics now
  imports it too, removing its private duplicate) and adding a second,
  coarser per-IP cap to the contact form, mirroring the exact pairing
  analytics already uses for its own visitor_id/IP limits.
- **Low — explicit `null` on a required field crashed with a 500
  instead of a clean 422.** `title_en`/`content_en` on a page update,
  or `title`/`image_url`/`sort_order`/`is_active` on a banner update,
  are all `Optional` in the update schema (to support partial updates)
  but back `NOT NULL` database columns — sending an explicit JSON
  `null` (distinct from omitting the key) passed Pydantic validation
  and then hit a raw database constraint error. Fixed with field
  validators that reject an explicit `null` for these specific fields
  while still allowing the key to be omitted entirely; the genuinely
  nullable fields (`title_ta`/`content_ta`/`link_url`) are unaffected.
- **Low — no length limits on several fields.** Page slug/title and
  banner title/image_url/link_url had no `max_length` in the Pydantic
  schema despite the database columns being bounded — a value longer
  than the column allowed was a raw database error (500) instead of a
  validation error. Fixed with `max_length` matching each column.
- **Low — the contact inbox had no pagination or cap.** `GET
  /contact/admin` returned every message ever submitted with no limit —
  combined with the rate-limit bypass above, an attacker could grow
  this list without bound, degrading the admin page that loads it (and
  the `NotificationBell`, which fetched the same unbounded list just to
  count unread ones). Fixed with `limit`/`offset` query params (capped
  at 500) on the list endpoint, a real `COUNT`-based
  `GET /contact/admin/unread-count` endpoint for the bell, and the
  admin messages page switched from "fetch everything" to real
  previous/next paging over the same limit/offset.
- **42 new backend regression tests** across `test_cms.py` and
  `test_cms_router.py` (HTTP-level tests for the ones that specifically
  needed a real commit boundary — the audit-ordering fix, the before/
  after audit snapshot, and the tz-aware date crash reproduced exactly
  as the admin editor's own request shape sends it); every fix was
  individually reverted and confirmed to reproduce its exact reported
  symptom (including the literal `TypeError: can't compare offset-naive
  and offset-aware datetimes` for the date crash, and a real, unaudited
  201/200 for the audit-ordering gap) before being restored. 655
  backend tests all pass. `tsc --noEmit`, `eslint`, and a clean
  production build all pass — the `(shop)/pages/[slug]` route is now
  correctly dynamic (matching `products/[slug]`'s own shape) since it
  reads `searchParams`. No schema changes, no migration. Verified live
  end-to-end against the real running API and database: every
  malformed/reserved slug rejected with a real 422, a real before/after
  snapshot in `audit_log`, a real `javascript:` image_url rejected, a
  real partial tz-aware banner-date update returning 200 instead of
  500, real explicit-`null` rejections, and the real unread-count
  endpoint — all self-created rows cleaned up, zero left behind.

## Architecture notes (Phase F67 — Compliance module pentest, round 2: ten more findings fixed)

- **Ten more findings from an adversarial pentest pass, fixed on
  request** — `compliance/service.py`, on top of the earlier F59
  round's own eight fixes (C1–C8: address-redaction-on-FK, the
  concurrent-request race, avatar/log redaction, re-downloadable
  exports, reason validation). This pass focused on what F59 left open:
  data that survived "deletion" by a side door, an export the customer
  never actually received, and a deletion with no safety check before
  it ran.
- **High — a deleted guest's real phone number kept showing up
  everywhere an order was displayed.** Guest checkout snapshots the
  phone onto `Order.guest_phone` independently of the customer row, and
  `get_customer_display_name` falls back to it the instant
  `customer.name` goes blank — so the admin order list, invoices, and
  reporting exports all kept printing a "deleted" guest's real number.
  Fixed: `anonymize_customer` now clears `guest_phone` on every order
  tied to the account, since each is already linked via `customer_id`
  and has no further need of the snapshot once the customer row itself
  is anonymised.
- **Medium — nothing stopped a deletion from running while the account
  still had open business.** An order still being shipped had its
  street address blanked mid-fulfillment; a pending return's eventual
  refund would land in a wallet nobody could ever spend from again; any
  wallet balance was simply discarded with no prompt to settle it
  first. Fixed with a new `_check_can_delete_customer` gate — reusing
  the same order-status and return-status states orders/service.py and
  returns/service.py already track as "not finished yet," not a second
  definition of "open" — that returns a clear 409 naming what's still
  outstanding (open orders, pending returns, a nonzero wallet balance)
  instead of letting the anonymisation proceed underneath it.
- **Medium — Razorpay webhook logs kept the payer's email and phone
  after "deletion."** `WebhookLog.payload` stores the full raw webhook
  body verbatim (for PAY-2's own replay-dedup) — Razorpay's own
  payload carries the payer's `email`/`contact` directly on the
  payment entity, completely untouched by anonymisation since this
  table has no `customer_id` column at all. Fixed by locating a
  customer's own webhook logs the same way `handle_webhook_event`
  itself does — via the `razorpay_order_id`/`razorpay_payment_id` on
  their `Payment` rows — and blanking just those two fields in the
  stored JSON in place; the row and its `payload_hash` (the actual
  replay-dedup key) are untouched.
- **Medium — the customer never actually received their own data
  export.** "Export & complete" only ever downloaded the file to the
  *staff member's* browser — the request was marked COMPLETED with
  nothing ever reaching the customer it was about, leaving the owner to
  relay a file full of someone's personal data by hand. Fixed with a
  new customer-facing `GET /data-requests/{id}/download`: once staff
  has approved and completed the request (the identity/intent check
  stays exactly where it was), the customer can now pull the same
  export themselves, rebuilt fresh from current data — no copy is ever
  stored. The account page's request list gained a "Download my data"
  button for a completed export.
- **Medium — a customer had no way to withdraw a request they'd
  filed.** Once submitted, a pending export or deletion request could
  only be acted on by staff (approve or reject); the person who filed
  it had no way to change their mind. Fixed with a new
  `DELETE /data-requests/{id}`, customer-facing, only for a request
  they own that's still PENDING — a "Cancel this request" button on
  the account page.
- **Low — OTP verification rows kept the real phone number
  indefinitely.** Unlike `EmailLog`/`WhatsAppLog` (legitimate send-
  audit records, correctly redacted-not-deleted since F59), an
  `OTPVerification` row is a short-lived login artifact with no
  reconciliation reason to keep — fixed by deleting every row matching
  the account's phone (captured before the customer row's own `phone`
  column gets overwritten with the redacted placeholder).
- **Low — a customer's review photos and return photos survived
  deletion untouched.** Real personal photos, not metadata; the
  review/return records themselves (rating, text, reason, status) are
  legitimately retained, same "retain but scrub" reasoning as
  everything else here — reviews already render as "Verified Buyer"
  regardless of this fix (`reviews/service.py::_customer_display_name`),
  so this was about the photo content itself, not attribution. Fixed by
  clearing `photo_url` on both.
- **Low — the export still omitted real stored data.** Notification
  history (which email/WhatsApp sends reached the customer, and at
  what contact value), the customer's own prior data requests, and
  their current cart were all missing; order line items carried
  `variant_id`/`quantity`/`price_at_purchase` only, never a product
  name a customer would recognise their own order by. Fixed: the export
  now includes `notification_history` (email + WhatsApp), `data_requests`,
  and `cart`, and order items are built via the same
  `orders_service.build_order_line_items` the order-detail API and PDF
  documents already share, instead of a second hand-rolled item list.
- **Low — the export download wasn't handled safely.** No
  `Cache-Control: no-store` on either the admin or customer download
  response, so a browser or proxy could cache a file full of personal
  data; the admin page's own `URL.createObjectURL` blob was never
  released, staying resident in that tab's memory until the tab closed.
  Fixed: both download responses now send `Cache-Control: no-store`,
  and both the admin and customer download flows revoke their object
  URL after a short delay (long enough for the just-opened tab to
  finish loading it).
- **Considered and deliberately left as-is: freeing a deleted
  customer's phone number lets a new signup on that same number reset
  per-customer coupon usage limits.** Closing this would mean retaining
  some fingerprint of the phone (even hashed) specifically to defeat a
  future signup's own fresh start — in tension with what "delete my
  account" is supposed to mean under DPDP, for a coupon-abuse edge case
  this store's real risk profile doesn't currently justify. Flagged
  rather than fixed silently.
- **21 new backend regression tests** across `test_compliance.py`/
  `test_compliance_router.py`; every one of the highest-severity fixes
  (the open-business gate, the guest_phone leak, the webhook redaction,
  the OTP/photo cleanup) was individually reverted and confirmed to
  reproduce its exact symptom before being restored — including the
  literal stray phone number and un-redacted webhook payload the report
  described. Two pre-existing C1 regression tests (address-redaction-
  on-referenced-order) needed a small update: their order now has to be
  explicitly DELIVERED, since an order left at its old default PLACED
  status would otherwise (correctly) trip this round's new open-
  business gate before ever reaching the address-redaction code path
  under test. 676 backend tests all pass. `tsc --noEmit`, `eslint`, and
  a clean production build all pass. No schema changes, no migration.
  Verified live end-to-end against the real running API and database:
  a real 409 naming the blocker for an open order and for a nonzero
  wallet balance, a real cleared `guest_phone` once the order reached
  DELIVERED, a real customer-side export download (with the real
  `Cache-Control: no-store` header) that 409s before staff approval and
  succeeds after, and a real customer-cancelled request disappearing
  from their own list — all self-created rows cleaned up, zero left
  behind.

## Architecture notes (Phase F68 — Audit module pentest: ten findings fixed)

- **Ten findings from an adversarial pentest pass, fixed on request** —
  the audit trail itself (Module 13.2), never pentested as its own unit
  before now despite backing every prior module's own RBAC-3 fixes.
- **Medium — eleven staff-mutating endpoints committed before their
  audit row**, the same RBAC-3 gap already fixed for settings (F61) and
  CMS (F66), just never swept across the rest of the app: coupon
  create; category create/update; product create/update; variant add/
  update; stock adjustment; catalog CSV import; product image upload;
  broadcast create. Fixed the same way each time: the service function
  now only `db.flush()`es, leaving the commit to the router's existing
  `record_audit(...)` + `db.commit()` pairing.
- **Medium — a PATCH could set a variant's stock to any number with no
  reason and no audit trail**, bypassing `POST /variants/{id}/adjust-
  stock` — the one place Module 9.4's manual-reconciliation workflow
  means a stock change to happen, with a required reason and a before/
  after record. Fixed by removing `stock_qty` from `VariantUpdateIn`
  entirely; the real admin UI never sent it through this endpoint
  anyway (only `adjustStock` does) — an extra `stock_qty` key in a
  direct API call is now silently ignored, the same way
  `marketing_consent` is ignored on the customer profile PATCH.
- **Medium — nothing in the database stopped an UPDATE or DELETE
  against `audit_log`.** The application never issues one, but any
  database-level access (a compromised credential, a future SQL-
  injection bug, an ad-hoc operator query) could rewrite or erase the
  trail with no record of having done so. Fixed with a Postgres
  trigger that refuses both outright — with one narrow, explicit
  exception: a DPDP deletion has to be able to redact a customer's own
  PII back out of a row that recorded it (see the next finding), so an
  UPDATE is let through only when the current transaction has set
  `app.audit_redaction = 'true'` first (via `SET LOCAL`, scoped to that
  one transaction and never lingering); DELETE has no such exception at
  all. Postgres-only (SQLite, the test database, has no equivalent
  trigger syntax) — verified directly against a real Postgres
  database: a plain UPDATE and a plain DELETE both correctly raised, a
  redaction-scoped UPDATE succeeded, and the escape hatch did not leak
  into a following transaction.
- **Medium — a changed bank account left no trace.** `store_settings.
  update`'s own audit row recorded the *old* masked bank details in
  `before` but dropped the field from `after` entirely — a reviewer
  could see the old masked account but nothing showed a change had even
  happened, let alone to what. Redirecting store payouts to a different
  account is the classic inside-job fraud this log exists to catch.
  Fixed by recording the same masked shape (via `masked_bank_details`)
  in `after` too — the raw account number still never reaches the
  audit log either way.
- **Medium — the audit-log page had no way to reach anything past its
  own 200-row fetch cap, and no way to narrow to one staff member or a
  date range at all.** A search for what someone did last month had to
  be done by eye across whatever the cap happened to return. Fixed:
  `GET /audit-log` gained `staff_id`/`date_from`/`date_to` filters (the
  same IST-calendar-day bounds `ist_date_to_utc_bounds` already uses
  for reporting), and the page gained a staff dropdown, two date
  inputs, and a genuine "Load older entries" control that pages further
  back with the same filters applied.
- **Low — a staff member changing their own password left no trace.**
  The one staff-mutating endpoint with no audit row at all — a
  hijacked session silently changing the password to lock the real
  owner out was invisible. Fixed with a `staff.password_change` audit
  row, no password material in it, same as `staff.password_reset`'s
  own shape.
- **Low — some failed staff logins went unrecorded, and none recorded
  where the attempt came from.** An attempt against a deactivated
  account was deliberately left unlogged ("a permission gate, not a
  credential guess") — a pentest pass found that reasoning missed that
  a login attempt on a terminated employee's own account is exactly
  what this trail exists to catch. An attempt against an identifier
  matching no staff row at all has no staff_id to attribute an audit
  row to (a real FK, NOT NULL) — that case now goes to structured app
  logs instead, keyed by a hash of the identifier rather than the raw
  string. Every login row (success or failure) now also carries the
  request's own IP and User-Agent, threaded through from the router.
- **Low — a customer's real phone number lived on in the audit trail
  after "deletion."** `order.create_manual`'s own audit row stores the
  customer's phone in `after_value_json`, completely independent of the
  customer row — the same class of leak F67 already closed for
  `Order.guest_phone`, just in the audit trail instead of the order
  itself. Fixed: `anonymize_customer` now redacts just the
  `customer_phone` key in a matching row's `after_value_json`, through
  the same redaction-scoped trigger exception above — every other field
  that action ever recorded is untouched.
- **Low — several updates recorded the new value but never the old
  one**: coupon expiry/usage-limits/active-flag, category name/slug/
  parent, and a deleted banner or contact message recording only its
  id, with nothing left to show what was actually removed once the row
  was gone. Fixed with `before` snapshots matching the shape every
  other RBAC-3-compliant update in this app already uses.
- **27 new backend regression tests** across a new `test_audit_pentest.
  py` (the eleven RBAC-3 fixes, category/variant before-snapshots, the
  audit-log filters and negative-limit guard) plus additions to
  `test_settings.py`, `test_admin_coupons.py`, `test_cms_router.py`,
  `test_staff_security.py`, and `test_compliance.py`; the
  highest-severity fixes (a representative sample of the RBAC-3 gaps,
  the bank-details trace, the inactive-account login audit, and the
  manual-order phone redaction) were each individually reverted and
  confirmed to reproduce their exact symptom before being restored.
  Two pre-existing `VariantUpdateIn(stock_qty=...)` tests from an
  earlier round (F41) were updated to prove the field is now ignored
  rather than validated, since it no longer exists on that schema. 703
  backend tests all pass. `tsc --noEmit`, `eslint`, and a clean
  production build all pass. Migration applied and verified directly
  against a real Postgres database (SQLite has no equivalent trigger
  syntax, so this one genuinely needed live verification rather than
  the test suite alone). Verified live end-to-end against the real
  running API and database for everything else: a real IP/User-Agent
  on a real login row, a real audited inactive-account attempt, a real
  audited own-password-change, a real masked bank-details trace, a
  real coupon-update before-snapshot, a real ignored `stock_qty` PATCH,
  a real 422 on a negative `limit`, and a real staff_id-filtered
  audit-log query — all self-created rows cleaned up, zero left behind.

## Architecture notes (Phase F69 — WhatsApp module pentest: ten findings fixed, plus a delivery-status/opt-out webhook)

The notification channel itself, on top of WP07/T37-T39's original build
and the reliability fixes F60/F63 already layered on for order/return
notifications specifically. High: a scheduled broadcast could be sent
twice to every opted-in customer — `execute_broadcast_send`'s own
SCHEDULED -> SENDING transition was a check-then-set, not atomic, and
Celery's at-least-once delivery guarantee (worker crash, or a broker
redelivery once a batch outlives the transport's visibility timeout) can
run the exact same task twice; fixed with a single atomic
`UPDATE ... WHERE status = 'scheduled'` claim (only the execution whose
own claim actually matches a row proceeds), plus raising the Redis
transport's `visibility_timeout` to a day so an ordinary future-scheduled
broadcast doesn't get redelivered in the first place. Nothing ever
consumed `WHATSAPP_WEBHOOK_VERIFY_TOKEN` at all — "sent" only ever meant
Meta's Cloud API accepted the call, never that a phone actually received
it, and a customer replying STOP (or tapping Meta's own opt-out button)
had no effect on `marketing_consent`, so broadcasts kept going to them
regardless (new `whatsapp/router.py`: a `GET` for the one-time
subscription handshake, and a `POST` that verifies Meta's
`X-Hub-Signature-256` HMAC — failing closed on an unconfigured app secret,
same reasoning as the Razorpay webhook's own check — then updates a
`WhatsAppLog` row's status by the provider's own message id on a delivery
callback, or flips `marketing_consent` off on an inbound STOP/opt-out
message; `client.py::send_template_message`'s own successful-send return
value, previously discarded, is now captured into a new
`provider_message_id` column for the callback to match against). Medium:
four separate call sites (`adjust_stock`, `update_variant`,
`_restock_cancelled_order`, `_restock_returned_item`) fired the
restock/price-drop/low-stock WhatsApp alert *before* the caller's own
commit — a later rollback (an audit-log write failing) meant a customer
got told about a stock/price change that was never actually saved, and
the alert's own Redis cooldown key then suppressed the real alert once
the change genuinely did happen; fixed by moving every one of those calls
to the router/caller, after its own commit — the same "notify only after
commit" rule `notify_order_status` already followed, extended here to
cover it everywhere it wasn't yet. The OTP endpoint sent to the caller's
raw, un-normalized phone string instead of the canonicalized number
`request_otp` itself already generated the code against, confirmed live
by watching a stray-space, no-country-code input get sent and logged
completely unresolved; and that same un-normalized log row had no
`customer_id` at send time, so account deletion's existing
customer_id-keyed redaction missed it entirely, permanently leaking a
deleted customer's real phone in every login OTP's own send log — both
closed together (the send is now normalized, which is also what makes
matching orphaned rows by phone value reliable for the new redaction
sweep). Five more `.delay()` call sites had no guard against a broker
outage turning an already-committed change into a raw 500: the OTP
request itself, both channels of `notify_refund_processed`, and the
low-stock alert (now consolidated into `maybe_alert_low_stock`'s own
guard, covering every caller at once); the abandoned-cart scan's single
end-of-loop commit meant a broker failure partway through a run rolled
back every earlier cart's own `last_reminder_sent_at` even though those
reminders had already gone out for real, duplicating them on the next
scan — fixed with a per-cart commit right after each attempt. Low: an
empty or whitespace-heavy template parameter (`order_shipped`'s own
`tracking_number=""` whenever a SHIPPED order had none recorded yet) hit
Meta's own hard rejection rule on every retry, permanently failing with
no notification ever reaching the customer (new sanitizer in
`client.py`, applied to every template send); a 2xx response missing the
expected `messages[0].id` shape raised a raw `KeyError` instead of
`WhatsAppSendError`, leaving the log stuck at QUEUED forever with no
retry; the send-failure log line included the real, unmasked phone
number — permanently outside anything account deletion can reach — now
masked the same way settings' own bank account number already is; and
the OTP template's shared 3-retry/30s-backoff policy could redeliver a
code up to 90 seconds late, long enough for a fresh request to have
superseded it (`verify_otp` only ever checks the single newest unconsumed
row) — given its own special-cased short single retry, since an OTP is
short-lived and trivially re-requested unlike every other template this
task sends. 27 new regression tests in a new `test_whatsapp_pentest.py`
plus targeted updates to `test_catalog_ops.py` and `test_wishlist.py`
(both files called `adjust_stock`/`update_variant` directly and expected
the alert to fire from inside them — now that the router fires it after
commit, those tests call the alert function explicitly afterward, the
same way the router does, so they keep exercising the real
crossing/cooldown/flag logic instead of passing vacuously). The
highest-severity fixes — the OTP phone-normalization bug, the
low-stock-alert-before-commit bug (driven through the real HTTP endpoint
with a forced audit-write failure to force a genuine rollback), and the
webhook's signature verification (both the invalid-signature and
unconfigured-secret fail-closed cases) — were each individually reverted
and confirmed to reproduce their exact symptom before being restored; the
broadcast double-send fix's own test is honestly scoped to the atomic
claim's SCHEDULED-only condition, not a genuinely concurrent race, since
two truly overlapping transactions aren't reproducible against SQLite's
coarser, connection-level locking the way they are on real Postgres. One
migration: a new `whatsapp_logs.provider_message_id` column, plus (caught
only by live verification against real Postgres, not the SQLite test
suite) widening `whatsapp_logs.status` from a bare `VARCHAR(6)` —
autogenerated to fit only the three original status names, since
`native_enum=False` stores an enum member's *name*, not its `.value` — to
`VARCHAR(32)`, after the new `DELIVERED` status raised a real
`StringDataRightTruncation` the first time the webhook actually tried to
write it. 729 backend tests all pass. No frontend changes this round.
Verified live end-to-end against the real running API, a real Celery
worker, and real Postgres/Redis: a real OTP send logged under its
normalized number, a real webhook subscription handshake and its
wrong-token rejection, a real forged-signature rejection and a real
correctly-signed acceptance, a real status callback moving a real log row
from SENT to DELIVERED, a real STOP message flipping a real customer's
`marketing_consent`, and a real stock adjustment crossing the low-stock
threshold — all self-created rows cleaned up, zero left behind.

## Architecture notes (Phase F70 — Inventory + Marketing module pentest: fifteen findings fixed)

Two modules tested together at the user's request, since the same
Celery worker and the same shopper-facing stock numbers sit under both.
Inventory (`products/stock.py`, `csv_io.py`, `orders/service.py`,
`returns/service.py`): High — `adjust_stock` read `stock_qty` without a
row lock, then wrote back a computed value, a textbook lost update
under concurrent writers (proven with a real threading probe against
Postgres: two concurrent `-3`/`-1` deltas against a stock of 10 landed
at 9 instead of 6 without the fix); fixed by row-locking the variant
with `with_for_update()` before reading, mirroring the pattern
`orders/service.py::_deduct_stock_or_raise` already used. CSV import
accepted any string as `price`/`stock_qty` — a blank, negative, or
non-numeric value silently became `0` or crashed elsewhere; now
validated per-row (rejected rows are reported as row errors, not
applied) via new `_parse_positive_price`/`_parse_nonneg_stock`
helpers. Every CSV re-import also silently overwrote `stock_qty` on
existing variants with whatever the sheet said — reimporting a
month-old export would reset live, actively-selling stock back to a
stale number (confirmed live: a variant sitting at 7 after real sales
got reset to the CSV's stale 999 without the fix); `stock_qty` is now
only ever set when the row *creates* a new variant, extending F68's
earlier removal of `stock_qty` from the admin update schema for the
identical reason. A placed prepaid/COD-token-advance order held its
full stock indefinitely if the customer simply abandoned the payment
step, with nothing rate-limiting how many such orders one phone number
could stack; fixed with a new Celery beat task
(`expire_stale_placed_orders`, every 5 minutes) that row-locks the
pending Payment (to avoid racing a genuine late webhook confirmation),
cancels the order past a configurable `ORDER_PAYMENT_TIMEOUT_MINUTES`
(default 30), and restocks through the existing cancellation path; and
a new Redis-backed rate limit (reusing the same `bump_and_check` helper
CMS/OTP already use) on order placement, keyed on both the normalized
phone and the client IP. Medium — `adjust_stock`'s own admin endpoint
took any integer `delta` and any string `reason`, including `0` (a
no-op audit entry) and a blank reason (an unexplained stock change with
no accountability); now bounded (`-100_000..100_000`), rejects
`delta == 0`, and requires a non-blank `reason`. CSV price changes on
existing variants went untracked in the audit trail — only the fact
that an import ran was recorded, not what actually changed; now every
genuine price change is appended to the `catalog.import` audit row's
`after` payload (capped at 100 tracked changes per import, to avoid an
unbounded audit blob on a huge sheet). Returns restocked *every*
resolved return regardless of reason, including `DAMAGED`,
`WRONG_ITEM`, and `QUALITY_ISSUE` — items that are not actually
resellable were added straight back into sellable stock; now gated to
only the two reasons where the item is presumably still sellable
(`SIZE_FIT`, `CHANGED_MIND`).

Marketing (`marketing/service.py`, `marketing/router.py`,
`cart/service.py`, `wishlist/service.py`, `whatsapp/service.py`): High
— `dispatch_broadcast`'s DRAFT -> SCHEDULED transition was the same
check-then-set race class F69 already fixed once for SCHEDULED ->
SENDING, so a double-click or a retried request could queue the same
broadcast's Celery task twice; fixed with the identical atomic
`UPDATE ... WHERE status = 'draft'` claim pattern. Queuing the Celery
send could itself fail (a broker outage) after the DB row was already
flipped to SCHEDULED, permanently stranding the broadcast in a state
nothing could ever pick up or retry — the dispatch endpoint now reverts
the broadcast back to DRAFT and records a
`broadcast.dispatch_failed_reverted` audit row on that failure, so the
operator can just retry the send. There was no way to cancel a
scheduled broadcast at all once queued, not even to catch a mistake
before it went out — new `POST /broadcasts/{id}/cancel` endpoint, using
the same atomic SCHEDULED -> CANCELLED claim so it can't race a worker
that just started sending it (confirmed live: cancelling a broadcast
already past SCHEDULED into SENDING correctly 409s instead of silently
no-op-ing). A worker crash mid-send left a broadcast stuck in SENDING
forever, with no automatic recovery and no way to resume without
resending to customers who'd already received it; `execute_broadcast_send`'s
claim now also accepts a SENDING broadcast whose `updated_at` is older
than 15 minutes (a new beat task, `resume_stuck_broadcasts`, actively
re-queues these every 5 minutes), and a new `WhatsAppLog.broadcast_id`
column lets the resumed run recompute who's actually been sent to from
real send records instead of trusting an in-memory counter that died
with the crashed worker. Abandoned-cart reminders and wishlist
restock/discount alerts never checked WhatsApp opt-out at all — a
customer who'd explicitly replied STOP kept getting them, since those
alerts were never gated on `marketing_consent` by original design
(they're shopper-triggered, not broadcast-triggered) and nothing else
was checked in STOP's place; new `Customer.whatsapp_opted_out_at`
column (set only by the inbound STOP webhook handler, deliberately
distinct from `marketing_consent`) now gates all three. Medium — the
abandoned-cart beat schedule (`crontab(minute=0, hour="*/2")`) fired at
1:30am and 3:30am IST along with every other slot, waking customers at
bad hours; new `app.core.time.is_ist_daytime()` helper makes the scan a
no-op outside 9am-9pm IST. A broadcast could be scheduled arbitrarily
far in the future with no bound, and a broadcast template's declared
params were never checked against an allowlist, so a marketing template
requiring a customer-specific param it doesn't have (e.g. one built for
per-customer targeting) could be misused for a mass broadcast; both
validated in `create_broadcast`/`_validate_marketing_template` now — a
7-day scheduling horizon and a `customer_name`-only param allowlist.
One column-width fix applied proactively rather than reactively this
time: `broadcasts.status`, like F69's `whatsapp_logs.status`, is a
`native_enum=False` column storing the enum member's *name*, sized by
autogenerate to fit only the members that existed at migration time —
widened from an autogenerated `VARCHAR(9)` to a pinned `VARCHAR(32)`
alongside adding `CANCELLED`, so a future longer status name can't
reopen the same gap. 30 new regression tests in a new
`test_inventory_marketing_pentest.py`, plus targeted updates to
`test_catalog_ops.py`, `test_wishlist.py`, `test_returns.py`,
`test_cart_abandonment.py`, and `test_whatsapp_pentest.py` (all of
which called `adjust_stock` directly and needed updating for its new
`(variant, stock_before)` return, or needed the new opt-out/IST-daytime
gates accounted for). The CSV reimport-resets-stock bug, the
order-placement rate limit, and the returns restock-reason gate were
each individually reverted and confirmed to reproduce their exact
symptom before being restored; the `adjust_stock` lost-update race
itself was proven with a genuine concurrent threading probe against
real Postgres rather than an automated SQLite test, since true
concurrent transactions aren't reproducible against SQLite's coarser
locking — the same honest scoping call F69 made for its own broadcast
double-send fix. One migration: `whatsapp_logs.broadcast_id` (nullable
FK to `broadcasts`), `customers.whatsapp_opted_out_at`, and the
`broadcasts.status` width fix — applied and rolled back cleanly against
real Postgres, with column widths verified directly. 765 backend tests
all pass. No frontend changes this round. Verified live end-to-end
against the real running API, a real Celery worker, and real
Postgres/Redis: a real concurrent-safe stock adjustment, real 422s on
`delta=0` and a blank reason, a real CSV re-import that updated price
but left live stock untouched instead of resetting it to the sheet's
stale value, a real CSV row with a negative price rejected as a row
error, a real 6th same-phone order within an hour hit the rate limit,
a real unpaid prepaid order holding stock until the expiry job
cancelled it and released the units back to stock, a real broadcast
draft rejected for a disallowed template param, a real broadcast
rejected for being scheduled 30 days out, a real broadcast dispatched
and processed to SENT by the real worker, and a real cancel-after-
dispatch attempt correctly 409-ing — all self-created rows (including
ones with cascading dependents in `cod_remittances`, `whatsapp_logs`,
`cart_items`, and `addresses` that needed deleting in the right order)
cleaned up, zero left behind.

## Architecture notes (Phase F71 — Closing the findings earlier rounds left open)

A sweep of the README for every "noted, not fixed" item found most were
already closed by later rounds; what genuinely remained, plus one gap
this sweep exposed in F70's own work, is closed here. LOW — the OTP,
customer-login and staff-login rate limiters still used the plain
`INCR`-then-`EXPIRE` pattern F62 had already fixed in analytics and the
contact form (a crash between the two calls leaves a counter with no TTL,
locking that key out forever); all three now use the shared atomic
`bump_and_check` (`SET NX EX` then `INCR`). `POST /customers/register`'s
409 on an existing email/phone is an account-enumeration oracle; a fully
non-enumerable flow would need verification before any response (a UX
change), so it is throttled instead: a per-IP cap
(`REGISTER_MAX_PER_IP_PER_WINDOW`, 10/hour) makes bulk harvesting
impractical while keeping the immediate clear error a real shopper needs.
Wallet W3-W7 leftovers: `WalletAdjustIn` gained an upper bound on
`amount` (1,000,000), a `max_length` on `reason` (500) and a
blank-after-strip check; `GET /wallet` and the admin statement are
paginated (`limit`/`offset`, `total_entries`); and a customer's own
statement now uses a separate `WalletCustomerStatementOut` that omits
`created_by_staff_id`, so internal staff ids no longer reach shoppers
(the admin view keeps it). Reviews admin: the Publish/Unpublish actions
on approved/rejected reviews, which the backend always 409s (moderation
accepts only pending reviews), are removed rather than left as dead
affordances. Regenerating the API types also surfaced a real miss from
F70 — the Marketing admin page's status maps didn't know the new
`cancelled` broadcast status (a `tsc` error) and had no way to use the
new cancel endpoint; it now labels/filters `cancelled` and shows a
Cancel button on scheduled campaigns. 10 new regression tests in
`test_open_findings_pentest.py`; the limiter fix was reverted and
confirmed to reproduce its exact symptom (a simulated crash between
INCR and EXPIRE) before being restored. 775 backend tests, `tsc
--noEmit` and `eslint` all pass. No migration. Verified live against the
real API, Postgres and Redis: the 11th registration from one IP got a
real 429 and the counter carried a real TTL; test rows cleaned up, zero
left behind. Still deliberately open, needing product decisions: no admin
product-image delete endpoint, write-only category Tamil fields, the
admin top-nav overflow below desktop width, and the accepted
deleted-phone coupon-reset trade-off (F59).

## Architecture notes (Phase F72 — Closing the remaining catalog/admin gaps)

The last product-shaped items F71 listed as needing a call, built rather
than left as notes. Admin product images can now be removed: `DELETE
/products/admin/{product_id}/images/{image_id}` (any staff, audited as
`product_image.delete` with the removed url/primary flag as `before`)
drops the row, 404s an image that belongs to a different product, bumps
the product cache version, and promotes the lowest-`sort_order`
remaining image to primary when the primary is the one removed, so a
product with photos is never left with none marked primary; the hosted
Cloudinary file itself is left in place — only the reference is
dropped. The product page's Images section gets a Remove button
(confirm, then reload). Category Tamil fields are no longer write-only:
`CategoryOut` now returns `name_ta`/`description_ta`, the admin category
create/edit forms edit them, and the public `GET /categories/tree` takes
`lang` (same `Language`/`localized()` fallback as the PDP — a blank
Tamil value falls back to English, never blank); the storefront never
sends `lang` for categories yet, so this is the API side only. The
admin top-nav overflow F20 flagged turned out to be already gone — the
sidebar layout (F20b/F21) replaced that nav — confirmed by measuring
`scrollWidth`/`clientWidth` at a 390px viewport on `/admin`,
`/admin/content`, `/admin/catalog/categories`, `/admin/marketing` and
`/admin/orders` (all 390/390). 5 new tests in `test_catalog_gaps.py`; the
primary-promotion logic was reverted and confirmed to reproduce its
exact symptom (the remaining image staying non-primary) before being
restored. One bug caught by the first test run rather than by review:
reading the deleted row's attributes for the audit `before` after the
service's own `db.refresh(product)` raised `ObjectDeletedError`, now
snapshotted before the delete. 780 backend tests, `tsc --noEmit` and
`eslint` pass. No migration. Verified live in a real browser against
the real API and Postgres: signed in as a real Owner, removed one of
two product images through the Remove button and saw the other become
primary, with zero page errors; seeded rows cleaned up, zero left
behind. Still deliberately not changed: reusing a deleted customer's
phone resets that number's per-customer coupon limits (F59's accepted
DPDP trade-off), and the storefront does not yet request Tamil category
names.

## Architecture notes (Phase F73 — Orders + Payments second-pass pentest: five findings fixed)

A second pass over the two modules that move real money, after F70 added
order auto-expiry and placement rate limiting on top of them. High —
cancelling an order returned its stock but nothing else placement had
taken: a customer with ₹300 store credit who redeemed ₹200 at checkout
and then cancelled the still-unpaid order simply lost the ₹200 (confirmed
live: balance stayed ₹100 after the cancel). This applied to every path
into `CANCELLED` — self-service cancel, staff status change, and the F70
auto-expiry job — because they all go through `transition_order_status`.
That function now calls a new `_release_order_holds` on the CANCELLED
edge, crediting `wallet_amount_used` back as a wallet ledger entry tied to
the order, inside the same transaction as the status change; the
transition graph (`CANCELLED` has no outgoing edges) guarantees it runs at
most once per order, so the credit can never be applied twice. Also high —
the same edge never released the order's coupon redemption, so a
`usage_limit=1` coupon stayed burned forever by an order that never
completed (a place-then-cancel loop could exhaust any limited coupon, and
a per-user coupon was consumed for a customer who never got the
discount). New `release_coupon_for_order` decrements `used_count` under
the same coupon row lock `redeem_coupon` takes and deletes the redemption
row, which also keeps the coupon analytics (joined through redemptions)
from counting cancelled orders. This was already recorded as "noted, not
fixed" in F49; this pass confirmed it was still reachable through the
normal cancel endpoint. Medium — the admin coupon API accepted a 500%
discount, a `per_user_limit` of 0 (which makes `count >= per_user_limit`
true for everyone and silently bricks the coupon), and a negative
`usage_limit`, all with a 201; `CouponCreateIn`/`CouponUpdateIn` now bound
`value`, `min_order_value`, `usage_limit` and `per_user_limit`, and a
percent coupon cannot exceed 100. Low — coupon codes were exact-match, so
`festive10 ` never reached `FESTIVE10`; new codes are stored
normalized (stripped, upper-cased), every lookup compares `UPPER(code)` so
a coupon created before this rule still resolves, a code differing only in
case is rejected as a duplicate, and applying a coupon to a cart stores
the coupon's canonical spelling. Low — `coupon_redemptions.order_id` was a
plain nullable string with a stale "FK added once orders exist (WP06)"
comment; now a real, indexed foreign key to `orders.id`. One migration
(`a73c5e1d9f04`): nulls any pre-existing orphaned `order_id` first so the
constraint can be created on a database that already holds such rows,
then adds the index and constraint; applied, rolled back and re-applied
against real Postgres. 25 new tests in `test_orders_payments_pentest.py`;
disabling the cancel hook was confirmed to fail exactly the four
wallet/coupon tests that should fail before the hook was restored.
805 backend tests pass. No frontend changes this round. Verified live
against the real API, Postgres and Redis as a real customer: coupon
creation with a 500% value, `per_user_limit=0` and `usage_limit=-5` all
got a real 422; a coupon created as ` lv73once ` was stored as
`LV73ONCE` and applied from a lowercase, space-padded code; redeeming
₹200 of a ₹300 wallet left ₹100, and cancelling through `POST
/orders/{id}/cancel` put the wallet back to ₹300, dropped the coupon's
`used_count` to 0, and let the same coupon be applied again; all
self-created rows (including their `cod_remittances`, `wallet_ledger`,
`cart_items` and `addresses` dependents) cleaned up, zero left behind.

**Follow-up.** The gap this section originally flagged — cancelling a paid
order does not refund the captured payment — is closed in F74.

## Architecture notes (Phase F74 — Cancelling a paid order refunds the captured payment)

The gap F73 flagged and left for a product decision: cancelling a *paid*
prepaid order (or a COD order's paid token advance) restocked and
cancelled it but kept the captured money — `self_service_cancel` lets a
shopper cancel a CONFIRMED order until the configured cutoff, staff can
cancel through the admin status route, and neither called the gateway.
Decision taken: refund through the gateway to the original payment
method, the same channel returns already use for prepaid orders. New
`refund_captured_payment_on_cancel` runs *before* the cancellation, from
both entry points (customer cancel and the staff status route), and is
ordered deliberately: the transition is validated first, so an illegal
cancel (a shipped order) 409s without ever sending a refund; the gateway
call happens with nothing else pending, so an unreachable gateway (502)
leaves the order paid and open for a retry instead of cancelled with the
money still held; and once the gateway succeeds the payment is marked
REFUNDED and committed immediately — the same rule
`returns/service.py::resolve_return` follows — so a later failure in the
cancel (audit write, dropped connection) can never let a retry send a
second refund. The Payment row is locked and re-read so two concurrent
cancels can't both refund, and a captured payment with no gateway
available fails closed (503) rather than cancelling without refunding.
Only the gateway-captured amount is refunded here; wallet balance
redeemed at checkout is still returned by F73's `_release_order_holds`,
so a partly wallet-paid order gets each portion back through its own
channel. The cancellation's status-log note records the refund amount and
the gateway's refund id, and the customer gets the existing "refund
processed" notification after commit. A closely related hole found while
tracing this: F70's auto-expiry cancels an unpaid order at 30 minutes,
but a shopper who then paid at minute 31 had their payment recorded as
PAID on a cancelled order — the store kept money for an order that would
never ship. `handle_webhook_event` now refunds a capture that lands on a
CANCELLED order straight back through the gateway; if the gateway is
unreachable the error propagates before commit, which also rolls back the
webhook's dedupe row, so Razorpay's own retry re-delivers it rather than
the refund being dropped. 8 new tests in `test_cancel_refund.py`; both
fixes were disabled in turn and confirmed to fail exactly the four tests
that should. 813 backend tests pass. No migration, no frontend changes.
Verified live against the real API, Postgres and Redis using the real
`RazorpayGateway` class: a real HMAC-signed capture confirmed a prepaid
order; cancelling it as the customer and as staff, with Razorpay
unreachable from this sandbox, both returned a clean 502 and left the
order confirmed and paid; an unpaid order still cancelled normally; and a
signed capture arriving on a cancelled order returned 502 with no
webhook-log row left behind (so it stays retryable). The one thing this
sandbox cannot show is a *successful* real refund — that needs live
Razorpay keys — so the success path is covered by the fake-gateway tests
only. All self-created rows cleaned up, zero left behind.

## Architecture notes (Phase F75 — Auth/session, frontend and deployment pentest: six findings fixed)

The first dedicated pass over the auth surface and the deployment posture,
found by reading the code rather than from earlier module rounds. High —
Google sign-up could take over someone else's phone-only account:
`complete_google_signup` accepted any phone number, and when a guest or
WhatsApp customer row already existed for it, attached the Google email to
that row and marked it verified, handing the caller that customer's order
history, saved addresses and wallet balance without ever proving they
control the number (a brand-new row for an unproven number was nearly as
bad — the real owner's later OTP login would land in the squatter's
account). Completing sign-up now requires the OTP sent to that number, the
same proof OTP login demands; the signup token is only spent once the code
is right, so a typo doesn't force a fresh Google sign-in, and a concurrent
double-submit of one token is refused. `_consume_otp` is now the single
shared check behind both OTP login and this. The login page's Google step
gained the matching "Send Code / enter code" stage. Medium — customer
refresh tokens never rotated and could not be revoked: refresh issued a new
pair but left the presented token valid for its full 30 days, and customers
had no logout endpoint at all (only staff did, since F55), so a leaked
token could not be killed early. Customer refresh now mirrors staff:
single-use rotation, a blacklisted refresh token gets the same 401 as an
invalid one, and new `POST /customers/logout` revokes the access token and
the supplied refresh token; `useCustomerStore.logout` now calls it (clearing
local tokens whether or not the call succeeds). Low — wrong-OTP guessing:
each code allows 5 tries and a phone can request 3 codes per 10 minutes, but
a fresh code re-armed the budget, with no ceiling over a longer horizon; a
per-phone counter of *wrong* submissions (10 per hour, reset on a correct
one) now blocks further attempts, even with a valid code, until it expires.
Low — two unsafe configurations booted silently: identical customer and
staff JWT secrets (which would let a customer token verify as a staff
token — the RBAC-4 boundary rests entirely on the secrets differing) and an
unset `CORS_ORIGINS` in staging/production (which quietly falls back to
allowing `http://localhost:3000`); `Settings` now refuses both at startup.
Medium — no security headers anywhere: the API now sends
`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy` and
`Permissions-Policy` on every response (HSTS in production only, since it
would pin browsers to HTTPS for localhost in development), and the Next app
sends the same set plus an *enforced* Content-Security-Policy limited to
`frame-ancestors 'none'`, `base-uri 'self'`, `object-src 'none'` — the
admin panel can no longer be framed by another site. The full resource
policy (`default-src` and the Razorpay, Google Sign-In, Cloudinary and Maps
allowances) ships as `Content-Security-Policy-Report-Only` deliberately:
Next needs inline scripts, and enforcing an untested policy risks breaking
checkout. Watching it across the storefront's main pages logged only the
seeded placeholder images from `picsum.photos` / `images.unsplash.com`
(real product images are Cloudinary) and `unsafe-eval`, which only Next's
dev mode uses; promote it to enforcing after watching the real checkout and
Google sign-in flows.

**Not done, by design — customer/staff tokens still live in
`localStorage`.** Moving them to httpOnly cookies would remove the "any
script injection reads the token" exposure, but it is an API-client and
CORS/cookie-domain redesign (the storefront and API are different origins),
not a patch, and getting it wrong breaks login. The exposure is mitigated
rather than removed: no XSS was found (the only
`dangerouslySetInnerHTML` is a fixed theme script), and the enforced
`frame-ancestors`/`object-src` plus the coming full CSP narrow what a
script injection could do. Left as a documented trade-off pending a
decision. Also untested and left alone: whether two beat scheduler
processes could overlap a scheduled job (no lock exists).

17 new tests in `test_auth_session_pentest.py` plus updates to
`test_customer_google_oauth.py`; the Google phone-proof and refresh
rotation fixes were disabled in turn and confirmed to fail exactly the four
tests that should. 830 backend tests, `tsc --noEmit` and `eslint` (zero
warnings) pass. No migration. Verified live against the real API, Postgres
and Redis as a real customer: a real OTP login; refreshing once worked and
replaying the spent refresh token got 401; logout returned 204 and the same
access and refresh tokens were then both refused; a Google completion with a
guessed code got 400 and left an existing guest customer's email untouched,
while the real code succeeded; the running API and Next dev server both
served the new headers; and the login page still rendered and worked in a
real browser with no page errors. (In that live run the per-code attempt
limit tripped before the new per-phone ceiling, so the ceiling itself is
covered by the unit tests; the live run confirmed its counter exists with a
real one-hour TTL.) All self-created rows cleaned up, zero left behind. One
slip caught on the way: an over-broad edit to the login form removed the
ordinary phone-OTP UI, which ESLint flagged as unused handlers; the file was
restored from git and the edit redone anchored inside the Google block only.

## Architecture notes (Phase F76 — Background jobs, Razorpay/WhatsApp edges and Redis outages: seven findings fixed)

The last cross-cutting items: the scheduled jobs, the two external
integrations, and what happens when Redis is down. High — abandoned-cart
reminders repeated forever: stamping `last_reminder_sent_at` also bumped
`carts.updated_at` (its `onupdate`) a hair later, so the "already reminded
since this cart last changed" test (`last_reminder_sent_at >= updated_at`)
was never true and an idle cart nobody touched was re-messaged on every
daytime scan (confirmed by a failing test; no earlier test ran the scan a
second time after time had passed). The scan now claims each cart with one
conditional `UPDATE ... WHERE last_reminder_sent_at IS NULL OR
last_reminder_sent_at < updated_at` *before* sending, pinning `updated_at`
so only a genuine shopper edit re-arms the cart, and gives the claim back if
the enqueue fails. The same claim closes the overlap case: two scheduler
processes, or a slow scan still running when the next fires, previously both
read the same carts as never-reminded and both sent. High — a late
`payment.failed` webhook overwrote a paid payment (it set FAILED
unconditionally, and Razorpay routinely sends a failure for a first attempt
plus a capture for the retry, in either order); the confirmed order was left
with a "failed" payment and cancelling it skipped F74's refund, which only
refunds PAID payments. Only an unsettled payment can be marked failed now,
and a capture event for an already REFUNDED/PARTIALLY_REFUNDED payment (a
re-delivery with different bytes, past the byte-hash dedupe) is ignored
instead of re-entering the confirm branch and sending a second refund on a
cancelled order. Medium — every Razorpay failure was reported as "could not
reach the gateway — try again shortly", including permanent rejections
(confirmed live: a real 401 came back as that message), so an order Razorpay
refuses to refund stayed stuck behind it after F74. Errors are now
classified: network, timeout, 5xx, 408 and 429 stay a retryable 502;
401/403 (wrong keys) is a 503 "not configured correctly"; any other 4xx is a
409 "rejected — contact support" with Razorpay's own description logged; and
a 400 saying the payment is already fully refunded counts as done. Medium —
refunds were treated as complete when merely accepted: Razorpay usually takes
a refund request as pending and settles later, and nothing listened for the
outcome. `refund.failed` now puts a cancellation refund's payment back to
PAID (a PAID payment on a CANCELLED order is the visible "needs a manual
refund" state), adds an order-history note and logs loudly;
`refund.processed` is acknowledged; a failed *return* refund (matched by its
gateway refund id) is noted but its staff-owned Return row is left alone;
`payment.authorized` is logged as a warning since only `payment.captured`
confirms an order; and order creation now sends `payment_capture: 1` so
auto-capture is requested explicitly. Medium — a Redis outage was a raw 500
on every login, OTP request and signed-in page. Those checks correctly stay
fail-closed, but a `RedisError` handler now returns a clean retryable 503
with `Retry-After` (registered for `RedisError`, not the base `Exception`, so
it runs inside CORS); the product-listing cache degrades to a miss instead of
failing catalog reads; and order placement's rate limit fails open, since
refusing every order because a counter store is down costs far more than the
few hoarding orders an outage window could let through (the F70 expiry job
still releases them). Low — unset WhatsApp credentials produced an "Illegal
header value b'Bearer '" httpx error, logged as a network failure and
retried three times (now a non-retryable `WhatsAppNotConfiguredError`), and
the template language was hard-coded to `en` (now
`WHATSAPP_TEMPLATE_LANGUAGE`; per-customer Tamil is deliberately not sent,
since it needs a separately approved template per language).

Two existing tests that pinned the old blanket-502 behaviour were updated to
the new contract (a 401 is now a 503). 27 new tests in
`test_ops_resilience_pentest.py`; the reminder claim and the payment-failed
guard were disabled in turn and confirmed to fail exactly the three tests
that should. 857 backend tests pass. No migration, no frontend changes.
Verified live against real Postgres and a real Redis outage: an untouched
idle cart got exactly one reminder across four scans (`[1, 0, 0, 0]`); with
Redis actually stopped, an OTP request returned 503 with `Retry-After: 5`
while the catalog and health endpoints kept returning 200; test rows cleaned
up, zero left behind. A *successful* real Razorpay refund or WhatsApp
delivery still needs live credentials and is covered by fakes only.

## Architecture notes (Phase F77 — Frontend tests, SEO metadata and error/not-found boundaries)

A frontend review rated the storefront ~6.5/10; the three weaknesses that
were cheap and safe to close are closed here. A correction to that review:
product pages **already** had `generateMetadata` (title + description);
what was missing was everything around it.

- **SEO.** The root layout now sets `metadataBase`, a `%s | Kovilpatti
  Silks` title template and OpenGraph/Twitter defaults. The PDP adds a
  canonical URL and an OpenGraph image; the PLP titles a category by its
  real name and marks search results, sorts, facet filters and later pages
  `noindex, follow` (only the bare listing and a single category are
  indexable); CMS pages, contact and home get titles/canonicals. Account,
  admin, cart, checkout and login are `noindex, nofollow` — `account/layout.tsx`
  is now a thin server wrapper around the client `AccountShell`, so it can
  carry metadata. New `robots.ts` (blocks the private areas) and
  `sitemap.ts` (static pages + every product, paged 100 at a time, + the
  published CMS pages; tolerates a backend outage by serving the static
  entries). New env var `NEXT_PUBLIC_SITE_URL` (public origin; falls back to
  localhost — **set it in production**, or canonicals and the sitemap point
  at localhost).
- **Boundaries.** Root and shop `not-found.tsx`, shop and admin
  `error.tsx`, `global-error.tsx` (own `<html>`/`<body>`, inline styles), an
  admin `loading.tsx`. Next 16 passes error boundaries `retry`, not `reset`.
  The raw error message is never rendered, only `error.digest`.
  **There is deliberately no shop `loading.tsx`:** adding one made a
  missing product return HTTP 200 (streaming commits the status before
  `notFound()` runs), i.e. a soft 404 — caught by the new e2e test and
  removed.
- **Tests.** Vitest + Testing Library (`npm test`, 30 tests): token
  storage and per-audience isolation, customer auth (OTP, Google signup
  requiring a proven phone, logout clearing storage even if the server call
  fails), `LoginForm` (OTP and Google OTP steps), error-message extraction,
  PLP URL building, formatting, robots and sitemap (including paging and
  API-down behaviour). Four deliberate breakages (logout not clearing, the
  Google OTP step skipped, `/admin` dropped from robots, sitemap paging
  removed) each failed the tests that should. Playwright e2e (`npm run
  test:e2e`, 8 specs; see `e2e/README.md`): titles/canonicals/noindex, real
  404 status, robots/sitemap, customer login gating, admin login + orders,
  and a guest adding to cart and placing a COD order, all green against a
  real backend on a throwaway database (`backend/scripts/e2e_seed.py`,
  which refuses staging/production). The database was dropped afterwards.

**Not done in this pass:** the oversized pages (coupons ~750, settings ~630,
checkout ~610 lines) are not split; most pages are still client-rendered;
tokens still live in `localStorage`; the full CSP is still Report-Only;
Tamil exists only for products and CMS pages; accessibility is partial; the
e2e specs are not wired into CI (they need a seeded backend) and cover no
Razorpay path.

## Architecture notes (Phase F78 — Closing the frontend gaps F77 left open)

F77 ended with an honest list of what it did not do. This phase works through
it. Each item below says what changed, how it was proven, and what is still
not true.

**1. Playwright in CI, and a Razorpay path.** `scripts/e2e-stack.sh` boots a
throwaway database, the backend, a fake Razorpay (`backend/scripts/fake_razorpay.py`)
and the production frontend build, then runs the specs; the new `e2e` workflow
runs it with Postgres/Redis service containers, and the frontend workflow now
also type-checks and runs the unit tests. The backend gained
`RAZORPAY_API_BASE_URL`, which **config validation refuses in staging and
production** (a fake gateway cannot be wired into a real deployment). The
prepaid specs stub Razorpay's hosted `checkout.js`, play the signed webhook
themselves, and prove: the widget opens with the backend's gateway order; the
browser's success callback alone does **not** confirm the order, only the
signed webhook does; a short capture does not confirm; a forged signature is
400; dismiss and failure show Retry. Disabling the amount check was confirmed
to fail the matching spec. Along the way: the CI frontend `npm audit` step
would have gone red on a critical Next.js advisory (`next/og`, which we do not
use) — upgraded to 16.3.8; vitest 5. **Still not real:** the fake and the
stubbed widget prove our side of the contract, not Razorpay's. One real
sandbox payment still needs real keys.

**2. Full CSP enforced.** The full resource policy is now the enforced
`Content-Security-Policy` on production builds; `CSP_REPORT_ONLY=1` is a
no-code-change kill switch. Every e2e spec fails on any CSP violation, and a
dedicated spec proves an unlisted script host and connect origin are really
blocked. **Honest limit:** `script-src` keeps `'unsafe-inline'` because Next
inlines its hydration payload on statically rendered pages and a nonce would
force every page dynamic; the policy still blocks third-party script hosts,
framing, plugins, `<base>` and form hijacking and restricts where data can be
sent. Razorpay and Google Sign-In are allowed by host and are exercised only
against stand-ins — confirm both once on staging.

**3. Sessions are httpOnly cookies, not `localStorage`.** Backend: opt-in
cookie mode (`X-Auth-Mode: cookie`) on every token-issuing endpoint — an
httpOnly access cookie, a refresh cookie scoped to the auth endpoints (never
sent with page navigations), and a plain indicator cookie. Cookie-authenticated
writes need a custom CSRF header and an allow-listed `Origin`/`Referer`;
`Authorization`-header callers and the body-token behaviour are unchanged (all
existing tests untouched). A cookie that fails CSRF on a guest-capable endpoint
acts as a *guest*, never as the account. Refresh rotates, a failed refresh
clears the cookies, logout revokes and clears even if the access token is
already dead. Frontend: the browser calls its own origin (`/api/v1/*`,
proxied by `next.config.ts`; production nginx routes `/api/` straight to the
API — `deploy/nginx.conf`), no script can read a token, and legacy
`localStorage` tokens are purged (existing sessions sign in once more).
13 backend tests (four deliberate breakages each caught), client refresh
tests, and e2e specs proving the cookie flags, that nothing token-like is
reachable from page script, silent refresh, a dead session, logout revocation
and CSRF refusal. **Deployment requirement:** `NEXT_PUBLIC_SITE_URL` and the
shop domain in the backend's `CORS_ORIGINS` (the CSRF check compares the
browser's Origin to that list). Guest cart tokens are still in `localStorage`
(a guest cart capability, not an account credential).

**4. More of the app is server-rendered.** `proxy.ts` guards `/account` and
`/admin` before any page code runs; `serverGet` forwards the access cookie from
server components; an expired token goes through `/session/refresh`, a tiny
client bridge that refreshes via the browser (the refresh cookie never reaches
page requests) and returns the visitor — with a loop guard and an
open-redirect-proof return path. Account orders, wallet, order detail,
wishlist, addresses and profile, the admin shell, dashboard and orders queue
now arrive with their data in the HTML (an e2e spec reads the raw HTML to
prove it); interactive parts stay client views seeded with server data.
Viewer-dependent date formats are pinned to IST (they would otherwise differ
between server and browser). The e2e fixture now also fails on hydration
errors and uncaught exceptions. **Still client-rendered:** cart and checkout
(guest cart token is browser state), the other 15-odd admin pages, and the
data-request page. This is "more", not "most".

**5. The three oversized pages are split.** checkout 610 → 68 lines
(`useCheckout` hook + six components), coupons 748 → 211, settings 633 → 52.
Behaviour-preserving: e2e specs for coupons (create/edit/disable/search),
settings and signed-in saved-address checkout were written and passing
**before** the split. **Not done:** reviews (535), staff (474), audit-log (463)
and marketing (435) are the next largest and untouched.

**6. Tamil interface.** Language cookie (`fs_lang`, set by a header switcher or
a shared `?lang=ta` link that `proxy.ts` converts to the cookie), typed message
catalogs (`src/lib/i18n/messages/`, ~380 strings, Tamil typed against English so
a missing key fails the build; a test checks parity and placeholders), Noto
Sans Tamil self-hosted, `<html lang>` follows the language. Translated: header,
footer, home, listing/search, product page, cart, checkout (including payment
states), login, account area, contact, CMS pages and error pages. The backend
now localizes **listing and search product names** too (`?lang=`, English
fallback per product, cache-safe). An e2e test fails if any English catalog
sentence is visible on a Tamil page, a guest completes a COD order entirely in
Tamil, and axe passes in Tamil. **Not translated:** the admin panel (English by
design), text that comes from the backend as English (stock warnings, coupon
validation messages, low-stock text, API error details), and user/admin
authored content with no Tamil version. The Tamil copy was written without a
native-speaker review — **have one read it before launch**.

**7. Accessibility, driven by axe.** axe-core (WCAG 2.1 A/AA) runs in the e2e
suite on every main storefront, account and admin screen, in light and dark
themes, plus keyboard checks. It found and this fixes: colour-contrast
failures (three tokens darkened; panels that must stay dark in both themes no
longer use `bg-ink`, which turned light with white text in dark mode), invalid
`aria-pressed` on links, unlabeled controls, an empty-state `<p>` inside a
`<ul>`. Added: skip-to-content links, a visible focus ring, reduced-motion
support. **Honest limit:** automated rules cover only part of WCAG. Not
verified here: real screen-reader behaviour, focus order in every flow,
zoom/reflow at 400%, and the Razorpay/Google widgets' own accessibility.

## Architecture notes (Phase F79 — UI polish from a screenshot review)

A review of the running app (desktop, mobile, dark, Tamil, admin) found these
and they are fixed: the home hero now adapts to how many banners/categories
exist instead of leaving a half-empty row; decorative panels and missing
product photos use a quiet woven texture and a garment mark instead of flat
grey blocks and bare text; disabled primary buttons read as inactive rather
than faded; Tamil text no longer inherits Latin letter-spacing, uses a Tamil
serif for headings (Latin text keeps Cormorant) and more line height; the
mobile header is one tidy row plus a full-width search; the product page has
an assurances block (cash on delivery, 7-day returns, direct sourcing,
WhatsApp support) filling the previously empty column; the admin chart shows
an honest empty state. Two suspected problems (admin sidebar height, a chart
tooltip) were screenshot artifacts and were left alone. Verified with
screenshots and the full 53-spec e2e suite (axe included). A review of this
kind uses seeded sample data; real photography will matter more than any of
these changes.

## Architecture notes (Phase F80 — Admin and staff UI pass, plus the storefront's remaining screens)

Driven by a second screenshot review (admin owner + staff, then cart/checkout/
contact/product list on desktop and phone).

- **Staff no longer lands on errors.** `AdminShell` shows `OwnerOnlyNotice`
  instead of an owner-only page (`isOwnerOnlyPath` in `lib/admin/nav.ts`, the
  same list the sidebar hides), so no owner-only request is made just to be
  refused. The API's `require_owner` is unchanged and still the real gate.
- **A real staff dashboard.** New `GET /staff/workload` (any staff;
  `StaffWorkloadOut`): orders to pack / packed / out for delivery, pending
  returns, reviews to moderate, unread messages, out-of-stock count and the
  low-stock list. Counts and stock only — a test asserts no revenue/amount key
  can appear. Server-rendered like the owner dashboard.
- **One way to show money and dates.** `formatInr` shows whole rupees cleanly
  and always two decimals for paise (no more `₹18,893.7`); `formatDate`,
  `formatDayMonth`, `formatDateTime` are pinned to Asia/Kolkata and replace ~25
  ad-hoc `toLocale*` calls across the admin; `paymentTypeLabel` replaces raw
  `cod`.
- **Revenue is labelled, not reconciled away.** The dashboard and the monthly
  chart use order totals (incl. GST); the Reports headline, average order value
  and category donut use product sales (excl. GST). Both are legitimate; each
  figure now says which it is (`StatCard` gained a `hint`). "Top selling" is
  marked all-time.
- **Topbar search searches the page you are on** (orders / customers /
  products, placeholder says which) via `?q=`; before, it pushed
  `/admin/customers?search=` which that page never read, so it did nothing.
  Orders, Customers and Catalog read `?q=` through `useUrlSearch`.
- **Charts** draw at their real width (they were a fixed 640-unit SVG scaled to
  ~6px labels on a phone), have gridlines and a value axis, ₹ tooltips, touch
  support, and use the brand colour. Axis labels use `compactNumber` (k / L /
  Cr): `Intl` compact notation prints en-IN thousands as "T".
- **Orders month filter** is a list of the last 12 months (the native month
  input shows `----- ----`). `monthBounds` was also wrong for anyone east of UTC
  (built dates through `toISOString`, so October began on 09-30); it is now
  built from calendar numbers and unit-tested.
- **Order detail** is two columns on wide screens, shows the CGST/SGST (or IGST
  for `inter_state`) split, "Guest customer" instead of the phone twice, and
  a humanised payment line. **New product** and **product edit** use the width.
  Product image tiles no longer overlap "Primary" with "Remove".
- **Native controls**: `color-scheme` follows the theme (date pickers, scroll
  bars), the file input's button is styled, uploads are a dashed drop area.
- **Admin sign-in** matches the storefront login (brand panel, show/hide
  password, Enter submits — it previously could not).
- **Storefront, from the phone screenshots**: the product-list filters took the
  first screen on a phone — they now collapse behind a "Filters (n)" button
  (`FiltersDisclosure`; Tamil strings added); the checkout State `<select>`
  made the whole page scroll sideways; the Contact form's required `*` sat on
  its own line.

Tests: backend +2 (919); unit +12 (format, nav, months; 76 total); e2e +13
(66 total): staff dashboard and owner-only notices, topbar search per page,
phone-width no-sideways-scroll on storefront/checkout/admin, filters collapse
on phone and stay open on desktop, axe on the new screens. `e2e_seed` now also
creates `e2e-staff@example.com` (same password as the owner).

Still not "10": real product photography (the screenshots use generated
swatches), a native-speaker review of the Tamil strings, and testing on real
phones and Safari are not things code can supply.

## Architecture notes (Phase F81 — Peacock teal and copper palette)

The brand colours had always been "a starting palette" defined once as CSS
tokens, so the change is the token values in `src/app/globals.css` plus the few
hard-coded gradient stops. Four candidates (emerald, indigo, plum, teal) were
previewed live on the running site before choosing.

- Light: ivory-grey `#F5F8F7` background, teal `#0E6B73` accent (about 6:1 on
  white), `#0F2A2E` dark panels, copper `#E8A261` for accents on those panels.
- Dark: `#0E1A1C` background, lighter teal `#3FB3BC` accent with dark text on it.
- Success/warning/danger colours are unchanged. The Razorpay checkout theme
  colour and the home page's remaining gradient stops follow the new palette.
- No component changed: the e2e axe checks (light, dark, Tamil) still pass, so
  contrast held.

## Architecture notes (Phase F82 — Fixes from the full-UI rating)

Eight issues found in a fresh 17-screenshot review (storefront, owner, staff,
phone):

- **Checkout** printed "Total" twice. The order-total line and wallet deduction
  now appear only when wallet money is used; otherwise the final line is the
  total.
- **Customers page** said "Total customers 0" beside a table of three, because
  that figure only counts signed-up accounts. Relabelled "Registered customers"
  (with a hint), "New sign-ups", "Buyers (incl. guests)", "Repeat buyers".
- **Guests** showed as bare phone numbers in name columns. `CustomerName`
  renders "Guest · +91…" (and `isPhoneLike` in `lib/format.ts`) across orders,
  dashboard, returns, COD and customers.
- **COD orders** showed an amber "Pending" payment pill. Unpaid COD is normal,
  so it now reads a neutral "Due on delivery". The orders filter also shows
  "Cash on delivery" instead of `cod`.
- **Phone header** wrapped onto two rows on the cart page and in Tamil. Below
  `sm`, Sign in and Cart are icons (labels kept for screen readers via
  `sr-only sm:not-sr-only`) and the cart badge sits on the icon.
- **Admin orders on a phone**: status tabs scroll in one row; search is full
  width.
- **Raw values and wording**: "Customers can cancel — until the order is
  packed" instead of `packed`; capitalised role under the staff name; "Sep" not
  en-IN's "Sept" in every date helper; "Recent orders / Order / Amount / View →"
  on Reports; no stray "—" before "No published reviews yet".
- **Contact page** side column now shows the store address when set and links
  to order tracking, returns and shipping, instead of two lines of filler.

Tests: unit +2 assertions groups (Sep, phone-like names); e2e +3 (header stays
one row with a cart badge and in Tamil, checkout total shown once, guest/COD
wording in the orders table).

## Architecture notes (Phase F83 — Account pages, Tamil and dark-mode admin review)

From a screenshot pass over the screens not reviewed before: the customer
account area (English, Tamil, dark, phone), Tamil across the storefront, and
every admin page in dark mode.

- **Customer order page** now shows the delivery address, payment method,
  courier and tracking number (the API already returned them; the page never
  showed them), the CGST/SGST or IGST split, wallet money used, and "Placed …".
- **Dates on account pages** use the shared helpers, now locale-aware
  (`formatDate(value, locale)` etc. in `lib/format.ts`): "2 Oct 2026, 9:15 am",
  not "2/10/2026, 9:15:11 am"; Tamil uses ta-IN.
- **Addresses typed at checkout** are saved as "Home" (was "Checkout"), and the
  first one becomes the default (`orders/service.py`).
- **Account menu on a phone** is a compact profile row and a one-line,
  swipeable menu, so the opened page starts on the first screen.
- **Policy-page links** (footer, Contact quick links) appear only for pages the
  owner has written, via a new public `GET /pages` (slug list). They were 404s
  on a store that had not added them; an empty Company column is hidden.
- **Unknown addresses** render the 404 inside the shop layout (header, search,
  footer) instead of a bare page.
- **Price filter** has short visible Min/Max labels with ₹ in the box; the
  Tamil placeholders were clipped to a letter.
- **Audit log** shows actions and resource types as words ("Login success",
  "Policy page") and a short id once, instead of the full id twice.
- **Admin order detail**: unpaid COD reads "due on delivery" / "awaiting cash
  collection" rather than "pending".

Not changed: product names, banner titles and wallet reasons stay in whatever
language the owner wrote them; state names stay English (they are also the
stored address values).

Tests: backend +2 (address label/default, page slug list; 921 total); e2e +5
(`account.spec.ts`: order page details and readable dates, tracking after the
courier is assigned, "Home" address label, phone account menu, footer policy
links, 404 with header) and one i18n assertion updated for the new footer.
73 e2e specs pass.

## Architecture notes (Phase F84 — Three small admin UI items)

- **Customers list** no longer shows "Guest" in both the Name and Status
  columns: a customer with no name reads "No name given"; the Status column keeps
  "Guest".
- **Admin Orders on a phone**: the five status tabs now fit one row down to a
  360px-wide screen (tighter padding and 11px text below 400px); the row still
  scrolls as a fallback on anything narrower.
- **Settings**: `ViewField` shows a muted "Not set yet" for an empty value
  instead of a bare dash (GST number, store address, bank name, IFSC, account
  number). A pincode with no area name reads "No area name".

Tests: e2e +3 (no repeated "Guest", status tabs fit with no horizontal scroll at
360px, "Not set yet" shown and no bare dashes); the phone-width layout specs now
run at 360px instead of 390px.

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
- [x] **F5 — Account**: login (email + phone OTP, one form), an
      auth-guarded `/account` section (profile edit + marketing consent,
      addresses CRUD, order history/detail with self-cancel and
      return/exchange requests, read-only wallet statement, wishlist
      list, DPDP data export/deletion requests), and the wishlist heart
      wired into the PDP. Verified against a live backend: registered a
      customer, placed and advanced a real COD order through staff
      status transitions to `delivered`, then drove the full flow in a
      real browser — email login, profile edit, add an address, cancel
      a still-cancellable order, submit a return on the delivered one,
      wishlist add/remove from the PDP heart, view a staff-issued wallet
      credit, file a data export request — with zero console errors.
      Surfaced and fixed two real, previously-latent bugs along the way
      (a CORS trailing-slash bug in the backend, and a hydration-timing
      redirect race in the account guard) — see the architecture notes
      above.
- [x] **F6 — Admin Foundation & Fulfillment**: staff login
      (`/admin/login`), a role-aware auth-guarded admin shell
      (`/admin/*`), a dashboard that shows the real owner-only reporting
      summary to an owner and a fulfillment shortcut to staff, the order
      fulfillment queue (filter by status/payment type/date range/
      pincode) and detail page (status transitions restricted to real
      next states, courier assignment, invoice/packing-slip/
      shipping-label downloads), and owner-only team management (list,
      add, change role, activate/deactivate). Verified against a live
      backend with two real staff accounts (owner + staff): logged in as
      each, walked a real order from `confirmed` through `packed` →
      courier-assigned → `shipped`, downloaded and byte-verified a real
      invoice PDF, and confirmed the dashboard/nav/team page all differ
      correctly by role — including a staff account hitting the
      owner-only team page directly and getting a graceful denial, not a
      crash. Found and fixed a real backend gap along the way (`OrderOut`
      had no customer/shipping-address fields at all) — see the
      architecture notes above.
- [x] **F7 — Catalog Ops & CRM**: catalog management (categories,
      products, variants, stock adjustment, image upload, CSV
      import/export — an admin-only product list that, unlike the
      public PLP, can actually find a deactivated product) and CRM
      (customer list/detail with order history and a wallet statement,
      owner-only wallet credit/debit). A split of the originally-planned
      "F7 — Admin Operations" — see the architecture notes above for
      why. Verified against a live backend with two real staff accounts
      (owner + staff): created a category and a product with two
      variants, edited price and stock, deactivated it and confirmed it
      only surfaces under an explicit "inactive" filter (never the
      default view), attempted an image upload against this
      environment's real (credential-less) Cloudinary account and
      confirmed the failure surfaces as a clean error rather than a
      crash, exported and inspected the real catalog CSV, and searched
      and opened a real customer's detail page — confirming a staff
      account sees the wallet statement but never the adjustment form,
      which only an owner gets. Surfaced and fixed two real backend
      bugs along the way (the public PLP endpoint hiding inactive
      products from staff too, and an unhandled-exception response
      losing its CORS header entirely) — see the architecture notes
      above.
- [x] **F8 — Fulfillment Support (Logistics, Returns, Reviews)**: COD
      cash reconciliation (pending → collected → remitted, with a real
      discrepancy state), the returns/exchange queue (approve with a
      refund type or reject, enriched with product/customer context
      from the admin orders list), and review moderation (approve/
      reject, enriched with product names from the admin catalog
      list). No backend changes needed this phase — the first F-phase
      without one. Verified against a live backend: walked a real COD
      order from pending through an accidental discrepancy (an amount
      typo while testing) to a corrected remittance, approved a real
      return request and confirmed the customer's wallet was credited
      the exact line-item total via the correct default refund type,
      and approved a pending review and confirmed it went live on the
      public PDP with the right rating and fit-feedback aggregate.
      `tsc --noEmit`, `eslint`, and a clean production build all pass;
      backend suite unchanged at 298 passed.
- [x] **F9 — Content, Compliance & Marketing**: banner and static policy
      page management (`require_any_staff`), the DPDP data export/
      deletion request queue, sales/returns reporting with CSV/XLSX
      export, and WhatsApp broadcast messaging — the last three all
      `require_owner` and added to the nav's owner-only section
      alongside Team. No backend changes needed this phase either (the
      second in a row). Verified against a live backend: created and
      toggled a banner, created and edited a policy page, exported a
      real pending data request to a genuine JSON profile dump and
      confirmed it moved to `completed`, rejected a pending deletion
      request with a note and confirmed the `rejected` state, viewed
      sales/returns reports against real seeded orders/returns and
      downloaded real CSV/XLSX exports, and dispatched a broadcast
      through to a real `scheduled` state (correctly not `sent`, since
      no Celery worker runs in the verification environment — the
      backend's own two-step draft/dispatch design, not a bug).
      `tsc --noEmit`, `eslint`, and a clean production build all pass;
      this completes the three-way split of the original "Admin
      Operations" phase (F7 Catalog Ops & CRM, F8 Fulfillment Support,
      F9 Content/Compliance/Marketing).
- [x] **F10 — Coupon Admin & Store Settings**: not part of the original
      plan — added after a direct status review found two real backend
      capabilities with no frontend at all. Coupon CRUD
      (`require_any_staff`, in the staff-visible nav) and store
      settings/serviceable pin codes/payout bank details
      (`require_owner`, owner-only nav). Bank details are a
      deliberately write-only sub-form (`StoreSettingsOut` only ever
      returns a masked account number). A real bug was found and fixed
      during live verification: the bank-details summary didn't
      refresh after a successful save because the child form never
      told its parent about the updated settings it got back — fixed
      by threading the result through an `onSaved` callback, then
      re-verified live. Verified against a live backend: created a
      flat and a category-scoped percent coupon (confirmed the
      `coupon_scopes` row directly in the database), toggled a coupon
      inactive, saved general settings and bank details and confirmed
      both in the database, hit a real 409 adding a duplicate pin code
      and confirmed it surfaced as a clean inline error, and added a
      genuine new pin code. `tsc --noEmit`, `eslint`, and a clean
      production build all pass.
- [x] **F11 — Audit Log Viewer**: closes the last identified
      backend-without-frontend gap, found by a systematic pass over all
      17 backend routers against the frontend's API clients.
      `GET /audit-log` (owner-only) — filterable by entity type/ID,
      paginated, staff names resolved via F6's `listStaff()`, each row
      expandable to a before/after JSON diff. Verified against a live
      backend using the real audit trail accumulated across every
      prior phase's own verification (25 distinct action/entity-type
      combinations from F6 through F10): confirmed the full list and
      an expanded diff render correctly, filtered by entity type and
      cross-checked the result against a direct API call, and
      confirmed pagination behaves correctly at the end of the list.
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
      With this, every backend capability has a wired, live-tested
      frontend.
- [x] **F12 — Home Page Redesign**: split `/` into a real marketing
      home page and moved the existing PLP to `/products`, updating
      every internal link that meant "go browse" (search form,
      category chips, cart/checkout's continue-shopping links). Hero
      is real active banners with an honest empty-state fallback; new
      arrivals' category pills and product grid are both live data;
      the "best offer" is a genuine current discount, not a countdown.
      Grew out of a design-canvas exploration first, then built for
      real — content the mockup had but the backend can't honestly
      back (a countdown deal, site-wide testimonials, an anonymous
      WhatsApp signup) was replaced with real equivalents or dropped
      rather than shipped as fabricated content. A real bug was found
      and fixed: with no `searchParams`, Next.js tried to statically
      prerender the page at build time against whatever backend was
      reachable during `next build`, which both broke a backend-less
      build and would have baked in stale data forever — fixed with
      `export const dynamic = "force-dynamic"`. Verified against a live
      backend: the no-banner fallback, then the real-banner path after
      activating one through the actual admin API and confirming the
      server-rendered HTML carried it; confirmed the discount section
      correctly hides when the only discounted product is inactive;
      checked phone width. `tsc --noEmit`, `eslint`, and a clean
      production build all pass.
- [x] **F13 — Exact Design Implementation**: the approved home page
      design built section for section — two-row header over a category
      strip, three-panel hero, full-bleed craft strip, deal of the
      month with a countdown, new-arrivals grid behind category pills,
      story banner, trust badges, testimonials, WhatsApp signup, and a
      four-column footer, with Cormorant Garamond as the display face.
      Held F12's line on honesty under a "make it exact" brief: the
      countdown runs to the real end of the month, testimonials are
      real approved reviews (section dropped when there are none, and
      no invented city under the name), and the signup form genuinely
      submits into the OTP flow via a new `phone` prefill on /login.
      Also shipped the public CMS page viewer (`/pages/[slug]`) that
      F12 flagged as a gap, which is what makes the story and footer
      policy links real. One regression found and fixed inside the
      phase: the new async shop layout made `next build` fetch the
      catalog while prerendering the static shop pages, so a
      backend-less build failed — proved it (exit 1), made the nav
      strip's fetch failure-tolerant, and re-proved the fix (exit 0).
      Verified live end to end at desktop and phone widths with zero
      unexpected console errors. `tsc --noEmit`, `eslint`, and a clean
      production build all pass.
- [x] **F14 — PDP Design Implementation**: the approved Figma product
      detail page built onto real catalog data — breadcrumb, gallery
      with arrows and a thumbnail strip, serif title with a rating that
      jumps to the reviews, colour-then-size selectors, collapsible
      size guide, fabric/care/delivery rows, related-products grid, and
      a reviews block with a rating summary panel. Held the honesty line
      again: no sold count, no per-star histogram, no review
      filters/votes and no buy-now, because nothing in the reviews or
      catalog API can back them. Colour swatches are painted only for
      names that resolve unambiguously (`lib/colors.ts`) — an unknown
      name gets a labelled chip, never a guessed dot — and the size
      guide parses the unschema'd chart JSON defensively or renders
      nothing. One polish issue found in the live render and fixed: an
      unrated product showed an empty "Not rated yet" panel next to the
      "no reviews" copy, so the summary panel is now conditional.
      Verified live against a backend seeded to hit every branch
      (variant-tracked pricing, low stock, discount badge, cm→in
      toggle, gallery stepping, guest add-to-cart) plus a thin product
      and a rated one, at desktop and phone widths with zero console
      errors. `tsc --noEmit`, `eslint`, and a clean production build
      all pass.
- [x] **F15 — PLP Design Implementation**: the approved E-Shop
      "Product Grid (Left Sidebar)" layout built onto the real
      `GET /products` filter/sort/pagination contract — a sidebar
      (nested category tree, price range, size, fabric, colour,
      in-stock/on-discount) beside a real result count, sort, a
      restyled grid, and numbered pagination. Fabric/colour filters
      needed real distinct-value data nothing exposed, so this phase
      adds a small honest backend endpoint (`GET /products/facets`)
      rather than guessing a checkbox list; size stays a fixed real
      apparel vocabulary. Wishlist and quick view now work from every
      card — `ProductListItemOut` gained a server-computed
      `default_variant_id` (the same "first in-stock, else first" pick
      the PDP already makes) so the wishlist heart has a real variant to
      act on, and quick view reuses the PDP's own `Gallery` and
      `PurchasePanel` in a dialog rather than a stand-in preview.
      "Compare" was deliberately not built — a whole missing feature,
      not a styling gap. Two real bugs found and fixed: `SortSelect`
      pushed to `/` instead of `/products` (a leftover from F12's home
      page split), and the shared href helper cleared `offset`
      unconditionally, which broke pagination by wiping out the very
      offset `Pagination` had just set. Quick view's dialog is portaled
      to `document.body` after live verification caught a real
      hydration error — rendered in place, it sat inside the card's own
      link and its "view details" link became an `<a>` nested inside
      that `<a>`. Verified live against a backend seeded with 30 extra
      products to actually exercise pagination and facet counts: fabric
      counts matched real result counts exactly, category+fabric
      composed correctly, price filtering worked, page 2 loaded with
      the right numbers, quick view and wishlist worked end to end,
      and an impossible filter combination showed the real empty state.
      Desktop and phone, zero console errors. `tsc --noEmit`, `eslint`,
      a clean production build, and the full 298-test backend suite all
      pass.
- [x] **F16 — Cart & Checkout Design Implementation**: the approved
      E-Shop cart/checkout pages restyled onto the real cart and
      checkout contracts. Cart: table layout with real thumbnails
      (`CartItemOut` gained `image_url`), coupon box, subtotal; dropped
      the design's share icon and "Update Cart" button (dead next to
      already-live quantity steppers). Checkout: the design's 3-step
      wizard doesn't exist here — no separate shipping step, no email
      or country fields, no order-notes column anywhere in the
      backend — so it's collapsed into the real single
      address→quote→payment→place flow. Found a real functional gap
      while reading the code: `/account/addresses`'s saved address book
      and the checkout API's `address_id` support already existed but
      were never connected — every checkout, even a returning
      customer's, meant retyping the address from scratch. Added the
      picker (default pre-selected and auto-quoted); zero new backend
      work, since the API already took it. Added a real fixed
      Indian-states dropdown in place of free text. Two real bugs found
      live and fixed, both inherited from the pre-existing checkout
      code: the tax-breakdown display checked `tax_type === "igst"`
      against a backend that only ever sends `"intra_state"` /
      `"inter_state"`, so every interstate order's IGST was silently
      mislabelled as CGST/SGST; and `handlePlaceOrder`'s address
      selection branched on a flag that's only ever set for a logged-in
      shopper, so every guest checkout sent neither an address nor an
      address_id and failed on every attempt. Verified live: a guest
      completed a real interstate COD order with the coupon applied and
      the correct IGST line; a logged-in customer's default saved
      address auto-quoted with correct CGST/SGST, a genuinely
      out-of-area saved address surfaced the real "we don't deliver
      here" error rather than crashing, and switching back completed a
      real order. Desktop and phone, zero horizontal overflow, zero
      unexpected console errors. `tsc --noEmit`, `eslint`, a clean
      production build, and the full 298-test backend suite all pass.
- [x] **F17 — Account Pages Design Implementation**: the approved
      E-Shop "My Account" layout — a sidebar profile card (avatar,
      name, phone, nav) beside a content panel — mapped onto the
      account pages that already existed rather than a new page tree.
      A real avatar photo, at the user's explicit request rather than
      an initial-only default: `Customer.avatar_url` (new column),
      `POST`/`DELETE /customers/me/avatar` via the same Cloudinary
      pipeline product images already use, `CustomerAvatar` showing a
      real photo when set and the shopper's own initial on a colour
      circle when not — never a stock photo standing in for a real
      person. Covered by 4 new backend tests; 302 backend tests now
      pass. The design's password field was dropped, not adapted:
      customer auth here is phone + OTP only, and there has never been
      a password to mask and toggle. A real gap found live: a failed
      avatar save (this environment's Cloudinary has no real
      credentials) reverted the button with zero feedback — the error
      was already captured, nothing rendered it; fixed and confirmed by
      reading the real error back from a live failed upload. Verified
      live: photo set/shown/removed with the initial-fallback restored,
      a real profile edit saved and updated the sidebar name
      immediately, every nav link routed correctly, Log Out cleared the
      session. Desktop and phone, zero horizontal overflow. `tsc
      --noEmit`, `eslint`, a clean production build, and the full
      302-test backend suite all pass.
- [x] **F18 — Login Page Redesign + Google Sign-In**: a pasted
      screenshot of a two-panel design (form on the left, full-bleed
      photography on the right), adapted to this app's real auth rather
      than copied as-is. Trimmed to OTP-only at the user's request (the
      existing email/password endpoints are untouched, just not shown
      on this page), and real Google Sign-In added at the user's
      request — `google-auth` verifies the ID token against Google's own
      certs server-side, the same trust model as Razorpay's payment
      signatures. Since `customers.phone` is real `NOT NULL UNIQUE` and
      Google never returns one, sign-in for an existing (email-matched)
      account is one step; a brand-new Google account is two — a
      single-use, 10-minute `signup_token` (Redis) carries the
      Google-verified email/name to a phone-completion step, which
      claims a matching existing guest row instead of forking a second
      identity, same principle as OTP's own guest-claiming. The photo
      panel is real store content (the home page's own active banner,
      or a real new-arrival photo, never a stock photo), and the
      design's Apple button and "Forgot Password?" link were dropped
      honestly — no Apple OAuth or password-reset flow exists in this
      backend, and neither was built this phase. With no real Google
      OAuth client configured, the button and its divider render
      nothing rather than something that can only fail. Covered by 10
      new backend tests (312 total); verified live end-to-end against a
      real running backend — OTP login (code read back from the Celery
      broker queue), Google login for an existing account (no phone
      step), and Google signup for a new one (phone-completion screen,
      correct `signup_token`, redirect to `/account` with a real
      token). `tsc --noEmit`, `eslint`, and a clean production build
      (`/login` still correctly dynamic) all pass. **Follow-up**: asked
      why the header/nav/footer were still showing; moved `login/` from
      `(shop)/login` to its own `(auth)/login` route group (same `/login`
      URL) so the page renders chrome-free under the root layout instead
      of the shop header/footer, matching the original screenshot more
      closely, with a small "Kovilpatti Silks" wordmark linking home as
      the one way back. Verified live: zero header/footer on `/login` at
      desktop and phone widths, unchanged elsewhere.
- [x] **F19 — Contact Us Page**: the E-Shop Figma file's "Contact" page
      (last untouched page on its Preview canvas), checked against real
      backend capability first. The form is a real, working feature —
      `ContactMessage` + `POST /contact` (public, rate-limited 5/email/
      hour, same Redis primitive as OTP's own rate limit) + a staff
      inbox at `/admin/content/messages` (`require_any_staff`, mark-read
      audit-logged, same access level as banners/pages) — not decoration
      on a page that used to be static text with no way to actually send
      anything. Dropped honestly: the design's embedded Google Map (no
      Maps integration or geocoded address exists in this app) and its
      generic marketing upsell banner. The sidebar's address/phone/hours
      are whatever the store has actually published on the `contact-us`
      CMS page — no new structured settings fields invented for it, and
      no placeholder shown when nothing's been published yet. Moved from
      being reachable only via the generic `/pages/contact-us` viewer to
      a dedicated `/contact` route; footer link updated. Covered by 6 new
      backend tests (318 total); verified live — sidebar correctly empty
      then correctly showing real seeded content, a real submission
      landing in the staff inbox with an unread badge, mark-read clearing
      it, and the 6th same-email submission in an hour getting a real
      429. Desktop and phone, zero horizontal overflow. `tsc --noEmit`,
      `eslint`, and a clean production build all pass. **Follow-up**:
      asked to build the map and banner for real instead of leaving them
      dropped. Map: a real Google Maps Embed API iframe against a new
      `store_address` setting (migration `2fa5b236d5f9`, editable from
      admin Store Settings), read through a new narrow public endpoint
      (`GET /settings/public` — the full row is Owner-only) so the
      sensitive fields on `StoreSettings` never reach the storefront;
      renders nothing without both a real address on file and a
      configured `NEXT_PUBLIC_GOOGLE_MAPS_EMBED_API_KEY`. Banner: the
      generic upsell copy stayed dropped, but the page now shows this
      store's own real active promotion (the same `listActiveBanners()`
      data the home page hero and login page already use), not fake
      content. 4 new backend tests (322 total); verified live — the map
      iframe's URL carries the correct key/address, the banner strip
      shows the real seeded promotion and its real link, and the admin
      settings field round-trips through the public endpoint.
- [x] **F20 — Admin Customers Redesign + Real Analytics**: the first
      pass on the admin side, which had never had a design pass — user
      asked for a Figma admin dashboard template; the first link only
      duplicated its cover page (real screens gated), so they sent real
      screenshots of the kit's Customers screen instead. Scoped to one
      screen (`/admin/customers`), same per-page rhythm as the
      storefront phases. Real table (name/phone/order-count/spend
      already existed in the API, just never got real pagination
      controls — added Previous/Next + numbered pages) with an honest
      `Status` column (Guest/Inactive/Active, derived from real order
      activity — never the design's fabricated "VIP" tier) and real
      shortened customer IDs (never the design's fabricated sequential
      `#CUST001`s). User explicitly asked for the two things proposed as
      drops to be built for real instead: a brand-new `analytics` module
      (`AnalyticsEvent` — visit / order-placed events only, an anonymous
      client-generated `visitor_id`, never tied to a customer account,
      no page content or referrer stored) backing real "Shop Visitors"
      and "Conversion Rate" numbers, and a real 7-day customer-activity
      series (new signups, active customers, repeat customers, unique
      visitors) rendered in a small dependency-free inline-SVG line
      chart with tab-switching and a hover tooltip — this project has
      never needed a charting library before. A visit pings once per
      browser session; a conversion pings at the real moment (COD
      confirms immediately; prepaid pings on actual Razorpay payment
      success, not merely order creation). Both public write endpoints
      are rate-limited per visitor, same Redis primitive as OTP's own
      limit. 10 new backend tests (332 total); verified live end-to-end
      — one visit per session with a persisted visitor ID, a real guest
      COD checkout firing a real conversion event with that same ID, and
      the Customers page's cards/chart/table/pagination all rendering
      real numbers with zero console errors. Found (not introduced) a
      pre-existing horizontal-overflow issue in the admin layout's own
      top nav, confirmed on other admin pages too — flagged, out of
      scope for this phase. `tsc --noEmit`, `eslint`, and a clean
      production build all pass.
- [x] **F20b — Admin Shell: Sidebar + Topbar**: asked to match the
      Figma reference more closely — confirmed with the user first that
      converting the shared `admin/(guarded)/layout.tsx` (every admin
      route, not just Customers) was the right call over a
      Customers-only restyle, since the sidebar is shell-wide. Real
      routes and the real `require_any_staff`/`require_owner` split are
      unchanged, just centralized in `lib/admin/nav.ts` and regrouped
      into three sections. Kept this app's own brand accent (rust, since
      F1) rather than the reference's green — a deliberate call, not an
      oversight. Every topbar element wired to something real: search
      genuinely navigates to a filtered `/admin/customers`, the
      notification bell shows a real unread-contact-messages count and
      links to the real inbox (F19), the theme toggle is a real manual
      light/dark override (new `[data-theme]` CSS blocks + a
      pre-hydration script, building on dark tokens this app already
      had) with real persistence across reloads, and the avatar is a
      real initials fallback (`Staff` has no photo field). Collapsible
      sidebar on desktop; found its own fixed-width sidebar made phone
      overflow measurably worse than F20's flagged pre-existing issue,
      so — since this phase touched the shell directly — fixed it for
      real with an off-canvas drawer (backdrop, hamburger toggle, closes
      on navigation) rather than leaving a newly-introduced regression
      as "known". Verified live: all ~14 admin routes render correctly
      under the new shell with zero console errors; sidebar collapse,
      dark-mode persistence, the notification bell's real link, and the
      search's real navigation all confirmed; zero horizontal overflow
      on phone width with the drawer both open and closed. `tsc
      --noEmit`, `eslint`, a clean production build, and the full
      332-test backend suite (unchanged this phase) all pass.
- [x] **F20c — KPI Card Trend Indicators**: the reference design's
      "↑14.4%" on each stat card, dropped from the F20 redesign since
      nothing backed it — asked to build it for real rather than leave
      it out. `CustomerOverviewOut` gained three real period-over-period
      `*_change_percent` fields (current window vs. the immediately
      preceding one of the same length), via a shared `_percent_change`
      helper that returns `None` — not a fabricated 0%/100% — when
      neither period has real data to compare. `StatCard` gained a small
      `TrendBadge` (up/down chevron, real color — green for growth, red
      for decline, not always-green) that renders nothing for a `null`.
      6 new backend tests (338 total); verified live with real seeded
      previous-period data, including a genuine red ↓100% on Shop
      Visitors. `tsc --noEmit`, `eslint`, and a clean production build
      all pass.
- [x] **F21 — Admin Dashboard Redesign**: from a Figma dashboard-kit
      Cover thumbnail (real screens paywalled, same limitation as F20's
      source). Real 7-day KPIs (revenue/orders/cancelled, each with a
      real `*_change_percent` via the shared `percent_change` helper
      moved to `app/core/stats.py`), the reference's "Sales by Country"
      honestly adapted to a real delivery-state breakdown (this store
      ships only within India), and "Users in last 30 minutes" replaced
      with a genuinely live count of distinct visitor IDs from real
      `AnalyticsEvent` rows — not a fabricated session-tracking number.
      A real recent-transactions table (last 5 orders, real customer
      names). `StatCard`/`TrendBadge` moved out of the Customers page
      into a shared component now that the Dashboard needed the same
      shape; `WeeklyLineChart` gained a second consumer via a 3-way
      Revenue/Orders/New-customers tab. 8 new backend tests (346 total);
      verified live with seeded current + previous-period orders and
      visit events, in both themes and at mobile width with zero
      horizontal overflow and zero console errors. `tsc --noEmit`,
      `eslint`, and the full backend suite all pass.
- [x] **F22 — Admin Orders Redesign**: same Figma dashboard-kit source
      as F20/F21 (real screens still paywalled — confirmed again this
      phase), continued in the shell's own established visual language.
      A real KPI row (Total/Awaiting fulfillment/In transit/Delivered)
      derived client-side from the only admin read endpoint (no
      dedicated stats route, so no fabricated trend badge on
      point-in-time counts). New shared `OrderStatusPill` — real
      semantic-color status pill reused by both the Orders table and the
      Dashboard's Recent Transactions, so order status reads identically
      everywhere it appears. Responsive card/table, same pattern as the
      F21 follow-up. Verified live across every real order status at
      both mobile and desktop width, zero horizontal overflow, zero
      console errors. `tsc --noEmit`, `eslint`, the unchanged 346-test
      backend suite, and a clean production build all pass.
- [x] **F23 — Orders Redesign from a Real Screenshot**: Figma access
      stayed unavailable (Starter-plan MCP limit is 20 calls/month,
      already exhausted), so the user pasted a real admin-orders
      screenshot instead. Real/adapt/drop plan agreed first, including
      one explicit user decision: a 5th "Processing" tab alongside the
      screenshot's All/Shipping/Completed/Cancelled, so pre-shipping
      orders (placed/confirmed/packed) have a truthful home instead of
      being folded into "Shipping". Row-per-product-line table (a real
      order's items flattened, not one row per order) with a real
      product thumbnail (`product_image_url`, a small additive backend
      field reusing the same primary-image pick already used elsewhere)
      and a real Payment Status column (`payment_status`, surfacing the
      `Payment.status` enum that was already computed server-side but
      never returned — honestly labeled Paid/Pending/Failed/Refunded,
      not the screenshot's flattened "Complete vs. Cash On Delivery").
      Real client-side search/sort/month-filter/pagination/CSV export,
      since the only admin order endpoint has none of these server-side.
      New shared `Pagination` component (extracted from the Customers
      page) and `PaymentStatusPill` (alongside `OrderStatusPill`). 4 new
      backend tests (349 total); verified live with real seeded product
      images and payment statuses — every filter/sort/page/export
      interaction confirmed working end-to-end, zero console errors,
      zero horizontal overflow at mobile and desktop width. `tsc
      --noEmit`, `eslint`, the full 349-test backend suite, and a clean
      production build all pass.
- [x] **F24 — Admin Catalog Redesign**: no new screenshot this phase,
      continued in the shell's own established visual language. Found
      and fixed a real, pre-existing bug while here: `GET /products/
      admin` already took real `limit`/`offset` but returned a bare
      array with no total count, so the admin Catalog page was silently
      capped at 50 products with no pagination UI. New
      `ProductAdminListOut` (items/total/limit/offset, mirroring
      `CustomerAdminListOut`) fixes it properly — `listAdminProducts()`
      keeps its old flat-array signature for the three other pages that
      just want "every product" (Reporting/Reviews/Coupons, zero changes
      needed there); a new `listAdminProductsPage()` exposes real
      pagination for Catalog itself. Real KPI row (Total/Active/
      Disabled) from three cheap `limit=1` calls, independent of the
      table's own filters. New shared `components/admin/Thumb.tsx`
      (extracted from Orders' own thumbnail). 2 new backend tests (350
      total); verified live with 30 real seeded products — KPI counts,
      filtering, real page-2 pagination, row-click navigation, and the
      three unaffected pages all confirmed working, zero console errors,
      zero horizontal overflow. `tsc --noEmit`, `eslint`, the full
      350-test backend suite, and a clean production build all pass.
- [x] **F25 — Admin Returns Redesign**: no new screenshot, continued in
      the shell's visual language. No backend changes needed — a
      refund amount was never stored on the `Return` row (by design),
      so it's the same real `price_at_purchase * quantity` already
      sitting on the matched order line item this page already fetches.
      Real KPI row (Total requests/Pending/Refunded/Total refunded ₹),
      independent of the active status tab. Status tabs replace the old
      dropdown, kept "Approved" for completeness even though the live
      resolve flow never actually reaches it. Found and fixed a real
      pre-existing bug while redesigning this exact card: the
      refund-type `<select>`'s unconstrained width forced horizontal
      scroll on phone width — `w-full sm:w-auto` fixes it. Real
      client-side search + pagination; the inline approve/reject
      workflow kept exactly as it was rather than flattened into a
      table. Verified live: seeded real delivered orders through to
      real return requests (refunded/rejected/pending), confirmed KPI
      counts, tab filtering, search, and the "Approve & refund" action
      live-updating the KPIs end-to-end, zero console errors, zero
      horizontal overflow after the fix. `tsc --noEmit`, `eslint` (zero
      warnings), the unchanged 350-test backend suite, and a clean
      production build all pass.
- [x] **F26 — Admin COD/Logistics Redesign**: web-searched Figma
      Community first (per the user's choice) — found only generic,
      non-e-commerce dashboard kits, and every result 403s to plain
      fetching regardless (Cloudflare-gated), so continued in the
      shell's established visual language. No backend changes needed —
      `CODRemittanceOut` already carried everything. Real KPI row
      (Total COD orders/Pending collection/Awaiting remittance/Total
      remitted ₹), status tabs replacing the old dropdown, and a real
      (backend-verified) explanation on discrepancy rows. Real
      client-side search + pagination; the inline "Mark collected"/
      "Record remittance" workflow kept exactly as it was. Verified
      live by exercising every real state transition through the
      actual backend service functions (including producing a genuine
      discrepancy via a real mismatched remit call, not a faked status
      value); confirmed KPI counts, tab filtering, and the "Mark
      collected" action live-updating the KPIs end-to-end, zero console
      errors, zero horizontal overflow. `tsc --noEmit`, `eslint` (zero
      warnings), the unchanged 350-test backend suite, and a clean
      production build all pass.
- [x] **F27 — Admin Reviews Redesign**: two more figma-design search
      requests both reconfirmed the same dead end (MCP cap exhausted,
      every Figma Community page 403s), so continued in the shell's
      established visual language. No backend changes needed —
      `ReviewOut` already carried everything. Real KPI row (Total
      reviews/Pending/Approved/Avg. rating (approved) — a genuine "—"
      rather than a fabricated 0 when there's no approved data yet),
      status tabs, product thumbnail reuse from the catalog list. Real
      client-side search + pagination; the inline Approve/Reject
      moderation workflow kept exactly as it was. Verified live by
      seeding real reviews through the actual `submit_review`/
      `moderate_review` service calls tied to real delivered order
      items; confirmed the "Approve" action live-updating the KPIs
      end-to-end (Pending 1→0, Approved 2→3), zero console errors, zero
      horizontal overflow. `tsc --noEmit`, `eslint` (zero warnings), the
      unchanged 350-test backend suite, and a clean production build
      all pass.
- [x] **F27 follow-up — exact design match from a real screenshot**:
      rebuilt around a user-pasted "Manage reviews" reference — a real
      rating-summary card (average/count/weekly-delta + a 1–5 star
      breakdown, computed over published reviews only) replaces the KPI
      row, a checkbox-driven client-side CSV export and a per-row kebab
      menu (Approve/Reject/Publish/Unpublish, exposing `moderateReview`'s
      already-existing bidirectional capability) replace the old inline
      buttons, and a colored-initial avatar + a real "Verified purchase"
      badge stand in for a photo the backend never stored. Kept a 3rd
      "Rejected" tab beyond the screenshot's 2 — asked the user first via
      `AskUserQuestion` this time, since the backend's real 3-status
      model has no home for it otherwise. No backend changes needed.
      Verified live end-to-end: seeded a 5th review through a fresh order
      driven to `delivered`, confirmed the kebab's Approve action
      live-updating the summary card (avg 4.33→4.00, Pending 1→0),
      rating-filter/search narrowing correctly, zero console errors, zero
      horizontal overflow. `tsc --noEmit`, `eslint` (zero warnings), the
      unchanged 350-test backend suite, and a clean production build all
      pass.
- [x] **F28 — Admin Coupons Redesign**: no Figma reference viewable
      again (same confirmed dead end) and no screenshot this time, so
      built in the shell's established visual language. One small
      additive backend field (`CouponOut.created_at`, already stored via
      `TimestampMixin`, just never returned) plus 2 new router tests —
      the first router-level coverage this module has had (352 total).
      Derived, not stored, Active/Expired/Disabled status from the same
      `is_active`/`expires_at` fields the checkout-time validator itself
      checks. Real KPI row (Total coupons/Active/Expired/Total
      redemptions), status tabs, and search — all client-side over the
      one, already-unfiltered `GET /coupons` response, since that route
      has no server-side filters of its own. Kept the existing
      create-coupon form's fields and category/product scoping picker
      completely unchanged, just restyled. Found a real, reproducible
      `react-hooks/purity` false-positive along the way: refetching via
      `load()` (which calls `Date.now()`) from a row action invoked
      inside a `.map()`-built table/card trips the compiler's purity
      check even though it's only ever reached from a real click —
      fixed by patching the one changed row from the server's own
      response instead of refetching, which is also cheaper. Verified
      live: seeded coupons covering all 3 derived statuses via the real
      API, confirmed status tabs, search, and the real toggle-active
      action live-updating the KPIs end-to-end (Active 2→3) with no
      page reload. Zero console errors, zero horizontal overflow.
      `tsc --noEmit`, `eslint` (zero warnings), the full 352-test
      backend suite, and a clean production build all pass.
- [x] **F29 — Coupons Redesign from a Real Screenshot**: rebuilt around
      a user-pasted multi-platform loyalty admin's "Coupon" screen.
      Three real domain mismatches surfaced and resolved with the user
      up front via `AskUserQuestion` rather than assumed: every
      platform-specific element dropped (no platform concept exists
      here); "Revenue Impact" rebuilt as a real "Total Discount Given"
      (`Order.discount` summed across coupon-redeemed orders, via a new
      `GET /coupons/analytics` endpoint + 5 new tests, 355 total); the
      kebab menu's Delete dropped (no delete endpoint, and coupons carry
      real order history) in favor of a real Edit form (the backend
      already accepted these field updates, just never exposed from
      this UI). Real Redemption Trends line chart (7/30-day toggle,
      reusing the existing dependency-free `WeeklyLineChart`) and a new
      dependency-free `DonutChart` showing real redemptions-by-discount-
      type in place of the platform breakdown. Real checkbox-driven CSV
      export, a real usage progress bar, and a Filter popover replacing
      the previous visible status tabs to match the screenshot's chrome.
      The `react-hooks/purity` false-positive found in F28 (a same-scope
      reload calling `Date.now()` from inside a mapped row's handler)
      recurred and was fixed the same way — patch the one changed row
      from the mutating call's own response. Verified live: seeded a
      real coupon redemption (a real order through `apply_coupon` +
      `place_order`) for real non-zero KPIs/charts at once; confirmed
      the Edit form and Active toggle each live-updating the page
      end-to-end with no reload. Zero console errors, zero horizontal
      overflow (confirmed via a direct `scrollWidth` check). `tsc
      --noEmit`, `eslint` (zero warnings), the full 355-test backend
      suite, and a clean production build all pass.
- [x] **F30 — Reports Redesign from a Real Screenshot**: rebuilt the
      Sales tab around a user-pasted generic e-commerce dashboard
      screenshot, keeping the pre-existing Returns tab unchanged (the
      reference has no equivalent). Three new, real fields on
      `SalesReportOut` (`total_orders`/`average_order_value`, real
      period-over-period trend percentages that are honestly `None`
      without a concrete date range to compare against, and a real
      current-year `monthly_revenue`/`revenue_by_category` overview
      independent of the active filters) — 6 new backend tests (360
      total). Two new dependency-free chart components (`BarChart` for
      Revenue analytics, `DonutChart` extended with an optional richer
      legend) matching the existing `WeeklyLineChart` convention — no
      new charting library. A new "Recently Orders" order-level table
      built by grouping the existing line-item sales rows by order,
      with a real responsive card/table split (caught missing on first
      pass during my own review — the table had no mobile fallback and
      scrolled internally instead of switching to cards like every
      other admin list page). The category donut uses this store's own
      real categories, not the reference's generic apparel ones it
      doesn't sell. Verified live against real seeded data (16 orders,
      5 categories) for real non-zero KPIs/charts, a real date-filtered
      ↑100% trend badge, and working navigation to real order detail
      pages. Zero console errors, zero horizontal overflow. `tsc
      --noEmit`, `eslint` (zero warnings), the full 360-test backend
      suite, and a clean production build all pass.
- [x] **F31 — Content Redesign from a Real Screenshot**: the reference
      (Shopify's own drag-and-drop theme editor) had no real backend
      equivalent in this store's flat Banners/Policy Pages/Contact
      Messages CRUD — flagged that mismatch to the user up front, who
      chose to borrow the reference's real, buildable spirit (a
      two-pane "pick an item, see it live" layout) rather than fake a
      section builder or build an entirely new theme system. No backend
      changes needed. New shared `SplitEditorLayout` + `ContentSubNav`
      components. Banners get a real live preview (the exact image +
      title overlay a shopper would see, in the same style as the home
      page's `HeroPanelCard`, updating on every keystroke since it
      reads the same form state the fields hold). Policy Pages get a
      preview that renders **exactly** what the storefront's own page
      view renders (identical serif h1 + whitespace-pre-line body),
      with a real EN/Tamil toggle. Contact Messages kept its real
      workflow unchanged, just gained the shared sub-nav. Also fixed
      the same duplicate-title bug found in F21's own follow-up, this
      time on all 3 Content sub-pages (never caught before since the
      earlier sweep only covered the pages it touched directly).
      Verified live against real seed data plus a real contact message
      submitted through the actual public endpoint: the banner preview
      updates live while typing and the save actually persists, the
      Active toggle round-trips correctly, the Tamil preview toggle
      works. Zero console errors, zero horizontal overflow. `tsc
      --noEmit`, `eslint` (zero warnings), the unchanged 360-test
      backend suite, and a clean production build all pass.
- [x] **F32 — Marketing Redesign from a Real Screenshot**: rebuilt
      around a user-pasted WhatsApp campaign-blasting admin tool
      screenshot — a genuinely close domain match, since this store's
      Marketing module already is real WhatsApp broadcast messaging.
      One real gap flagged and resolved with the user: no delivery/
      read-receipt tracking exists anywhere in this backend, so
      Delivered/Delivery Rate/Open Rate were rebuilt around a new, real
      `Broadcast.target_count` field (the real recipient count a send
      targeted, captured the moment sending actually begins) instead —
      `sent_count`/`target_count` give a genuine completion rate, a
      different but equally real metric. KPI row 1 mirrors the
      reference directly (Total Campaigns/Completed/In Progress/
      Scheduled); KPI row 2 and the table's completion column use the
      new real metric in place of delivery/open numbers. Kept the real
      two-step send safety property (draft, then a separate explicit
      send) even though the reference's button implies one immediate
      action. No Edit/Delete row actions — no such endpoints exist.
      Real client-side search/status-filter/time-filter/CSV export.
      Verified live: seeded 3 real broadcasts covering every
      interesting state, one driven through the actual send code path
      (a fake WhatsApp sender standing in for real Meta credentials,
      same pattern as F4's Razorpay boundary) against 3 real opted-in
      customers for a genuine 3/3 100% completion row; confirmed the
      real "Send now" action live-transitioning a draft with the
      Scheduled KPI updating end-to-end, no reload. Zero console
      errors, zero horizontal overflow. `tsc --noEmit`, `eslint` (zero
      warnings), the full 360-test backend suite, and a clean
      production build all pass.
- [x] **F33 — Compliance Redesign**: rebuilt `/admin/compliance` in the
      shell's own established visual language (no reference screenshot
      was provided) — KPI row, status tabs, search + type filter, and a
      card-only `<ul>` list at every width, matching the Returns/
      Logistics/Reviews convention since inline export/anonymize/reject
      actions don't compress into table cells. No backend changes
      needed — `DataRequestOut` already carried `is_overdue`/`due_at`/
      `resolution_note`. Replaced the original page's per-row lazy
      `getCustomer()` calls with a batched, deduplicated lookup
      (`Promise.all` over unique customer IDs into one map), enabling
      real client-side search by customer name/phone. Kept the real
      Export & complete / Anonymize & complete / Reject workflow
      unchanged. Verified live: seeded a genuinely overdue deletion
      request via direct `requested_at` backdating (no API sets it
      directly), confirmed the Pending/All tabs and search render real
      data, and drove the real Anonymize action end-to-end with the KPI
      row live-updating (Pending 2→1, Overdue 1→0, Completed 2→3) and
      no reload. Zero console errors, zero horizontal overflow.
      `tsc --noEmit`, `eslint` (zero warnings), the full 360-test
      backend suite, and a clean production build all pass.
- [x] **F34 — Audit Log Redesign**: rebuilt `/admin/audit-log` from a
      pasted AI-agent admin panel reference, adapted onto the real
      trail — KPI row (Total logs / Today's logs / Delete operations /
      Active users), real filter-populated resource-type and action
      dropdowns, free-text search, and a table (desktop) / card
      (mobile) split with the original expand-to-diff interaction kept.
      Flagged and honestly adapted three data gaps before building
      (all via AskUserQuestion, all recommended options accepted): no
      "Failed Operations"/Status axis exists (record_audit only ever
      runs after success) — replaced with a real delete-operations
      count and dropped Status entirely; no IP address or generic
      resource-name field exists — search covers real fields plus a
      resource label derived from the row's own real before/after JSON
      snapshot. New backend: `GET /audit-log/stats` and
      `GET /audit-log/facets` (both owner-only, real aggregate
      queries), plus an `action` filter on the existing list endpoint.
      Verified live against the real 72-row trail accumulated across
      this session plus a fresh batch of genuine API-driven actions:
      real KPI counts, working type/action filters, staff-name search,
      a real coupon-update diff, and correct derived labels. Zero
      console errors, zero horizontal overflow. `tsc --noEmit`,
      `eslint` (zero warnings), the full 365-test backend suite, and a
      clean production build all pass.
- [x] **F35 — Team Redesign**: rebuilt `/admin/staff` from a live
      Next.js admin-kit demo page found via web search (Figma MCP
      quota exhausted, Figma Community 403s) — KPI row (Total members /
      Owners / Active / Disabled), role and status filters, search, a
      table (desktop) / card (mobile) split, and a kebab menu for
      role-change / active-toggle / edit name-email. One data gap
      confirmed with the user (AskUserQuestion): no "Email Verified"
      concept exists for staff, replaced with the real Active/Disabled
      status. No backend changes needed. Added a client-side guard
      disabling role/active changes on your own row, since the backend
      has no protection against an owner locking themselves out.
      Found and fixed a real, pre-existing dropdown-clipping bug shared
      with Coupons/Reviews (an `overflow-x-auto` table wrapper silently
      clips a kebab's dropdown on the table's last row) by portaling
      the panel to `document.body`, positioned from the trigger's own
      bounding rect — same technique as the PLP's F15 quick view; a
      follow-up task was queued to apply the same fix to Coupons and
      Reviews. Extracted `ToggleSwitch` to `components/admin/` on its
      second real use. Verified live against the real 14 accumulated
      staff accounts plus 3 fresh ones created through the real API:
      real KPI counts, working filters/search, a working self-guard,
      and a live active-toggle round trip. Zero console errors, zero
      horizontal overflow. `tsc --noEmit`, `eslint` (zero warnings),
      the full 365-test backend suite, and a clean production build
      all pass.
- [x] **F36 — Settings Redesign**: rebuilt `/admin/settings` from a
      live TailAdmin demo page found via web search (Figma MCP quota
      exhausted, Figma Community 403s) — a card-per-section, read-only-
      with-Edit-button pattern that maps directly onto the real
      `StoreSettingsOut` shape: Business info, Order & review policies,
      Cash on delivery policy, and Payout bank details as four
      independently editable cards, plus the pre-existing serviceable-
      pincodes list. No data gaps this phase, no backend changes
      needed. Added a KPI row (Default GST rate / Return window /
      Serviceable pin codes / COD-enabled pin codes) for consistency
      with every other redesigned admin page. Bank details keeps its
      write-only, always-blank form shape. `ToggleSwitch` (F35) gets
      its third real use. The cancellation-cutoff field is now a real
      `<select>` of every actual `OrderStatus` value instead of free
      text. Verified live against the real accumulated store settings
      and 16 pin codes: edited and saved every card with the KPI row
      updating immediately, saved real bank details for the first time
      this session and confirmed the masked summary, toggled a pin
      code's COD flag, and added a genuinely new pin code. Zero
      console errors, zero horizontal overflow. `tsc --noEmit`,
      `eslint` (zero warnings), the full 365-test backend suite, and a
      clean production build all pass.
- [x] **F37 — Categories Redesign**: rebuilt `/admin/catalog/categories`
      in the shell's own language (no usable reference turned up) — KPI
      row (Total / Top level / Active / Disabled), search, a `└`-marked
      nested list with real per-category product counts, inline edit
      covering every real field, and a working active toggle. Found and
      fixed three real bugs, each reproduced live first: (1)
      `/categories/tree` filters `is_active` at every level, so
      deactivating a category removed it from the only list this page
      could see — a one-way door, closed with a new staff-gated
      `GET /categories/admin` (same shape as F7's `GET /products/admin`);
      (2) `update_category` set `parent_id` with no cycle check, which
      this page's new re-parenting would have made reachable — proven by
      accidentally detaching the whole Sarees branch (10 roots → 9)
      against a pre-fix server, now guarded server-side and in the
      parent picker; (3) `AdminSidebar` highlighted two items at once on
      nested routes, fixed with the longest-prefix rule `getPageTitle`
      already used. Tamil `name_ta`/`description_ta` deliberately left
      unsurfaced (write-only — `CategoryOut` never returns them and
      nothing reads them), confirmed with the user. 3 new backend tests
      (368 total). Zero console errors, zero horizontal overflow.
      `tsc --noEmit`, `eslint` (zero warnings), the full 368-test
      backend suite, and a clean production build all pass.
- [x] **F38 — Shared RowMenu + clipping fix**: extracted the row kebab
      into `components/admin/RowMenu.tsx` and moved Coupons, Reviews and
      Team onto it, completing the follow-up F35 flagged (three copies
      of the same portal logic became one, taking the triplicated
      `MoreIcon` with it). Fixed two further bugs in F35's own fix,
      found by checking what was actually painted (`elementFromPoint`)
      rather than trusting `is_visible()`: the panel opened off the
      bottom of the window on a last row and, being `fixed`, could not
      be scrolled to — it now flips upward when there's no room below;
      and it never re-placed itself when its own content resized, so
      Coupons' taller in-place edit form pushed its Save/Cancel out of
      reach — a `ResizeObserver` now re-runs placement. Also found a
      pre-existing dead affordance (Reviews offers Publish/Unpublish
      actions the backend always 409s, since moderation only accepts
      pending reviews), left as a queued follow-up since the fix is a
      product decision. Verified live on all three pages' last rows,
      including real write-through actions and mobile card variants.
      `tsc --noEmit`, `eslint` (zero warnings), the full 368-test
      backend suite, and a clean production build all pass.
- [x] **F39 — Reversible review moderation**: removed the PENDING-only
      guard in `moderate_review`, so the admin Reviews kebab's Unpublish
      and Publish actions finally do what they say instead of always
      returning 409 (the dead affordance F38 found). This mattered
      beyond cosmetics: with `reviews_auto_publish` on, a review could
      reach the storefront without human review and then never be taken
      down. Bumped the shared products cache counter whenever public
      visibility flips in either direction, not just on approve — the
      old comment's "a rejection never was, and never will be, shown"
      only held while moderation was irreversible. Added `before` to the
      audit row so a takedown is distinguishable from a first-time
      rejection. No frontend change needed. Verified live against a real
      Redis: the public reviews endpoint went 1 -> 0 -> 1 across an
      unpublish/republish round trip driven through the admin UI, and
      the new regression test was confirmed load-bearing by temporarily
      restoring the old cache logic and watching it fail. 369 backend
      tests, `tsc --noEmit`, `eslint`, and a clean production build all
      pass.
- [x] **F40 — Final polish sweep**: swept every admin and storefront
      page at 1400px and 390px for overflow, console errors, broken
      images and clipped text. Overflow and console errors were clean
      everywhere. Found one real bug: images degraded gracefully only
      when the URL was *absent* — a URL that was present and failed to
      load rendered the browser's broken-image glyph with alt text
      spilling beside it (a tidy dash became a broken icon on admin
      Catalog; four PLP cards looked broken among twenty tidy ones).
      Not a seed-data artifact: the same happens when a Cloudinary
      asset is deleted or a CSV import carries a typo'd URL. Fixed with
      a shared `ImageWithFallback` client component (failure tracked by
      URL so a changed `src` retries) applied across admin thumbnails,
      product cards, the home hero and deal panels, and the Contact and
      Login banners, plus the same handling inline on the admin banner
      preview's deliberate plain `<img>`. Re-swept to confirm: zero
      broken images, zero overflow, zero console errors on all 23 pages
      at both widths. 369 backend tests, `tsc --noEmit`, `eslint`, and
      a clean production build all pass.
- [x] **F41 — Products module pentest**: adversarial security pass
      against the products module on explicit request — read the code
      for exploitable gaps, then attacked the live API with real
      curl/Python requests and chained findings into real outcomes.
      5 real bugs found and fixed: negative price as an unlimited
      discount (CRITICAL — proved via a real cart discounted from
      ₹5000 to ₹4499.50), a stock-adjustment guard bypassable via the
      PATCH route (HIGH), CSV export formula injection (MEDIUM, OWASP
      standard `'`-prefix mitigation), an over-length field crashing
      with a raw 500 instead of a 422 (MEDIUM), and `limit=-1`
      silently slipping past pagination validation (LOW). One more
      finding — a stored `<script>` in a product name — verified live
      as non-exploitable (React's default escaping) and left as an
      INFO note. 20 new regression tests
      (`tests/test_products_security.py`) plus every original exploit
      re-run by hand against the fixed server. 389 backend tests,
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
- [x] **F42 — Customers module pentest**: same adversarial pass, one
      module over. 2 HIGH findings fixed: no throttle at all on
      `POST /customers/login` (proved via 15 wrong passwords in a row,
      no lockout — fixed with a 5-per-10-min Redis limit, same shape as
      OTP's), and the OTP anti-spam limiter keyed on the raw phone
      string rather than the real number (`+919000000501`,
      `919000000501`, `9000000501` and a whitespace-padded variant each
      got an independent rate-limit budget for the same real WhatsApp
      recipient — fixed with a `normalize_phone()` helper applied at
      every service-layer entry point, closing both the spam vector and
      a customer-identity-fragmentation bug). 3 MEDIUM overlong-field-
      crashes-to-500 findings (register's name/phone, the address
      book's `line1`/`city`/`state`/etc.) fixed the same way as F41.
      1 more MEDIUM: `PATCH /me` had no duplicate-email check and
      crashed with a raw 500 on a unique-constraint violation instead
      of a 409 — fixed with a proper existing-owner check. 1 more
      MEDIUM: `limit=-1` on the admin customer list, same missing
      `ge=1` bug as F41 but crashing via Postgres's own `LIMIT -1`
      instead of silently mis-slicing. Address-book IDOR and
      cross-audience token isolation were tested and found already
      solid. 14 new regression tests
      (`tests/test_customers_security.py`) plus every original exploit
      re-run by hand against the fixed server. 403 backend tests,
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
- [x] **F43 — Customers module pentest, round 2**: a deeper pass, going
      past F42 into the OAuth/token/guest-cart plumbing and — on
      purpose — into F42's own fix code. Found that fix had a real
      regression: `normalize_phone()`'s `\D` regex runs in unicode
      mode, so unicode decimal digits (Arabic-Indic, Bengali) sailed
      through untouched, silently reopening the exact HIGH rate-limit-
      bypass F42 reported closed. Fixed with an explicit `[^0-9]`
      class. Also found: an unauthenticated raw 500 on `GET`/
      `POST /cart` via an over-length `X-Guest-Cart-Token` header
      (MEDIUM, fixed with `max_length=64` on the header param — the
      store's single most-hit endpoint was one crafted header away
      from crashing for anyone); F42's own login rate limiter never
      reset on success, so a real user logging in from a few devices
      could get locked out of their own correct password (LOW, fixed
      by clearing the Redis key on success); and two INFO items from
      F42 (`OTPVerifyIn.phone`'s missing bound, the avatar upload's
      missing content-type/size check) hardened while in the area.
      Guest-cart takeover by a leaked token and the Google Sign-In flow
      were both attacked and held up — no bug. 6 new regression tests
      plus every exploit re-run by hand against a freshly-restarted
      server. 409 backend tests, `tsc --noEmit`, `eslint`, and a clean
      production build all pass.
- [x] **F44 — Cart module pentest**: same adversarial pass, a third
      module. 3 MEDIUM findings fixed: `PATCH /cart/items/{id}`
      bypassed the stock cap `POST /cart/items` enforces (the same
      asymmetric-sibling-routes pattern found once each in F41 and
      F42 — proved live with `POST quantity=999999` correctly capping
      at stock 1, then `PATCH quantity=99999` on the same line writing
      99999 straight through; fixed by capping `update_item_quantity`
      the same way `add_item` does); an unauthenticated raw 500 via
      integer overflow on that same route (`cart_items.quantity` is a
      Postgres int4, `UpdateItemIn.quantity` had no upper bound; fixed
      with `le=999` on both quantity fields); and an unauthenticated
      raw 500 via a 5000-char coupon code against `carts.coupon_code`'s
      `String(50)` (fixed with `max_length=50`). One LOW verified end-
      to-end and left as a documented design limitation rather than
      patched: a guest cart's coupon preview skips the per-customer
      usage-limit check (no phone identity yet), but `place_order`
      re-resolves the real customer and re-validates under a row lock
      before payment, so the gap is a misleading preview number, never
      a money-losing one. One INFO hardened while in the area: a
      variant deactivated after being cart-added showed no warning at
      all; now surfaces `"No longer available"` the same way an
      out-of-stock line does. Cross-cart item IDOR, the checkout
      quote's gates, and order placement's locked stock/coupon
      re-validation were all attacked and held up — no bug. 4 new
      regression tests plus every exploit re-run by hand against a
      freshly-restarted server. 413 backend tests, `tsc --noEmit`,
      `eslint`, and a clean production build all pass.
- [x] **F45 — Fix the cart pentest's LOW/INFO**: F44 had left two
      findings as documented-but-not-fixed; both got a real fix on
      request. The LOW (a guest's coupon preview skipping the per-
      customer usage limit) is now closed by threading the same
      `guest_phone` field `PlaceOrderIn` already takes into
      `CheckoutQuoteIn` — a read-only phone lookup (never creates an
      account) lets the per-user check run before payment when a
      matching customer already exists, wired through the frontend's
      existing checkout-page `guestPhone` state. The INFO (a sold-out
      variant addable at quantity 1) is now closed by rejecting a
      brand-new cart line for a 0-stock variant outright with a 400,
      leaving an already-in-cart line that later goes out of stock
      untouched. Fixing that surfaced a real bug in F44's own
      `update_item_quantity` fix: its `max(stock_qty, 1)` floor
      (copied from `add_item`'s *new*-item branch) silently shrank an
      out-of-stock line to 1 on any PATCH at or above its current
      quantity, even a same-value re-submit — fixed to mirror
      `add_item`'s own never-shrink-below-current invariant instead.
      5 new regression tests plus every fix re-verified live against a
      freshly-restarted server. 418 backend tests, `tsc --noEmit`,
      `eslint`, and a clean production build all pass.
- [x] **F46 — Orders module pentest**: same adversarial pass against
      the highest-value module yet — where money actually moves.
      1 HIGH found and fixed: cancelling an order never returned its
      stock to inventory. `_deduct_stock_or_raise` decrements stock at
      placement for every order; `transition_order_status` and
      `self_service_cancel` only ever flipped the status. Combined
      with `cod_token_advance_enabled` (a COD order sits at `PLACED`
      with nothing captured) and `PLACED → CANCELLED` being a legal
      transition, a place-then-cancel cycle cost a shopper nothing
      while a real unit silently vanished from inventory every time —
      confirmed with one real order through the actual HTTP endpoints
      (register, add to cart, place COD, confirm the deduction,
      cancel, confirm the restore). Fixed with a
      `_restock_cancelled_order()` helper inside
      `transition_order_status` itself, so both self-service and
      admin-driven cancellations are covered from one place, row-
      locked the same way placement's own deduction is. Address-book
      IDOR on order placement and order-ownership checks on
      `GET /orders/{id}`/`POST /{id}/cancel` were attacked and held
      up — no bug. Flagged, not fixed: the same root cause reaches
      `returns/service.py::resolve_return`, which refunds real money
      without ever restoring stock either — a closely related but
      separate finding in a different module. 3 new regression tests,
      including one repeating the full place→cancel cycle three times
      to prove the fix holds under repetition. 421 backend tests,
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
- [x] **F47 — Payments module pentest**: the highest-stakes module
      yet — where real money is confirmed as captured. 1 HIGH found
      and fixed: the Razorpay webhook signature check failed open when
      `RAZORPAY_WEBHOOK_SECRET` is unconfigured (its default, and the
      value this store actually ships with in `.env.example`).
      `verify_webhook_signature` computed an HMAC with that empty key
      unconditionally — anyone can compute the same digest Razorpay
      itself would need to, so a forged `payment.captured` webhook
      would confirm a real order and clear the cart with no payment
      ever captured. Fixed by failing closed: an empty secret now
      means "verify nothing," rejecting every webhook signature
      outright rather than accepting one anyone can forge. Verified
      live against this environment's actual blank secret — a forged
      webhook, signed the same way the old code would have accepted,
      now gets a clean 400 from the real running server; the
      signature check runs before any DB read/write, so the forged
      request left nothing to clean up. Two related gaps flagged but
      not fixed: `create_payment_order` never re-asserts
      `payment.amount` still matches the order total, and the webhook
      handler doesn't cross-check a captured event's amount against
      it — a validly-signed partial/under-capture still confirms the
      full order. 3 new regression tests, including one that forges a
      webhook against the real `RazorpayGateway` class end-to-end
      through `handle_webhook_event`. 424 backend tests,
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
- [x] **F48 — Fix the payments pentest's remaining findings**: F47's
      two flagged-but-not-fixed MEDIUMs, closed on request. The
      webhook handler now cross-checks a `payment.captured` event's
      `amount` (paise) against `payment.amount` before confirming an
      order — a mismatch still acknowledges the delivery but leaves
      the order at `PLACED` and logs it for manual reconciliation,
      instead of treating a partial/under-capture as paid in full.
      `create_payment_order` now recomputes the authoritative expected
      amount (order total, or the COD-token-advance amount) and
      asserts it against the stored `payment.amount` before ever
      quoting Razorpay, raising a 409 on any drift rather than
      charging a possibly-wrong number. Both verified live through the
      real HTTP endpoints with a genuine HMAC signature (a temporary
      webhook secret, restored to blank afterward): an under-captured
      real webhook left a real order unconfirmed while the correct
      amount confirmed it, and a `payment.amount` tampered by ₹1 in
      the database made `POST /payments/create-order` return a clean
      409 without ever reaching the gateway. Along the way, fixed the
      existing `_captured_webhook` test helper, which had no `amount`
      field at all and would have broken every prior webhook test the
      moment this check landed — `amount_paise` is now a required
      parameter with no convenient default. 3 new regression tests.
      427 backend tests, `tsc --noEmit`, `eslint`, and a clean
      production build all pass.
- [x] **F49 — Coupons module pentest**: same adversarial pass, a
      fifth module — chased the discount through to the one place it
      becomes real money, a return. 1 HIGH found and fixed: a
      discounted order's return refunded the full, undiscounted list
      price — `resolve_return` had no idea `order.discount` existed.
      Proved live: a 2 × ₹1,000 order with a flat ₹400 coupon, paid at
      ₹1,696, credited the full ₹2,000 on return — ₹304 free per
      cycle, repeatable with any coupon, no special access needed.
      Fixed by snapshotting each line's own share of the discount at
      placement (a new `OrderItem.discount_amount` column, migration
      `6a9245cd73bc`, populated by a new
      `apportion_discount_by_scope()` that correctly zeroes out any
      line outside a scoped coupon's eligible categories/products),
      the same "freeze the truth now" reasoning `price_at_purchase`
      itself already exists for. Re-verified against the real
      Postgres database with the migration applied: the exact
      original exploit now refunds ₹1,600 — under the ₹1,696 paid,
      not over it. Orders placed before the migration default to 0
      and aren't retroactively fixed, by the nature of the data (no
      way to recover their historical split). Four lower-severity
      findings flagged, not fixed: a cancelled order never releases
      its coupon redemption (the same never-undone pattern F46 fixed
      for stock, one module over); no upper/lower bounds on coupon
      value or limits; coupon codes are exact-match with no
      case/whitespace normalization; and a stale "add FK once orders
      exist" TODO on `CouponRedemption.order_id` from WP06. The CPN-4
      concurrency guard, `redeem_coupon`'s re-validation, and `FLAT`
      discount capping were all attacked and held up — no bug. 3 new
      regression tests. 430 backend tests, `tsc --noEmit`, `eslint`,
      and a clean production build all pass.
- [x] **F50 — Wishlist module pentest**: same adversarial pass, a
      sixth module. 2 HIGH found and fixed. First: a product withdrawn
      from sale (`Product.is_active = False`) could still be bought —
      only `variant.is_active` was ever checked in the wishlist, cart,
      and checkout stock-deduction paths; proved live via
      wishlist-add, move-to-cart, and a direct `/cart/items` POST all
      succeeding for a withdrawn product, and an already-in-cart line
      checking out cleanly after withdrawal. Fixed by checking
      `Product.is_active` at all three points, plus surfacing the same
      "No longer available" cart warning a deactivated variant already
      gets. Second: email/password and Google sign-up mark an account
      verified on any caller-supplied phone with no OTP step, so an
      attacker could register with a stranger's real number and opt it
      into wishlist restock/price-drop alerts — turning the store's
      own WhatsApp Business number into a spam vector against someone
      who never signed up; proved live (an arbitrary phone number came
      back `is_verified: true` immediately). Fixed with a new
      `Customer.phone_verified_at` column (migration `b3f4c9d2e1a7`,
      set only by the real OTP-verify path, distinct from the
      pre-existing `is_verified`); `add_to_wishlist` now 400s turning
      on either alert flag for an unverified phone, and both alert
      senders recheck it at send time too. Also fixed in the same
      pass: a DPDP-anonymised account's wishlist alerts kept firing
      (senders now also skip `not customer.is_active`), and a
      withdrawn product's existing wishlisters still got "back in
      stock"/price-drop alerts (senders now also skip
      `not product.is_active`). Four lower-severity findings flagged,
      not fixed: re-saving a wishlist item without the notify flags
      silently turns them off; the add-if-not-exists check isn't
      concurrency-safe on Postgres (not reproducible on SQLite); no
      cap/pagination on wishlist size; and stock returned by a
      cancelled order doesn't trigger a restock alert, unlike a manual
      adjustment. 8 new/changed regression tests. 441 backend tests
      all pass; re-verified live against the real Postgres database
      with the migration applied, all test rows cleaned up afterward.
      No frontend changes needed — the new column isn't exposed in
      any API response, and no current UI sets the alert flags to
      `true`.
- [x] **F51 — Closed the wishlist pentest's remaining LOW findings**:
      all four, on request. `WishlistAddIn`'s notify flags changed from
      `bool = False` to `bool | None = None` so an omitted flag means
      "leave it as-is", not "turn it off" — fixed the silent alert
      reset on re-save, and `POST /wishlist` now answers `200` for an
      update to an existing item instead of always `201`.
      `add_to_wishlist`'s check-then-insert got the same
      `db.begin_nested()` SAVEPOINT pattern
      `handle_webhook_event`'s replay guard already uses, so a
      concurrent race for the same never-before-wishlisted variant
      falls back to an upsert instead of a raw 500. Added a 200-item
      cap at insert time (never blocks updating an existing item) and
      batched `list_wishlist`'s variant/product lookups from an N+1
      into two queries total. `_restock_cancelled_order` now fires
      `notify_restock_alerts` on the same 0 -> positive crossing
      `adjust_stock` already checks, so a cancellation-driven restock
      alerts waiting shoppers the same as a manual one does. OpenAPI
      schema changed (nullable notify flags, `200` documented in place
      of `201`) — `openapi.schema.json`/`schema.d.ts` regenerated, and
      `src/lib/api/wishlist.ts::addToWishlist` updated to omit unset
      flag keys instead of coercing them to `false`. 6 new regression
      tests; 447 backend tests all pass; `tsc --noEmit`, `eslint`, and
      a clean production build all pass. Re-verified live against the
      real running API for the silent-reset and status-code fixes
      (self-created rows, cleaned up after); the concurrency, cap, and
      cancelled-order-alert fixes are covered by dedicated tests
      instead, not a live check.
- [x] **F52 — Closed the wishlist pentest's last two findings**: on
      request. `move_to_cart` deleted the wishlist entry even when
      `add_item` silently no-op'd (the cart already held the variant
      at its full available stock) — fixed by comparing the cart
      line's quantity before/after and raising a 400 instead of
      deleting anything when nothing actually moved; a partial add
      still completes normally. And alert sending had no suppression
      (a staff member toggling a price/stock value back and forth
      re-spammed every opted-in shopper each time) and no failure
      isolation (a Redis/Celery outage at send time turned an
      already-committed stock/price change into a raw 500) — fixed
      with a Redis TTL cooldown (`_claim_alert_cooldown`, same
      rate-limit idiom as OTP/login throttling, 24h default via
      `WISHLIST_ALERT_COOLDOWN_SECONDS`, independent per
      customer+variant+alert-kind, `0` explicitly meaning "disabled"
      rather than crashing) and a `_send_wishlist_alert` wrapper that
      logs and swallows a send failure instead of letting it escape,
      matching the "API failure never blocks the primary action"
      principle WP07-T38 already established elsewhere. 8 new
      regression tests; 455 backend tests all pass. Re-verified the
      move-to-cart fix live (self-created rows, cleaned up after);
      the cooldown and failure-isolation fixes are covered by tests
      instead, not a live check (a live broker outage or a real
      24-hour wait aren't practical to prove on demand). No
      OpenAPI/type changes — no route signature or response schema
      changed.
- [x] **F53 — Returns module pentest: fixed a double-refund race**: a
      seventh module pentested, adversarial pass against
      self-created test-database rows. 2 HIGH found and fixed, both
      moving real money. First: REV-2 ("one active return per order
      item") was only ever a Python check with nothing in the
      database behind it — two requests submitted at once both pass
      it and both insert; proved live, approving each one credited
      the same ₹1000 item's refund to a shopper's wallet *twice*, and
      a later request for that item then crashed outright
      (`MultipleResultsFound`). Fixed with a partial unique index on
      `returns.order_item_id` (migration `c7e1a94f2b6d`, covering
      only REQUESTED/APPROVED/REFUNDED so a REJECTED return doesn't
      block a genuine retry) plus a `db.begin_nested()` SAVEPOINT
      around the insert to turn the resulting `IntegrityError` into a
      clean 409 — same pattern as the payments webhook replay guard
      and the wishlist's own insert-race fix. A first attempt at the
      index used `ReturnStatus`'s lowercase `.value`s and silently
      matched zero rows (`Enum(..., native_enum=False)` actually
      stores each member's `.name`) — caught by inspecting a live row
      before it shipped, not assumed. Second: approving the same
      return twice (a staff double-click, or two staff on one queue)
      could also both refund — fixed by row-locking the return with
      `SELECT ... FOR UPDATE` before the status check, the same
      pattern `redeem_coupon` uses for the coupon row. Re-verified
      live against the real Postgres database with the migration
      applied: confirmed the index's `WHERE` clause, then re-ran the
      exact exploit end-to-end (duplicate request blocked at both the
      service and the raw-insert level; a second approval attempt
      blocked with the wallet credit unchanged at one). 3 new
      regression tests; 458 backend tests all pass. 11 more findings
      across returns and reviews noted, not fixed (none move money):
      a partially-refunded prepaid order's second item can't be
      gateway-refunded at all; a return photo uploads before
      ownership is checked and accepts any file/size; an unbounded
      return-window setting crashes every return request; review
      photos have no type/size cap; a failed review photo upload
      locks the shopper out of ever completing that review; public
      reviews leak the customer's internal ID and full name; a
      returned item can still be reviewed; review text accepts
      whitespace-only or multi-megabyte submissions; withdrawn
      products' reviews stay public; and a concurrent duplicate
      review submission 500s instead of 409ing, the same race class
      as the return-request one, unfixed.
- [x] **F54 — Closed the returns/reviews pentest's remaining
      findings**: all 10, on request. A partially-refunded prepaid
      order's second item can now be gateway-refunded (the check
      accepted only `PAID`, not `PARTIALLY_REFUNDED`, rejecting every
      return after the first on a multi-item order). Return-request
      eligibility split into a checks-only `validate_return_eligibility`
      the router calls *before* uploading a photo, so an ineligible
      request (wrong owner, not delivered, closed window, duplicate)
      never uploads anything; the photo itself now goes through a new
      shared `core/media.py::read_and_validate_image_upload`
      (image-only, 5MB cap) instead of an unchecked read — same fix
      applied to review photos. `return_window_days` bounded to 1–365
      (Pydantic + a DB `CHECK` constraint, migration `d4a8f1c3e9b2` —
      an unbounded value previously overflowed Python's `datetime` and
      crashed every return request) and a resolution note capped at
      2000 chars. A failed review-photo upload used to leave a
      permanent, photo-less review with no way to retry — `submit_review`
      now takes `photo_url` directly and the router uploads *before*
      creating the review, so a failed upload leaves nothing behind.
      `ReviewOut.customer_id` removed entirely (its one use, an admin
      avatar colour, now hashes off the review's own `id`), and the
      public display name shortened to "Priya R." instead of a full
      name. A refunded item can no longer be reviewed (a merely
      pending return doesn't block it). Review text now rejects
      whitespace-only/multi-megabyte submissions. A withdrawn
      product's reviews now 404 like everywhere else it's hidden. A
      concurrent duplicate review submission now 409s instead of
      500ing, via the same SAVEPOINT pattern as the return-request
      fix. 17 new regression tests; 475 backend tests all pass; `tsc
      --noEmit`, `eslint`, and a clean production build all pass.
      OpenAPI schema changed (dropped `customer_id`; added length/
      range bounds) — `openapi.schema.json`/`schema.d.ts` regenerated,
      admin reviews page updated to match. Re-verified live against
      the real Postgres database with both this round's and F53's
      migrations applied: withdrawn-product-reviews 404, photo-upload-
      before-check blocked with zero uploads, non-image photo
      rejected, no `customer_id` on the wire — all self-created rows,
      cleaned up after.
- [x] **F55 — Staff module pentest: session revocation + login
      throttle**: an eighth module, the one RBAC itself rests on. 2
      HIGH found and fixed. First: logging out never actually ended a
      staff session — `/auth/logout` and the refresh-rotation path
      both blacklist a refresh token's `jti`, but nothing ever checked
      that blacklist on an incoming refresh token, so a logged-out
      session (or a refresh token replayed after its own rotation)
      kept minting fresh token pairs indefinitely. Fixed with one
      `is_blacklisted()` check added to `refresh_staff_tokens`.
      Second: staff login (protecting the Owner account) had no
      throttle at all, unlike customer login's existing one — unlimited
      password guesses against any known staff phone/email. Fixed by
      mirroring the customer login rate limiter exactly, under its own
      Redis key prefix, covering both accepted identifiers. Both
      proved live: logout-then-replay and rotate-then-replay of a
      refresh token both now 401; 6 wrong staff-login attempts 429s on
      the 6th, and the correct password right after still 429s. Seven
      lower-severity findings flagged for later: the last Owner can
      lock everyone out by demoting/deactivating themselves; no way to
      change a staff password; duplicate-email and over-length
      name/phone both raw-500 instead of a clean error; staff phones
      aren't normalised; login timing leaks account existence; and
      staff logins aren't audit-logged. 7 new regression tests in a
      new `test_staff_security.py`; 482 backend tests all pass (475 +
      7). No OpenAPI/type changes.
- [x] **F56 — Closed the staff pentest's remaining findings**: all
      seven, on request. The last active Owner can no longer lock
      everyone out — an update that would demote/deactivate the only
      remaining active Owner (self, or another Owner doing it to the
      last one) now 400s; a second Owner makes it safe again. Added
      self-service password change (`POST /staff/me/password`,
      requires the current password) and Owner-only reset
      (`POST /staff/{id}/password/reset`, no proof needed — for a
      leaked-credential report or onboarding). `create_staff`/
      `update_staff` now check for a duplicate *email* too (previously
      only phone, so a duplicate email raw-500'd on the column's own
      constraint), wrapped in the same SAVEPOINT pattern as the rest
      of this pentest series; `name`/`phone`/`email` gained
      `max_length` bounds matching their columns; phone now runs
      through the same `normalize_phone` shoppers already get, so
      differently-formatted duplicates of the same number are caught.
      Login timing no longer leaks whether an identifier exists —
      `verify_password` now runs against a dummy hash even when no
      staff row matches, closing the short-circuit that let an
      unknown identifier skip the slow bcrypt comparison. Staff logins
      (success and wrong-password-against-a-real-account) are now
      audit-logged alongside staff creation/edits. 16 new regression
      tests; 498 backend tests all pass (482 + 16); `tsc --noEmit`,
      `eslint`, and a clean production build all pass. OpenAPI schema
      changed (two new endpoints, new `max_length` bounds) —
      `openapi.schema.json`/`schema.d.ts` regenerated; no frontend UI
      added for the new password endpoints yet. Re-verified live
      against the real running API with self-created staff rows,
      cleaned up after; the last-Owner guard is covered by tests only
      — the real dev database already has nine active Owners from
      earlier phases, so there's no way to safely construct a genuine
      last-Owner scenario against it live.
- [x] **F57 — Wallet module pentest: concurrency fix**: a ninth
      module, the one that moves real money. 7 findings (W1–W7); 1
      HIGH fixed on request, the other 6 (including a missing
      wallet-redemption-at-checkout path) flagged for later. The HIGH:
      `post_wallet_entry` — the sole place `customers.wallet_balance`
      is ever mutated — was a plain read-check-write with no lock, so
      two overlapping adjustments for the same customer could overdraw
      the wallet or silently lose one side's credit. Fixed with
      `select(Customer)...with_for_update()`, the same row-lock pattern
      already used in `resolve_return`. Live testing (real HTTP
      requests, real threads, real Postgres connections) then caught a
      second bug the fix alone didn't close: `wallet/router.py` already
      loads the same `Customer` unlocked before calling
      `post_wallet_entry`, so the row sat in the session's identity map
      and SQLAlchemy handed back the stale cached object once the lock
      cleared instead of the fresh one the lock's own read had just
      seen — two racing 60 debits against a 100 balance both still
      succeeded. Fixed with `.execution_options(populate_existing=True)`
      forcing a refresh from the locked read. Re-ran the same live race
      after: exactly one debit succeeded, balance and ledger both
      correct. 3 new regression tests (one per bug, confirmed each
      fails without its fix); 501 backend tests all pass. No
      schema/model change — no migration, no OpenAPI/type regeneration.
      Verified live end-to-end with self-created rows, all cleaned up.
- [x] **F58 — Wallet redemption at checkout**: closes W2 from the
      wallet pentest, on request, after confirming the design. A
      shopper can now redeem a partial amount of their wallet balance
      against either a prepaid or COD order, combinable with a coupon;
      an order the wallet covers in full skips the payment step
      entirely (no gateway charge, no COD collection). New
      `orders.wallet_amount_used` column (migration applied) keeps the
      redeemed amount separate from the coupon's own `discount`, so
      what a gateway or courier actually collects
      (`total - wallet_amount_used`) is derived fresh wherever it
      matters rather than trusted from one cached number.
      `wallet_ledger.created_by_staff_id` is now nullable — the first
      wallet entry with genuinely no staff behind it, since this is a
      customer spending their own balance. A live run against the real
      dev database (which already had `cod_token_advance_enabled` on
      from an earlier round) caught a real gap the fresh-database unit
      tests never would have: a partial redemption needs the COD token
      advance itself capped at whatever's left payable, not the
      settings-configured amount outright — fixed and covered by a new
      test that explicitly enables the setting. 11 new regression
      tests; 513 backend tests all pass (501 + 12). `tsc --noEmit`,
      `eslint`, and a clean production build all pass. OpenAPI
      schema/`schema.d.ts` regenerated (5 touched schemas). Checkout
      page gained a wallet redemption block, an updated order summary,
      and gating that never opens Razorpay once nothing is left to
      pay. Verified live end-to-end against the real running API
      (quote clamping, full-coverage confirm-without-gateway, reduced
      COD advance) and in a real browser via Playwright for both the
      partial and full-coverage paths; all self-created rows cleaned
      up, zero left behind.
- [x] **F59 — Compliance module: eight pentest fixes (C1–C8)**: the
      module DPDP export/deletion requests live in, fixed from an
      external pentest report on request. HIGH: deletion raw-500'd
      for any customer with an order, since anonymization
      unconditionally deleted every address, including ones an
      order's own `address_id` (NOT NULL, no cascade) still pointed
      to — fixed by redacting a referenced address in place instead
      of deleting it. Five Mediums: concurrent submissions bypassed
      the one-pending-request rule (new partial unique index +
      SAVEPOINT, same pattern as returns/wishlist/staff's own insert
      races); a concurrent reject and anonymize on the same request
      could both land (row-locked, same `with_for_update()` +
      `populate_existing=True` pattern the wallet round's live testing
      forced); anonymization left the avatar and the *original*
      email/phone on linked notification logs behind (both now
      cleared/redacted); a lost download after a completed export had
      no way back (now re-downloadable); exports omitted the avatar
      and wishlist notify preferences (both added). Two Lows:
      rejection reasons had no real validation (whitespace-only and
      100,000-character reasons both accepted — now validated);
      customers couldn't see why their own request was rejected
      (the API already returned it, the page just never rendered it).
      20 new regression tests, each confirmed to fail without its own
      fix; 526 backend tests all pass. `tsc --noEmit`, `eslint`, and a
      clean production build all pass. Migration applied and verified
      against the real Postgres schema. Verified live end-to-end
      against the real running API, including a genuine two-request
      race for the concurrency fix fired over real threads; all
      self-created rows cleaned up, zero left behind.
- [x] **F60 — Notifications module pentest: eight findings (N1–N8)
      fixed**: the WhatsApp/email/marketing/abandoned-cart notification
      path, fixed from an external pentest report on request. HIGH:
      SMTP TLS verified nothing — `starttls()` was called with no
      explicit `context=`, so smtplib silently fell back to a context
      with certificate and hostname checks disabled; fixed by passing
      `ssl.create_default_context()`. Seven Mediums: a WhatsApp network
      failure (timeout, DNS failure) escaped the retry path entirely
      and left the message stuck QUEUED forever (now wrapped as
      `WhatsAppSendError`); a broker failure queuing a notification
      could 500 an already-committed order change (each queue attempt
      now independently guarded); Celery task redelivery sent duplicate
      WhatsApp messages/emails with no dedup check at all (new indexed
      `celery_task_id` column + SENT-status dedup check, migration
      applied); an unverified phone number could be subscribed to
      abandoned-cart reminders and broadcasts (both gated on
      `phone_verified_at`, mirroring wishlist's existing pattern); a
      broadcast could get permanently stuck at SCHEDULED with nothing
      left to send it, since Celery was queued before the status
      change's own commit (split into `dispatch_broadcast` +
      `queue_broadcast_send`, queued only after commit); a broadcast
      ignored consent withdrawn mid-delivery (explicit
      `db.refresh()` + re-check before each send); a queued message
      could still send after account deletion, using the stale
      phone/email baked into the task's own arguments (both send
      functions now re-derive the current contact info from the
      customer row, skipping entirely if the account is inactive). 26
      new regression tests, each of the eight fixes individually
      reverted and confirmed to reproduce its exact reported symptom
      before being restored; 543 backend tests all pass. Migration
      applied and verified against the real Postgres schema. No
      frontend changes — confirmed via grep that nothing references
      either log table. Verified live end-to-end against the real
      running API and real Postgres database, including a real call to
      the Meta Graph API and a real SMTP TLS context check; all
      self-created rows cleaned up, zero left behind.
- [x] **F61 — Settings/orders/payments pentest: nine findings fixed
      (local pentest run)**: store settings, pincode serviceability,
      COD eligibility, and the payment amount anti-drift check. Medium:
      a pincode's own, tighter `cod_max_order_value_override` was never
      enforced at checkout — only the store-wide cap was, so a ₹1,050
      COD order sailed through a pincode configured with a ₹100 local
      cap (now the effective cap either way); changing the COD advance
      setting retroactively 409'd existing orders, since the anti-drift
      check recomputed against the *current* setting instead of the
      order's own frozen `payment.amount` (now only enforces the real
      invariant — positive and never over the payable total); negative
      tax rate/COD advance amounts were accepted outright (now bounded
      at both the Pydantic and DB-CHECK-constraint layers, migration
      applied); a settings or pincode change could persist even when
      its paired audit-log write failed, since the service layer
      committed on its own before the router's own audit write got a
      chance to run (now flushes only, letting the router's existing
      commit pair the two together). Low: a saved cancellation cutoff
      of "returned"/"cancelled"/garbage silently fell back to the
      default "packed" instead of being rejected; null for a required
      settings field crashed with a raw 500 instead of a validation
      error; invalid pincodes ("ABCDEF") and negative delivery
      estimates were accepted and shown to shoppers as-is; a concurrent
      duplicate pincode submission crashed instead of a clean 409 (a
      SAVEPOINT now catches the race, the same pattern the compliance
      round's C2 fix already established). 26 new regression tests,
      each fix individually reverted and confirmed to reproduce its
      exact symptom before being restored; 565 backend tests all pass.
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
      One new OpenAPI-visible field (`cod_max_order_value_override` on
      the serviceability check) — schema/`schema.d.ts` regenerated; no
      other frontend changes, since the pincode override already had a
      full admin UI from an earlier phase. Migration applied and
      verified against the real Postgres schema. Verified live
      end-to-end against the real running API, including a genuine
      concurrent-request race for the pincode fix fired over real
      threads; all self-created rows cleaned up, zero left behind.
- [x] **F62 — Analytics module pentest: nine findings fixed**: the
      storefront visit/conversion-tracking module behind the admin
      dashboard's Shop Visitor and conversion-rate KPIs. Medium: the
      per-visitor rate limit was trivially bypassed by rotating the
      caller-supplied `visitor_id` on every request (now backed by a
      second, IP-keyed limit); `order-placed` recorded a "conversion"
      with no real order behind it at all, letting an unlimited number
      of fabricated conversions push the rate past 100% (now requires a
      real, validated order id, idempotent via a new partial unique
      index — migration applied); a COD-token-advance order counted as
      a sale before anyone paid, and — the deeper bug underneath it —
      the storefront checkout page never actually let a shopper pay a
      token advance at all (fixed on both sides: checkout now opens
      Razorpay for `cod_token_advance` too, and the conversion count
      re-checks each order's *current* status at read time rather than
      trusting a write-time snapshot, which also fixes a webhook race
      and a cancelled-order-still-counting bug for free). Low:
      `total_customers` counted guest-checkout rows and DPDP-deleted
      accounts the same way `new_customers` was already careful not to;
      a NUL byte in `visitor_id` reached Postgres as a raw error instead
      of a validation one; `crypto.randomUUID()` and storage access had
      nothing catching a real failure in browsers that block either;
      the rate limiter's own INCR-then-EXPIRE could leave a counter
      with no expiry forever on a crash between the two calls (fixed in
      this module with an atomic `SET NX EX` before the first `INCR`).
      26 new regression tests, each fix individually reverted and
      confirmed to reproduce its exact symptom before being restored;
      576 backend tests all pass. `tsc --noEmit`, `eslint`, and a clean
      production build all pass (no frontend test harness exists in
      this project). One new required field (`order_id` on
      `OrderEventIn`) — schema/`schema.d.ts` regenerated. Migration
      applied and verified against the real Postgres schema. Verified
      live end-to-end against the real running API and database,
      including a real concurrent-request race on the same order id
      and the IP-based limit actually tripping under 105 requests with
      a fresh visitor_id each time; all self-created rows cleaned up,
      zero left behind.
- [x] **F63 — Logistics module pentest: eleven findings fixed**: the
      courier-assignment and COD cash-reconciliation module (WP11).
      High: a short-paid collection could be laundered into a clean
      REMITTED by re-running `mark_collected`/`record_remittance` after
      a discrepancy was already flagged (now only runs from a status
      that makes sense — this also fixes a silently-overwritten second
      remittance, the same bug shape); the collected amount was never
      compared against what the order actually owes, so a ₹1 collection
      on a ₹5,000 order recorded as a clean COLLECTED (now flags
      DISCREPANCY immediately, matching COD-5's own remit-side check).
      Medium: cash could be "collected" before the order had even
      shipped (now gated to OUT_FOR_DELIVERY/DELIVERED); cancelling an
      order left its COD remittance stranded at PENDING forever (new
      VOIDED status, no migration needed — no DB CHECK constraint on
      the column); a manual order's token-advance payment was never
      capped at the order's own total, leaving it permanently unpayable
      (now clamped like the online checkout already is); courier
      assignment had no cancelled-order guard and accepted
      whitespace-only names. Low: no upper bound on collected/remitted
      amounts or courier text fields (now bounded to match their DB
      columns); amounts compared as raw, unrounded floats, flagging a
      false discrepancy for two numbers that store identically. Info:
      `list_remittances` had no pagination and ran two extra queries per
      row (now paginated and batch-loaded). 28 new regression tests,
      every testable fix individually reverted and confirmed to
      reproduce its exact symptom before being restored; 592 backend
      tests all pass. `tsc --noEmit`, `eslint`, and a clean production
      build all pass. New `CODRemittanceStatus.VOIDED` value and
      `limit`/`offset` query params — `openapi.schema.json`/
      `schema.d.ts` regenerated; the admin COD page's status maps and
      its full-fetch helper updated to match (a missing status would
      now fail `tsc`, and the page would otherwise have silently
      truncated its own KPI totals past 100 COD orders). No migration
      needed. Verified live end-to-end against the real running API and
      database — all self-created rows cleaned up, zero left behind —
      and manually in a real browser against the admin COD page's new
      "Voided" filter tab.
- [x] **F64 — Reporting module pentest: five findings fixed, plus a
      repo-wide CSV-injection sweep**: the owner-only dashboard/sales/
      returns reporting module (WP09/WP22). A large batch of other
      reported findings turned out to already be fixed in earlier
      rounds here — verified against the current code before touching
      anything. Medium: an unpaid PLACED (prepaid, not yet paid) order
      counted as real revenue everywhere it was aggregated, identical
      to a paid one (now excluded — a RETURNED order deliberately still
      counts, since that's a real completed sale the Returns report
      reconciles separately); report date filters compared against raw
      UTC midnight instead of the IST calendar day the owner meant,
      misfiling up to 5.5 hours of orders/returns into the wrong day
      (new `ist_date_to_utc_bounds` helper). Low: the Returns & Refunds
      report overstated every refund on a discounted order — its own
      docstring claimed to match `resolve_return`'s math but had
      drifted, missing the coupon-discount subtraction (now fixed to
      match); CSV/XLSX exports had no formula-injection guard on
      staff-entered product/category/size/color text (centralized the
      catalog export's own existing defense into a shared
      `app/core/export_safety.py`, now used by both); an extreme
      `date_to` (`9999-12-31`) crashed every report/export endpoint
      with a raw 500 (`ist_date_to_utc_bounds` caps at `datetime.max`
      instead of overflowing past it). Repo-wide follow-on: the same
      formula-injection gap, copy-pasted identically across six admin
      pages' own client-side CSV exports (audit log, coupons,
      marketing, orders, reviews, staff) — extracted into one shared
      `frontend/src/lib/csv.ts`. 34 new regression tests, every fix
      individually reverted and confirmed to reproduce its exact
      symptom (including the real `OverflowError` for the date crash)
      before being restored — the shared helper's revert was confirmed
      against both this round's tests and the pre-existing catalog-
      export suite, proving the reuse actually took effect. 603 backend
      tests all pass. `tsc --noEmit`, `eslint`, and a clean production
      build all pass. No schema changes, no migration. Verified live
      end-to-end against the real running API and database — all
      self-created rows cleaned up, zero left behind.
- [x] **F65 — Returns module pentest, round 2: five more findings
      fixed**: `resolve_return`, on top of the earlier F53/F54 rounds.
      High: a wallet-paid order (F57) couldn't be refunded correctly —
      a fully wallet-covered prepaid order hit "no captured gateway
      payment" for what's actually an ordinary refund, and a partly
      wallet-covered one asked the gateway for more than it had ever
      captured (now caps the gateway portion at what it actually holds,
      tracked across repeat returns on the same order, and tops up the
      rest from the customer's own wallet automatically). Medium: an
      approved return never restocked inventory or ever moved the order
      to RETURNED (now restocks the line and flips the order to
      RETURNED once every item is back, same pattern as the
      cancellation-restock fix); a refund could be paid twice if a
      commit failed right after the real payout, with no reconciliation
      trail either (the gateway-refund path now commits itself
      immediately after recording Razorpay's own refund id — new
      `Return.gateway_refund_id` column, migration applied, shown on
      the admin return card). Low: GST was never refunded (apportioned
      the same way the coupon discount already is; the one real
      implementation is now a shared function reporting/service.py
      imports directly instead of carrying a second, drifting copy);
      a mixed-channel refund could mark a gateway payment fully
      refunded while most of it was still sitting captured, unrefunded,
      at Razorpay (now only counts returns that actually came from the
      gateway). 26 new regression tests, every fix individually
      reverted and confirmed to reproduce its exact symptom before
      being restored. 613 backend tests all pass. `tsc --noEmit`,
      `eslint`, and a clean production build all pass. Migration
      applied and verified against the real Postgres schema. Verified
      live end-to-end against the real running API and database for
      the gateway-independent paths (restock, the RETURNED transition,
      GST-inclusive refunds, a fully wallet-covered refund) — all
      self-created rows cleaned up, zero left behind; the
      gateway-touching paths rely on the test suite's
      `FakePaymentGateway` instead, since no real Razorpay credentials
      exist in this environment.
- [x] **F66 — CMS module pentest: eleven findings fixed**: banners,
      policy pages, and the Contact Us form (WP17). Medium: a page edit
      could overwrite a different page — an unencoded slug like
      `terms?draft` hit the real `terms` page, and a slug of literally
      `admin` was permanently unreachable at its own public URL (fixed
      with a kebab-case slug format validator, a reserved-slug check,
      and URL-encoding the admin editor's own PATCH request); page/
      banner/contact-message edits stayed saved even when their audit
      record failed to write, the same RBAC-3 gap already fixed for
      settings in F61 (fixed: service functions now flush, the router
      commits both together); policy-page edits kept no record of what
      they replaced (the audit row's existing `before` column is now
      populated); Tamil pages could never be shown — the storefront
      viewer never read `?lang=ta` at all (fixed with the same
      `searchParams` plumbing the PDP already has); a banner's link/
      image could point at a `javascript:` URL or any external host
      (now requires `http`/`https`); one banner date could 500 on
      partial edits from a real tz-aware/naive datetime mismatch (new
      `to_naive_utc()` helper); the contact form's 5/hour spam limit was
      keyed only on the caller-supplied email, trivially bypassed by
      rotating it (added a second per-IP cap, sharing a new
      `app/core/rate_limit.py` with analytics's own already-fixed
      atomic counter). Low: explicit JSON `null` on a required update
      field 500'd instead of a clean 422; no length limits on several
      text fields; the contact inbox had no cap at all (added limit/
      offset paging and a real `COUNT`-based unread-count endpoint for
      the notification bell). 42 new regression tests, every fix
      individually reverted and confirmed to reproduce its exact
      symptom before being restored. 655 backend tests all pass.
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
      No schema changes, no migration. Verified live end-to-end against
      the real running API and database — all self-created rows
      cleaned up, zero left behind.
- [x] **F67 — Compliance module pentest, round 2: ten more findings
      fixed**: `compliance/service.py`, on top of F59's own eight fixes.
      High: a deleted guest's real phone number kept showing up in the
      admin order list, invoices, and reports — `Order.guest_phone`
      survives independently of the customer row (now cleared on every
      order the account placed). Medium: nothing stopped a deletion
      from running while the account had open business — an in-flight
      order, a pending return, or a nonzero wallet balance (now a clean
      409 naming what's outstanding, reusing orders/returns' own status
      states); Razorpay webhook logs kept the payer's email/contact
      after "deletion" — no customer_id column exists on that table, so
      matching logs are now found via the account's own Payment rows'
      razorpay ids and just those two fields redacted in place; the
      export flow never actually reached the customer it was about —
      only ever the staff member's own browser (new customer-facing
      `GET /data-requests/{id}/download`, gated on staff having already
      approved the request, plus a "Download my data" button); a
      customer had no way to withdraw a request they'd filed (new
      `DELETE /data-requests/{id}`, PENDING-only, own-request-only,
      plus a "Cancel this request" button). Low: OTP verification rows
      kept the real phone indefinitely (now deleted, unlike the
      legitimately-retained-and-redacted email/WhatsApp send logs);
      review and return photos survived deletion untouched (now
      cleared, the records themselves retained); the export still
      omitted notification history, prior data requests, cart contents,
      and product names on order lines (now included, the last one via
      the same `build_order_line_items` the order API/PDFs already
      share); the export download had no `Cache-Control: no-store` and
      never released its object URL. Considered and deliberately left
      as-is: freeing a deleted customer's phone number resets that
      number's per-customer coupon limits on a future signup — closing
      it would mean retaining a fingerprint of the phone specifically
      to defeat a fresh start, in tension with what account deletion is
      supposed to mean. 21 new regression tests, every one of the
      highest-severity fixes individually reverted and confirmed to
      reproduce its exact symptom before being restored; two
      pre-existing F59 tests updated to use an explicitly DELIVERED
      order so this round's new open-business gate doesn't shadow what
      they're actually testing. 676 backend tests all pass.
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
      No schema changes, no migration. Verified live end-to-end against
      the real running API and database — a real 409 for an open order
      and for a wallet balance, a real cleared guest_phone, a real
      customer-side export download, and a real cancelled request — all
      self-created rows cleaned up, zero left behind.
- [x] **F68 — Audit module pentest: ten findings fixed**: the trail-
      integrity of the audit log itself. High: eleven separate mutation
      call sites across coupons, marketing, and products (create/update
      category and product, add/update variant, stock adjustment, CSV
      import, broadcast create, coupon create) committed their own
      transaction before the router's `record_audit` call, the same
      RBAC-3 gap fixed for other modules in earlier rounds — all now
      `flush()` in the service layer so the router's commit covers both
      together; nothing stopped an UPDATE or DELETE on `audit_log`
      itself once a row existed — a compromised staff account or a
      direct DB session could rewrite history with no trace (new
      Postgres trigger, migration `a1c4e9f27d3b`, blocks both
      unconditionally except a narrow, transaction-scoped `SET LOCAL
      app.audit_redaction = 'true'` escape hatch used only by DPDP
      deletion's own redaction, and never for DELETE at all — verified
      live directly against Postgres, both the block and the escape
      hatch, and that the escape hatch doesn't leak across
      transactions); `PATCH` variant's `stock_qty` field could silently
      move real stock with no reason and no audit trail, bypassing the
      already-audited `adjust-stock` endpoint entirely (field removed
      from `VariantUpdateIn`; a stray `stock_qty` key in the body is now
      just ignored). Medium: a customer's phone number survived inside
      a manual order's own audit-log `after` snapshot even after
      deletion redacted it everywhere else (now nulled via the same
      `SET LOCAL` escape hatch, scoped to that customer's orders only);
      an investigation had no way to filter by staff member or date
      range, only a flat 200-row cap with no way to see older entries
      (new `staff_id`/`date_from`/`date_to` filters plus offset-based
      "Load older entries" paging on the admin page); an owner's own
      password change left no audit trail at all; a failed login
      against an inactive account, a bad password, or an unknown
      identifier left no trace and captured no IP/User-Agent (all three
      now recorded — an unknown identifier via structured app logging
      keyed on a SHA-256 hash, since there's no staff row to attribute
      it to); `coupon.update`, `category.update`, `variant.update`, and
      `pincode.update` recorded what changed but not what it changed
      from; bank-details changes left no trace at all in `after` (now
      the same masked shape already used for `before`); banner/contact-
      message deletion recorded no `before` snapshot of what was
      removed. Low: `limit=-1` on `GET /audit-log` passed validation
      and hit Postgres as a raw 500 (`ge=1` added, matching the existing
      `le=200`). 27 new regression tests, every one of the highest-
      severity fixes individually reverted and confirmed to reproduce
      its exact symptom before being restored — including the CSV-
      import RBAC-3 case, which needed an isolated SQLite engine to
      work around the same begin_nested()/rollback durability quirk
      already documented in F61. 703 backend tests all pass.
      `tsc --noEmit`, `eslint`, and a clean production build all pass.
      One migration (the immutability trigger), applied and verified
      directly against real Postgres. Verified live end-to-end against
      the real running API and database — a real audited login with a
      real User-Agent, a real audited inactive-account failure, a real
      audited password change, a real masked bank-details trace, a real
      before-snapshot on a coupon update, real stock left untouched by
      a `stock_qty` PATCH, a real 422 on `limit=-1`, and the trigger's
      block/escape-hatch behavior confirmed directly against Postgres —
      all self-created rows cleaned up, zero left behind.
- [x] **F69 — WhatsApp module pentest: ten findings fixed, plus a
      delivery-status/opt-out webhook**: the notification channel itself.
      High: a scheduled broadcast's check-then-set SCHEDULED -> SENDING
      transition let Celery's at-least-once redelivery send the whole
      campaign twice (fixed with an atomic `UPDATE ... WHERE
      status='scheduled'` claim, plus a longer broker visibility
      timeout); nothing ever consumed `WHATSAPP_WEBHOOK_VERIFY_TOKEN` —
      a delivery failure was invisible and a customer's own STOP/opt-out
      reply never touched `marketing_consent` (new signed webhook:
      updates a `WhatsAppLog`'s status by Meta's own message id on a
      delivery callback, or flips consent off on an inbound opt-out).
      Medium: four call sites fired the restock/price-drop/low-stock
      alert before the caller's own commit, so a rollback meant a
      customer was told about a change that was never saved (moved to
      fire only after commit, everywhere); OTP sent to the caller's raw,
      un-normalized phone instead of the canonical number the code
      itself was generated against (confirmed live); a deleted
      customer's real phone survived in every login OTP's own send log,
      since that log carries no customer_id to redact by (now matched
      and redacted by phone instead). Five more `.delay()` sites had no
      broker-outage guard, including the abandoned-cart scan, whose
      single end-of-loop commit could duplicate already-sent reminders
      on a later failure (now committed per-cart). Low: an empty/
      whitespace-heavy template param always failed Meta's own
      validation with no retry able to fix it (new sanitizer); a
      malformed 2xx response left a send stuck at QUEUED forever; the
      failure log leaked an unmasked phone number; the OTP template's
      shared retry policy could redeliver a stale code after a newer
      request superseded it (now a short, single retry just for that
      template). 27 new regression tests, the highest-severity fixes
      individually reverted and confirmed to reproduce their exact
      symptom. One migration — a new `provider_message_id` column, plus
      (caught only by live verification against real Postgres, not the
      SQLite test suite) widening `whatsapp_logs.status` from an
      autogenerated `VARCHAR(6)` that a new `DELIVERED` value overflowed.
      729 backend tests all pass. No frontend changes this round.
      Verified live end-to-end against the real running API, a real
      Celery worker, and real Postgres/Redis — all self-created rows
      cleaned up, zero left behind.
- [x] **F70 — Inventory + Marketing module pentest: fifteen findings
      fixed**: two modules tested together as requested. Inventory —
      `adjust_stock`'s lost-update race under concurrent writers (fixed
      with a row lock, proven against real Postgres with a threading
      probe); no validation on `adjust_stock`'s delta/reason; CSV import
      accepting negative/non-numeric prices and stock; CSV reimport
      silently resetting live stock to a stale sheet value; no audit
      trail for CSV price changes; unpaid prepaid orders hoarding stock
      forever with no rate limit on order placement (new auto-expiry
      beat task + Redis rate limit); returns restocking regardless of
      reason, including damaged/wrong items. Marketing — the same
      check-then-set DRAFT -> SCHEDULED race F69 fixed once already for
      SENDING (same atomic-claim fix); a failed dispatch permanently
      stranding a broadcast with no revert; no way to cancel a scheduled
      broadcast; a worker crash leaving a broadcast stuck SENDING
      forever with no resume (new stale-claim recovery + beat task);
      abandoned-cart/wishlist alerts ignoring WhatsApp STOP opt-out; the
      abandoned-cart schedule firing at bad IST hours; no bound on how
      far ahead a broadcast could be scheduled or on a template's
      allowed params. 30 new regression tests, several fixes individually
      reverted and confirmed to reproduce their exact symptom. One
      migration (`whatsapp_logs.broadcast_id`,
      `customers.whatsapp_opted_out_at`, `broadcasts.status` widened).
      765 backend tests all pass. No frontend changes this round.
      Verified live end-to-end against the real running API, a real
      Celery worker, and real Postgres/Redis — all self-created rows
      cleaned up, zero left behind.
- [x] **F71 — Closed the findings earlier rounds left open**: the
      OTP/customer-login/staff-login rate limiters moved to the atomic
      shared counter; registration throttled per IP against account
      enumeration; wallet adjust bounds, paginated statements and no
      staff-id leak to customers; dead Reviews Publish/Unpublish actions
      removed; and the Marketing page taught the `cancelled` status and
      the cancel endpoint F70 added on the backend only. 10 new tests,
      775 backend tests pass, verified live. No migration.
- [x] **F72 — Closed the remaining catalog/admin gaps**: admin product
      image delete (audited, promotes a new primary when needed) with a
      Remove button on the product page; category `name_ta`/
      `description_ta` returned by the API, editable in the admin forms,
      and served via `lang` on the public tree with English fallback; the
      admin top-nav overflow confirmed already gone at 390px. 5 new
      tests, 780 backend tests pass, verified live in a real browser. No
      migration.
- [x] **F73 — Orders + Payments second-pass pentest: five findings
      fixed**: cancelling an order (self-service, staff, or the F70
      auto-expiry) now gives back the wallet balance redeemed at
      checkout and the coupon redemption it consumed — both were lost
      forever before; coupon `value`/limits are bounded (no >100%
      percent, no `per_user_limit=0`, no zero/negative `usage_limit`);
      coupon codes are matched case- and whitespace-insensitively and
      stored normalized; `coupon_redemptions.order_id` is a real foreign
      key. 25 new tests, the two HIGH fixes reverted and confirmed to
      reproduce their exact symptom, and verified live. One migration. 805
      backend tests pass. A newly noticed gap (a cancelled *paid* order not
      being refunded through the gateway) was closed in F74.
- [x] **F74 — Cancelling a paid order refunds the captured payment**:
      customer and staff cancels now refund the gateway-captured amount
      to the original payment method before cancelling (fail-closed on
      gateway errors, no double refund on retry, illegal cancels never
      refund); a payment that lands after the order was auto-expired is
      refunded straight back instead of being kept. 8 new tests, both
      fixes reverted and confirmed, 813 backend tests pass, verified live
      against the real gateway class (the success path needs real Razorpay
      keys and is covered by tests only). No migration.
- [x] **F75 — Auth/session, frontend and deployment pentest: six findings
      fixed**: Google sign-up now requires the phone's OTP (it could take
      over an existing phone-only customer's account); customer refresh
      tokens rotate and a new customer logout revokes them; wrong-OTP
      guessing has a per-phone ceiling; identical JWT secrets and unset
      production CORS are refused at startup; the API and the Next app send
      security headers, with a Report-Only full CSP to be promoted after
      watching real flows. Tokens remain in `localStorage` (documented
      trade-off). 17 new tests, 830 backend tests pass, verified live. No
      migration.
- [x] **F76 — Background jobs, Razorpay/WhatsApp edges and Redis outages:
      seven findings fixed**: abandoned-cart reminders no longer repeat
      forever, and overlapping scans can't double-send (atomic claim); a
      late `payment.failed` can't overwrite a paid payment and settled
      payments ignore re-delivered captures; gateway errors are classified
      (retryable vs permanent) and an already-refunded payment counts as
      done; refund failure/success events are handled and auto-capture is
      requested explicitly; a Redis outage is a clean 503 while the catalog
      cache degrades and order placement fails open; unset WhatsApp
      credentials aren't retried and the template language is
      configurable. 27 new tests, 857 backend tests pass, verified live.
      No migration.
- [x] **F77 — Frontend tests, SEO and boundaries**: Vitest (30 unit/component
      tests) and Playwright (8 e2e specs) added; page metadata, canonicals,
      noindex for private/duplicate pages, `robots.ts`, `sitemap.ts`;
      not-found/error/global-error boundaries. Verified live; a soft-404
      regression this introduced was caught by the new e2e test and removed.
- [x] **F78 — Closing the F77 gaps**: Playwright wired into CI with a fake
      Razorpay (prepaid path covered); full CSP enforced; httpOnly cookie
      sessions replace `localStorage` tokens; account area, admin shell,
      dashboard and orders queue server-rendered; checkout/coupons/settings
      split; Tamil interface; axe-driven accessibility pass. 917 backend tests,
      66 unit tests, 53 e2e specs. The "still not" lists in each section above
      are the real remaining work.
- [x] **F79 — UI polish**: adaptive hero, placeholders, disabled buttons, Tamil typography, mobile header, product-page assurances, chart empty state.
- [x] **F80 — Admin/staff UI pass**: owner-only notice, staff workload dashboard, consistent money/dates and labelled revenue, working topbar search, responsive charts, order detail/new product layouts, admin sign-in redesign, phone fixes (filters, checkout overflow). 919 backend tests, 76 unit tests, 66 e2e specs.
- [x] **F81 — Palette**: peacock teal and copper, light and dark, chosen from four live previews.
- [x] **F82 — Rating fixes**: checkout total, customer labels, guest names, COD wording, one-row phone header, admin orders on phone, raw values, Contact side column.
- [x] **F83 — Account/Tamil/dark review fixes**: customer order details and tracking, readable dates, address label, phone account menu, policy links only when written, 404 with header, price filter, audit log wording.
- [x] **F84 — Small admin UI items**: no repeated "Guest", status tabs fit a 360px phone, "Not set yet" for empty settings.
- [x] **F85 — Admin and staff dashboards redesigned**: from a design mockup and its critique. Owner: a "Pack N orders" action in the header, one headline figure that follows the Revenue/Orders/New customers tab, a Today list, a four-stage order pipeline (the zari thread: Confirmed, Packed, In transit, Delivered), ranked sales by state and top sellers, and a "View as table" alternative for the chart. Staff: a queue ordered by urgency where the first non-empty row gets the one filled button, a greeting that follows the data, and a vertical pipeline. Both have loading skeletons, a retry on failure, and "All clear"/empty states. Backend: the dashboard summary gains `packed_count`, `in_transit_count` and `delivered_period_count` (delivered by status-log time), the staff workload gains `in_transit_count`; API types regenerated. Dark-mode notification badge contrast fixed. +2 backend and +5 frontend tests.
- [x] **F86 — Home page redesign**: from a design mockup made with the taste skill. A headline-led hero with a staggered trio of images, a one-line facts band, a four-cell category grid whose dark cell is the live Deal of the Month, a scroll-snap rail of new arrivals, a sourcing story, real reviews when there are any (one large quote and the rest beside it), and a WhatsApp signup that still routes through `/login`. Images are the store's own (banners, category banners, product photos); a woven-cloth texture stands in wherever there is none. New display face (Bricolage Grotesque, home page only), one entrance cascade and a scroll reveal that reduced-motion users do not get. The deal's deadline and its printed date are now both end of month in India time. +4 unit tests.
