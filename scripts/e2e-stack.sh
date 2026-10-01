#!/usr/bin/env bash
# Boots everything the Playwright suite needs against a THROWAWAY database and
# runs it. Used by CI and usable locally.
#
#   scripts/e2e-stack.sh            # needs Postgres + Redis reachable via the vars below
#
# Env (defaults suit a local dev box / the CI service containers):
#   E2E_DATABASE_URL  postgresql+psycopg2://USER:PASS@localhost:5432/fashion_store_e2e
#   E2E_REDIS_URL     redis://localhost:6379/5
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export E2E_ADMIN_PASSWORD="${E2E_ADMIN_PASSWORD:-E2e-Passw0rd!x}"
export E2E_WEBHOOK_SECRET="${E2E_WEBHOOK_SECRET:-e2e-webhook-secret}"
PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"; [ -x "$PY" ] || PY=python
PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT

cd "$ROOT/backend"
export ENVIRONMENT=local
export DATABASE_URL="${E2E_DATABASE_URL:?set E2E_DATABASE_URL to a throwaway database}"
export REDIS_URL="${E2E_REDIS_URL:-redis://localhost:6379/5}"
export CELERY_BROKER_URL="${CELERY_BROKER_URL:-memory://}" CELERY_RESULT_BACKEND="${CELERY_RESULT_BACKEND:-cache+memory://}"
export CUSTOMER_JWT_SECRET="${CUSTOMER_JWT_SECRET:-e2e-customer-secret-32-characters-min}"
export STAFF_JWT_SECRET="${STAFF_JWT_SECRET:-e2e-staff-secret-32-characters-minimum}"
export FIELD_ENCRYPTION_KEY="${FIELD_ENCRYPTION_KEY:-e2e-field-encryption-key-32-chars-min}"
export CORS_ORIGINS='["http://localhost:3000"]'
export RAZORPAY_KEY_ID=rzp_test_e2e RAZORPAY_KEY_SECRET=e2e RAZORPAY_WEBHOOK_SECRET="$E2E_WEBHOOK_SECRET"
export RAZORPAY_API_BASE_URL=http://127.0.0.1:9099/v1

"$PY" -m alembic upgrade head
# Rate-limit counters live in Redis (15 orders/IP/hour): start every run clean.
"$PY" -c "import os, redis; redis.from_url(os.environ['REDIS_URL']).flushdb()"
E2E_OWNER_PASSWORD="$E2E_ADMIN_PASSWORD" "$PY" -m scripts.e2e_seed
"$PY" -m scripts.fake_razorpay --port 9099 & PIDS+=($!)
"$PY" -m uvicorn app.main:app --port 8000 --log-level warning & PIDS+=($!)

cd "$ROOT/frontend"
export NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 NEXT_E2E_ALLOW_LOCAL_API=1
if [ -z "${E2E_SKIP_BUILD:-}" ]; then npm run build; fi
./node_modules/.bin/next start -p 3000 & PIDS+=($!)

for url in http://localhost:8000/ready http://localhost:3000/robots.txt http://127.0.0.1:9099/docs; do
  for _ in $(seq 1 60); do curl -fs "$url" >/dev/null 2>&1 && break; sleep 1; done
  curl -fs "$url" >/dev/null || { echo "not up: $url"; exit 1; }
done
npx playwright test "$@"
