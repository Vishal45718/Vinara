# Sonara Backup and Restore Guide

## 1. What Is Backed Up

| Store | Data | Strategy |
|---|---|---|
| PostgreSQL 16 | Users, artists, albums, songs, variants, playlists, likes/follows, partitioned `playback_events`, daily rollups | Continuous WAL archiving + scheduled `pg_basebackup` / logical `pg_dump` |
| Object Storage (S3/MinIO) | `sonara-originals` (immutable source audio), `sonara-media` (HLS manifests & segments) | Bucket versioning + cross-region replication (or MinIO erasure coding `×1.5`) |
| Redis / Valkey | Ephemeral rate-limit windows, 5-min trending cache, Celery broker queue | AOF (`--appendonly yes` in `docker-compose.yml`); API/DB remain source of truth |

## 2. Logical Backup & Restore Procedure (PostgreSQL)

```bash
# Backup (custom format, compressed)
pg_dump --format=custom --no-owner --no-privileges \
  --dbname="$DATABASE_URL" --file="sonara_$(date -u +%Y%m%dT%H%M%SZ).dump"

# Restore into a fresh target database
createdb sonara_restore
pg_restore --no-owner --no-privileges --exit-on-error \
  --dbname="postgresql://sonara:***@localhost:5432/sonara_restore" sonara_backup.dump

# Verify Alembic head & schema integrity
cd backend && DATABASE_URL="postgresql+psycopg://..." .venv311/bin/alembic current
```

## 3. Verification Status

- **Schema & migration round-trip:** Verified via `cd backend && TEST_DATABASE_URL=... REQUIRE_DB=1 .venv311/bin/pytest tests/db/test_migrations.py -rs` against PostgreSQL `16.6` (`localhost:5433`).
- **Logical `pg_dump` / `pg_restore` drill:** `pg_dump` and `pg_restore` client binaries are not installed in this host environment; run the procedure in §2 in staging/CI with `postgresql-client-16` before production cutover.
