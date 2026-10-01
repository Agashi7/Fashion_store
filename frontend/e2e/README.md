# End-to-end tests (Playwright)

These drive a real browser against a real stack. They **place real orders**, so use a throwaway database.

```bash
# 1. Backend, on a dedicated database
createdb fashion_store_e2e
export DATABASE_URL=postgresql+psycopg2://USER:PASS@localhost:5432/fashion_store_e2e ENVIRONMENT=local
cd backend && alembic upgrade head
E2E_OWNER_PASSWORD='choose-one' python -m scripts.e2e_seed     # idempotent
uvicorn app.main:app --port 8000

# 2. Frontend (production build is closest to what ships)
cd frontend
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 npm run dev      # or build + start

# 3. Specs
E2E_ADMIN_PASSWORD='choose-one' npm run test:e2e
```

Env vars: `E2E_BASE_URL` (default `http://localhost:3000`), `E2E_ADMIN_IDENTIFIER`, `E2E_ADMIN_PASSWORD`
(admin specs skip when unset), `E2E_CHROMIUM_PATH` (use an installed Chromium instead of Playwright's download).

Cleanup: `dropdb fashion_store_e2e` — nothing else is touched. `e2e_seed` refuses staging/production.
