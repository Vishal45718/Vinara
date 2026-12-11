# 01 — Project overview

## What Sonara is
Sonara is a music streaming platform modelled on the core experience of mainstream streaming apps: artists upload music, listeners search, play, build playlists, like songs and follow artists, and artists see how their music is played. It is original work with its own branding and design.

## Goals
- Serve a catalogue of ~30 million songs to ~499,000 registered users.
- Adaptive-bitrate playback at 64, 128 and 320 kbps.
- Artist self-service upload pipeline with background transcoding.
- Playback event tracking that can support royalty analytics.
- Production-minded observability (logs, metrics, errors, health checks).
- A codebase that AI coding agents can extend safely through small, well-specified tasks.

## Non-goals (for now)
- Payments, subscriptions, royalty payout calculation and tax handling.
- Social features beyond follow/like, podcasts, video, lyrics, DRM.
- Native mobile apps (the web app must be responsive and installable later as a PWA).
- Microservices. We build a modular monolith and split only when measurements demand it.
- Recommendation engines or ML. "Trending" is a simple, explainable aggregate.

## Users and roles
| Role | Capabilities |
|---|---|
| Listener | Search, play, playlists, likes, follows, profile and preferences. |
| Artist | Everything a listener can do, plus manage an artist profile, albums, songs and uploads; view own analytics. |
| Admin | Moderation and operations (takedown, reprocess). Minimal in the first iterations. |

## Technology stack (fixed; changes require an ADR)
- Backend: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (sync), Alembic, PostgreSQL 16.
- Background: Redis, Celery, FFmpeg.
- Storage: MinIO locally (S3 API); AWS S3 or any S3-compatible service later; CDN in production.
- Frontend: Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS 3.
- Tests: pytest, Playwright, `tsc`, ESLint.
- Infra: Docker, Docker Compose, environment-variable configuration.

## Repository map
```
AGENTS.md  CLAUDE.md  GEMINI.md  README.md  Makefile  docker-compose.yml  .env.example
context/    numbered project documents (source of truth for agents)
docs/       supporting technical documentation
scripts/    reproducible tooling (capacity model)
infra/      infrastructure helper scripts
backend/    FastAPI modular monolith, Celery worker, Alembic
frontend/   Next.js application
.claude/    reusable Claude commands
```

## How work proceeds
Work is split into small tasks (`T01`, `T02`, …) in `13-build-plan.md`. Each session implements exactly one task, verifies it, then updates `14-progress-tracker.md`. See `AGENTS.md`.
