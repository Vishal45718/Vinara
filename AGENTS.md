# AGENTS.md — Shared instructions for all AI coding agents

Project: **Sonara**, a Spotify-style music streaming platform (modular monolith).
These rules apply to every agent (Claude, Gemini, Codex, Cursor, etc.) and every session.
`CLAUDE.md` and `GEMINI.md` point here. If instructions conflict, this file wins unless the human says otherwise.

## 1. Mandatory start-of-task routine

Before writing any code for a task:

1. Read `context/14-progress-tracker.md` (current state, exact next task).
2. Read `context/13-build-plan.md` and find the task entry.
3. Read the context files relevant to the task (see the map below).
4. Read the existing code you will touch. Understand it before changing it.
5. State the **task ID** and a **short implementation plan** (3–8 bullets) before editing.

Context map:

| Working on | Read |
|---|---|
| Anything | `01`, `02`, `15` |
| Capacity, limits, sizing | `03` |
| Module boundaries, infra | `04`, `12` |
| Tables, migrations, models | `05` |
| Endpoints, schemas | `06` |
| Upload, transcoding, playback | `07` |
| Auth, validation, secrets | `08` |
| Code style, tests, layout | `09` |
| Frontend/UI | `10` |
| Logs, metrics, health | `11` |

(`context/NN-*.md` — file names are in `context/`.)

## 2. Task discipline

- Pick **only the next unchecked task** in `context/13-build-plan.md`, unless the human names a different task.
- Never skip tasks. Never combine unrelated tasks. Implement only the requested scope.
- Never mark a task complete because its documentation exists. Complete means the acceptance criteria were **actually verified**.
- Never recreate working files. Edit them. Do not rewrite a file to change a few lines.
- If a task is too large for one session, stop at a clean boundary and record that in the progress tracker; do not leave a half-working tree.

## 3. Finishing a task

1. Add tests for the feature (backend: pytest; frontend: Playwright / type checks as appropriate).
2. Run the relevant checks (`make check` or the specific commands listed in the task). **Never claim a command passed unless you ran it and saw it pass.** If a tool is unavailable, say so plainly.
3. Fix regressions you introduced before declaring the task done.
4. Update `context/13-build-plan.md` (tick the task) and `context/14-progress-tracker.md` (completed IDs, state, files, commands run, known issues, exact next task ID).
5. Record any significant architectural decision in `context/15-architecture-decisions.md`.
6. Report: task ID, what changed, commands run with results, known limitations, next task ID. Then stop.

## 4. Permanent engineering rules

1. No credentials, API keys, or secrets in code, docs, tests, or compose files. Use environment variables; keep `.env.example` current with placeholders only.
2. **Never transcode or process audio inside an API request handler.** Enqueue a Celery job.
3. Audio bytes never go into PostgreSQL. Only object-storage keys and metadata.
4. Clients upload straight to object storage with presigned URLs. FastAPI never proxies audio uploads or segments.
5. Do not add libraries, services, or frameworks that are not justified by the current task. Record any addition in `context/12-library-and-dependency-notes.md`.
6. Do not silently change the stack or the database design. If a decision must change, explain why and add an entry to `context/15-architecture-decisions.md` (status `Superseded` for the old one).
7. Keep modules decoupled: a module imports another module only through its public `service` interface, never its models or routers directly (see `context/04-system-architecture.md`).
8. Storage, queue, CDN, and search sit behind interfaces so providers can be swapped.
9. Immutable, versioned object keys: `…/{song_id}/v{version}/…`. Never overwrite an existing object key.
10. Pin dependency versions. Check compatibility before bumping.
11. Keep commits and diffs small and reviewable.

## 5. Debugging rule

If the same failure persists after **one** reasonable corrective attempt, stop making speculative changes. Investigate the root cause (read logs, reproduce minimally, check versions and docs), then explain the proposed fix before applying it.

## 6. Code conventions (summary; details in `context/09-code-standards.md`)

- Python 3.12, fully type-annotated, `ruff` (lint + format) and `mypy` clean.
- FastAPI routers are thin; business logic lives in `service.py`; DB access in `repository.py`; Pydantic schemas in `schemas.py`; SQLAlchemy models in `models.py`.
- SQLAlchemy 2.0 style only (`select()`, `Mapped[...]`, `mapped_column`). Alembic for every schema change. Never edit an applied migration.
- Frontend: TypeScript strict, App Router, server components by default, `"use client"` only where needed. Style with Tailwind classes that reference semantic tokens (no hardcoded hex values in components).
- Errors: raise domain exceptions; map to a consistent JSON error envelope (see `06-api-contract.md`).

## 7. Commands

```
make help          # list targets
make up            # start PostgreSQL, Redis, MinIO (+ bucket bootstrap)
make backend-dev   # run API with reload
make worker        # run Celery worker
make frontend-dev  # run Next.js dev server
make check         # backend lint/types/tests + frontend lint/typecheck
make test          # backend tests
make e2e           # Playwright (needs browsers installed)
```

## 8. Do not

- Do not implement future tasks "while you are there".
- Do not leave TODOs without a task ID or an entry in the progress tracker's known issues.
- Do not weaken a test to make it pass. Fix the cause.
- Do not commit `.env`, generated media, or `node_modules`.
