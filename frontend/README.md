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
- **EN/TA is a toggle, not routing.** `src/lib/i18n/locale.tsx` holds a
  `LocaleProvider` + `pickLocalized(en, ta, locale)` — there's no `/ta/...`
  URL tree; the backend already stores bilingual content as paired
  columns (`products.name` / `name_ta`, etc.), so the frontend's only job
  is picking which field to render, with a fallback to English wherever a
  `_ta` field is null.
- **Design tokens live in `globals.css`** as CSS custom properties, a
  neutral placeholder palette (not the "indigo" or "black and red"
  directions explored in the standalone PDP mockup — neither was
  confirmed as the final brand). Swap the values there once a direction
  is settled.

## Phase status

- [x] **F1 — Foundation**: Next.js 16 scaffold, Axios API client + silent
      refresh, dual auth (customer/staff), EN/TA toggle, base layout,
      generated API types
- [ ] F2 — Catalog & Discovery
- [ ] F3 — Cart & Checkout
- [ ] F4 — Payments & Orders
- [ ] F5 — Account
- [ ] F6 — Admin Foundation & Fulfillment
- [ ] F7 — Admin Operations
