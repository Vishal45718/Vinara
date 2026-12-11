# 09 — Code standards

## General
- Small, focused changes; one task per change set. Code should be boring, typed and tested.
- No dead code, commented-out blocks, or TODOs without a task ID.
- Public behaviour changes update the relevant `context/` file in the same change.

## Backend (Python 3.12)
**Tooling:** `ruff` (lint + format, line length 100), `mypy --strict` (pydantic plugin), `pytest`. `make backend-check` runs all three.
**Structure:** `app/modules/<module>/{models,schemas,repository,service,router,tasks}.py`. Routers are thin (parse → call service → return schema). Services hold business rules and own transactions. Repositories contain SQLAlchemy queries.
**SQLAlchemy:** 2.0 typed style (`Mapped[...]`, `mapped_column`), `select()` only, explicit eager loading, no lazy loading across module boundaries, no `session.query`. Sessions are request-scoped (`get_db`); services commit, repositories do not.
**Pydantic:** v2; separate `Create`, `Update`, `Read` schemas; `model_config = ConfigDict(from_attributes=True)` on read schemas; never return ORM objects directly.
**Errors:** raise domain exceptions (`NotFoundError`, `ConflictError`, `PermissionDeniedError`, …) defined in `app/core/errors.py` (introduced in T04: `DomainError` with `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `ConflictError`); `app/api/error_handlers.py` maps them to the error envelope in `06`. T38 extends this to validation and unhandled errors. Do not raise `HTTPException` from services.
**Async vs sync:** endpoints are plain `def` (run in FastAPI's thread pool) with sync SQLAlchemy (ADR-004). Do not call blocking code inside `async def` endpoints; do not mix.
**Settings:** only via `get_settings()`; never read `os.environ` elsewhere.
**Logging:** `logging.getLogger(__name__)`; lazy `%s` formatting; no secrets/PII; structured fields from T38.
**Celery tasks:** idempotent, take IDs not objects, set `autoretry_for` and `retry_backoff`, define time limits, no DB sessions kept across retries.
**Naming:** snake_case modules/functions, PascalCase classes, `UPPER_SNAKE` constants, plural table names, singular model classes.
**Migrations:** autogenerate, then review by hand; one per task; descriptive message; test `upgrade` and `downgrade`.

## Tests
- `tests/` mirrors `app/`. Unit tests need no network. Database tests use PostgreSQL (the compose service or a test container), never SQLite, because we rely on Postgres features.
- Each feature has: success path, validation failures, authorization failures (401/403/404), and an idempotency or edge case where relevant.
- Never weaken or delete a test to make it pass. No sleeps; use deterministic fakes for storage/queue.
- Test names state behaviour: `test_artist_cannot_edit_another_artists_song`.

## Frontend (TypeScript, Next.js App Router)
- TypeScript `strict` and `noUncheckedIndexedAccess`. No `any`; use `unknown` and narrow.
- Server Components by default; `"use client"` only for state, effects, or browser APIs (the player, forms).
- Folders: `src/app` (routes), `src/components/ui` (design-system primitives), `src/components/layout`, `src/components/<feature>`, `src/lib` (API client, utilities), `src/hooks`.
- Styling: Tailwind utilities using semantic token classes (`bg-surface`, `text-muted`, `bg-accent`). **No hex/rgb literals in components.** New colors are added as tokens in `globals.css` + `tailwind.config.ts`.
- Data fetching: a single typed API client in `src/lib/api`; no `fetch` scattered in components. Types mirror `06-api-contract.md`.
- Accessibility is part of "done": labels, focus order, `aria-*` for the player, keyboard operability, reduced motion.
- Tests: Playwright for flows (`e2e/`), `npm run typecheck`, `npm run lint`, `npm run build` before completing a UI task.

## Git
Small commits with imperative messages prefixed by the task ID (`T07: add album CRUD endpoints`). Never commit `.env`, secrets, or media files.

## Definition of done (every task)
Acceptance criteria met and verified by commands actually run; tests added; lint/type/build clean; docs, build plan, progress tracker and ADRs updated; no unrelated changes.
