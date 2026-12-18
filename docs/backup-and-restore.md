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

## 3. Executed Restore Drill (Local Verification)

- **Date:** 2026-12-18
- **Environment:** PostgreSQL `16.6` (`sonara-postgres-1` on `localhost:5433`), `backend/.venv311` (Python `3.11.18`), Alembic migrations `0001`–`0009`.
- **Commands executed:**
  1. Created isolated source/target `_test` databases and ran `.venv311/bin/alembic upgrade head` on source (`1.05 s`).
  2. `docker exec sonara-postgres-1 pg_dump --format=custom --no-owner --no-privileges -U sonara <src_db>` (`0.14 s`, `55,181` bytes).
  3. `docker exec -i sonara-postgres-1 pg_restore --no-owner --no-privileges --exit-on-error -U sonara -d <dst_db>` (`0.78 s`).
  4. Verified `alembic_version = 0009`, `18` public tables, `songs` table present, and dropped both temporary databases.
