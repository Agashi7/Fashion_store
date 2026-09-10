# Decisions — repo addendum to Master Plan §2

The Master Development Plan (doc 00) and Reconciled Specification (v2.0)
are treated as fixed source documents in this repo — they are not edited
here. Any decision that changes what those documents specify is recorded
in this file instead, per doc 00 §12 ("Changes to scope are recorded... not
absorbed silently into a sprint").

| # | Decision | Resolution | Rationale | Date |
|---|---|---|---|---|
| D-DB1 | Database engine | Changed from **SQL Server** (as specified in the Reconciled Spec's "Stack at a Glance" and Technical Architecture) to **PostgreSQL** | SQL Server's paid tiers (Standard/Enterprise) are core-licensed and expensive (~$3,700+/core, 4-core minimum), which sits against the spec's own repeated "single VPS, single shop, don't over-engineer" philosophy (the same inconsistency Resolution Note #4 calls out elsewhere in the spec). SQL Server Express is a free, legally-production-usable alternative but caps out at 10GB/database and ~4 cores. PostgreSQL is free at any scale, open-source, mature, and the backend was already built against SQLAlchemy + Alembic with a portable schema (fixed-length string UUIDs, naive-UTC timestamps, no SQL-Server-specific types), so the swap was a driver/connection-string change, not a schema rewrite. Approved by the user in this session. | 2026-09-10 |

Impact if reversed: revert `DATABASE_URL` to an `mssql+pyodbc://` URL, swap `psycopg2-binary` back for `pyodbc` in `backend/requirements.txt`, and restore the ODBC Driver 18 install steps in `backend/Dockerfile` / the `sqlserver` service in `docker-compose.yml`. No ORM model or migration changes are needed either way — the schema was kept dialect-neutral throughout.
