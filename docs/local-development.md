# Local development

## Prerequisites
Python 3.12, Node.js 22 + npm 10, Docker with Compose v2, FFmpeg ≥ 6 (needed from T15), `make`.

## First run
```bash
make env                 # creates .env from .env.example (local placeholders only)
make up                  # PostgreSQL, Redis, MinIO + bucket bootstrap (waits for health)
make backend-install     # backend/.venv + pinned dependencies
make frontend-install    # npm ci
make backend-dev         # http://localhost:8000  (docs at /docs)
make frontend-dev        # http://localhost:3000
```
Optional: `make worker` (Celery, from T14).
MinIO console: http://localhost:9001 (credentials in your `.env`).

## Checks
```bash
make check               # ruff, mypy, pytest, eslint, tsc
make frontend-build
make e2e                 # first: cd frontend && npx playwright install chromium
```

## Database tests
```bash
make up                  # PostgreSQL must be reachable (default localhost:5432)
make test-db             # only DB tests; FAILS if PostgreSQL is unreachable
make test                # everything; DB tests SKIP with a reason if PostgreSQL is down
make db-reset            # dev database: alembic downgrade base, then upgrade head
```
The suite creates and drops its own `<dbname>_test` database (override with `TEST_DATABASE_URL`, name must end in `_test`), so it never touches your dev data. The role in `DATABASE_URL` needs the `CREATEDB` privilege; the compose `POSTGRES_USER` is a superuser and already has it. Set `REQUIRE_DB=1` in CI so DB tests can never be skipped silently. Writing a DB test: request the `db_session` fixture (a session inside a rolled-back transaction); `commit()` inside the test is safe.

## Troubleshooting
- `/ready` returns 503: run `make ps`; check the failing entry in the JSON; confirm `DATABASE_URL` and `REDIS_URL` in `.env`.
- Port in use: change `POSTGRES_PORT`, `REDIS_PORT`, `MINIO_API_PORT`, `BACKEND_PORT`, `FRONTEND_PORT` in `.env`.
- Reset all local data: `docker compose down -v` (destroys volumes).
- Presigned URLs not reachable from the browser: `S3_PUBLIC_ENDPOINT_URL` must be the host the browser uses (`http://localhost:9000`).

## Running everything in containers
`docker compose --profile app up --build` starts `api` and `worker` containers too. The frontend is run on the host.
