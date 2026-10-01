# Single-VPS release procedure

These are deployment assets, not evidence that a live deployment is complete.
Target: Ubuntu 24.04, Python 3.11/3.12, Node 24, PostgreSQL 16 and private Redis.
Do not use the development docker-compose.yml in production.

## Provision once

1. Create an unprivileged OS user `fashion`. Keep release directories under
   `/srv/fashion/releases/<commit>` and point `/srv/fashion/current` to the approved release.
   Release source/virtualenv should be operator-owned, not writable by the service user.
2. Install PostgreSQL, Redis, nginx, Python venv support, Node 24 and PDF runtime
   packages: `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core fonts-noto-core`.
3. Bind PostgreSQL and Redis to loopback/private interfaces. Firewall public access
   to 5432, 6379, 8000 and 3000. Only 80/443 and restricted SSH should be public.
   Enable Redis AOF persistence and `maxmemory-policy noeviction`: revoked sessions
   and queued jobs must not be silently evicted. Set memory limits appropriate to the VPS.
4. Create `fashion_store` owned by a dedicated `fashion_migrator` role, plus a
   separate `fashion_app` LOGIN role with no superuser/CREATEDB/CREATEROLE/BYPASSRLS.
   Use unique passwords; never run the API as the migration role or postgres.
5. Create `/etc/fashion/backend.env` from `backend/.env.example`, root-owned mode 0600
   (systemd reads it before switching user). Set ENVIRONMENT=production, DEBUG=false,
   SQL_ECHO=false, ENABLE_DOCS=false, explicit HTTPS CORS origins and all real provider
   credentials. Generate each of the three security keys independently with
   `openssl rand -hex 32`. Preserve FIELD_ENCRYPTION_KEY in encrypted off-host backups.
   Runtime DATABASE_URL must use `fashion_app`. Store migration credentials separately.
6. Create `/etc/fashion/frontend.env` with the HTTPS API origin (no trailing slash)
   in NEXT_PUBLIC_API_BASE_URL and any enabled public OAuth/Maps settings. Build and
   runtime must use identical public settings; NEXT_PUBLIC_* values are compiled in.
   Also set NEXT_PUBLIC_SITE_URL to the public storefront origin. Sessions are httpOnly
   cookies on the storefront's own origin: nginx routes `https://<shop domain>/api/` to the
   API (see nginx.conf), and the storefront domain must be listed in the backend's
   CORS_ORIGINS (the CSRF check compares the browser's Origin against that list).
7. Obtain real TLS certificates for the storefront/API domains. Replace example
   domains/certificate paths in nginx.conf. If using a CDN, separately configure
   its trusted IP ranges; never trust arbitrary client X-Forwarded-For headers.

## Each release

1. Require green backend/frontend CI and review the release diff. From backend run
   `python -m venv .venv`, `.venv/bin/pip install -r requirements.txt`.
   From frontend run `npm ci`, `npm run lint`, `npm run build` with the public env set.
2. Take an encrypted, off-host PostgreSQL backup **before** migration. With a private
   libpq service file configured, use `pg_dump --dbname=service=fashion_backup --format=custom --file=<unique-backup-path>`.
   Do not put database passwords in command-line arguments or commit environment files.
3. With the migration environment set, run `.venv/bin/alembic upgrade head` and
   `.venv/bin/alembic check`; apply runtime-grants.sql as the migration owner.
   Do not run schema migrations automatically from every web worker.
4. For a new store only, use `python -m scripts.bootstrap_owner --name ... --phone ... --email ...`
   (password prompt); configure settings, serviceable pincodes, tax, catalog and published policies.
5. Ensure frontend `.next/cache` and `.next/server/app` exist and are writable by
   fashion (Next's fetch cache and ISR output respectively). Switch `current`
   to the new release. Install the systemd unit templates and validate with
   `systemd-analyze verify /etc/systemd/system/fashion-*.service`.
   Run `nginx -t` before reloading nginx. Enable/start API, web, worker and exactly
   one Beat service. Gracefully stop old workers before removing an old release.
6. With the runtime production environment loaded, run `.venv/bin/python -m scripts.preflight`.
   Verify public `/ready` returns 200; `/health` only tests process liveness.
   Monitor `/ready`, worker/Beat state, disk space, queue age, provider failures and backups.

## Required staging acceptance before taking orders

- On isolated PostgreSQL/Redis, run migrations and `ENVIRONMENT=test python -m scripts.production_smoke`.
  Never run the synthetic-data smoke script on production.
- Exercise a Razorpay sandbox checkout, authenticated capture webhook, duplicate webhook,
  cancellation/refund, COD fulfillment/remittance, invoice download, and privacy redaction.
- Deliver WhatsApp/SMTP only to approved test recipients; verify opt-out and provider webhooks.
  Configure payment/webhook credentials in their provider dashboards. OAuth redirect origins,
  Cloudinary uploads, SPF/DKIM/DMARC and WhatsApp template approval are external prerequisites.
- Restore a backup into a **new isolated database**, run `alembic check`, compare row counts
  and verify encrypted fields using the backed-up encryption key. Set the backup frequency,
  retention, recovery time and alert recipient with the operator. A dump alone is not a restore test.
- Review storefront business details, prices, tax setup, shipping/return/privacy pages and
  approved notification templates before enabling live payment credentials.

## Rollback

Keep the previous release and pre-migration backup. Revert the release symlink and
restart all four services only if the previous code supports the migrated schema.
Do not blindly downgrade migrations or restore over a live database: restore into a
new database and reconcile orders/payments accepted after the backup before cutover.
Keep the migration account out of all long-running processes.
