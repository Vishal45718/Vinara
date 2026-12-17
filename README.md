# Vinara

A music streaming platform in the style of mainstream streaming apps: artists upload, listeners search and play (adaptive HLS at 64/128/320 kbps), build playlists, like songs and follow artists, and artists get play analytics. Built as a **modular monolith** and developed in small, verifiable tasks, many of them by AI coding agents.

> Status: foundation (tasks **T01–T04** done). Health/readiness endpoints, a UI shell with placeholder pages, local infrastructure, a PostgreSQL test harness, the core database schema, register/login endpoints, full documentation and a 46-task build plan exist. No business endpoints yet. See `context/14-progress-tracker.md`.

## Architecture at a glance
```
Browser ─► Next.js (App Router) ─► FastAPI modular monolith ─► PostgreSQL
   │                                   │  enqueue                (metadata only)
   │ presigned PUT (originals)         ▼
   ├──────────────────────────►  Redis ─► Celery worker (FFmpeg → AAC HLS renditions)
   │ signed HLS manifest/segments        │
   └──────────── CDN / edge ◄── Object storage (MinIO locally, S3 in production)
```
Key decisions: audio never in PostgreSQL; direct-to-storage uploads; no transcoding in request handlers; immutable versioned object keys; segments served by CDN/storage, not FastAPI; storage/search/queue/CDN behind interfaces. Details in `context/04-system-architecture.md` and `context/15-architecture-decisions.md`.

## Quick start
Prerequisites: Python 3.12, Node.js 22, Docker (Compose v2), FFmpeg ≥ 6 (from T15), `make`.
```bash
make env              # .env from .env.example (placeholders; edit if ports clash)
make up               # PostgreSQL, Redis, MinIO + buckets
make backend-install  # venv + pinned deps
make frontend-install # npm ci
make backend-dev      # API:      http://localhost:8000  (/docs, /health, /ready)
make frontend-dev     # Web app:  http://localhost:3000
```
MinIO console: http://localhost:9001. More in `docs/local-development.md`.

## Commands
| Command | Purpose |
|---|---|
| `make help` | List all targets |
| `make up` / `make down` / `make logs` / `make ps` | Local infrastructure |
| `make compose-config` | Validate `docker-compose.yml` |
| `make backend-dev` / `make worker` / `make migrate` | Run API, Celery worker, migrations |
| `make lint` `make typecheck` `make test` | Backend ruff / mypy (strict) / pytest |
| `make backend-check` | All backend checks |
| `make frontend-check` / `make frontend-build` | ESLint + `tsc` / production build |
| `make e2e` | Playwright (run `npx playwright install chromium` once) |
| `make check` | Backend and frontend static checks + backend tests |
| `make capacity` | Print the capacity model behind `context/03` |

## Repository layout
```
AGENTS.md CLAUDE.md GEMINI.md   agent instructions (AGENTS.md is authoritative)
context/                        15 numbered documents: requirements, architecture, DB, API, build plan, progress
docs/                           practical guides
backend/app/                    core/ db/ api/ platform/ worker/ modules/{auth,users,artists,catalogue,uploads,streaming,search,playlists,analytics,observability}
backend/alembic/                migrations
frontend/src/                   app/ (route groups (app) and (auth)), components/{ui,layout}, lib/
infra/ scripts/ .claude/        helper scripts, capacity model, Claude commands
```

## Development guide
1. Open `context/14-progress-tracker.md` for the exact next task, then its entry in `context/13-build-plan.md`.
2. Implement only that task, with tests. Run the verification commands listed in the task.
3. Update the build plan, progress tracker and ADRs. Commit with the task ID (`T02: …`).
For AI agents, give a short prompt such as: *"Read AGENTS.md and implement the next task."* The rules in `AGENTS.md` handle the rest.

## Configuration
All configuration is via environment variables; `.env.example` documents each one. Never commit `.env`. Production secrets must come from a secret manager.

## Documentation index
`context/01-project-overview` · `02-requirements` (includes the audit of the original brief) · `03-capacity-planning` · `04-system-architecture` · `05-database-design` · `06-api-contract` · `07-audio-upload-and-streaming` · `08-security` · `09-code-standards` · `10-ui-design-guidelines` · `11-observability` · `12-library-and-dependency-notes` · `13-build-plan` · `14-progress-tracker` · `15-architecture-decisions`.

## License
Not yet chosen.
