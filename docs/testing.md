# Testing & Browser Compatibility Guide

## Running the Test Suites

### Backend
- **Lint & typecheck:** `cd backend && .venv311/bin/ruff check . && .venv311/bin/ruff format --check . && .venv311/bin/mypy app`
- **Full suite (PostgreSQL 16 + Redis):**
  ```bash
  cd backend
  TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test \
  REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs
  ```
- **Integration & module-boundary suite only:**
  ```bash
  cd backend
  TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test \
  REQUIRE_DB=1 .venv311/bin/pytest tests/integration -rs
  ```
  - `tests/integration/test_module_boundaries.py` enforces `context/04-system-architecture.md` one-way module boundaries via AST inspection.
  - `tests/integration/test_full_flow.py` exercises `register -> artist -> album -> upload-init -> storage PUT -> upload-complete -> FFmpeg/ffprobe processing -> READY -> search -> stream sign -> playback event -> daily rollup -> artist analytics -> trending`.

### Local Storage Testing (MinIO)
Start `minio` and `minio-init` (plus `postgres` and `redis`) with explicit local-only placeholder credentials via environment overrides:
```bash
POSTGRES_PASSWORD=local-test-placeholder \
MINIO_ROOT_USER=minioadmin \
MINIO_ROOT_PASSWORD=local-test-placeholder \
docker compose up -d --wait postgres redis minio && \
POSTGRES_PASSWORD=local-test-placeholder \
MINIO_ROOT_USER=minioadmin \
MINIO_ROOT_PASSWORD=local-test-placeholder \
docker compose run --rm minio-init
```
Then run the 4 `@pytest.mark.storage` tests:
```bash
cd backend && \
TEST_DATABASE_URL="postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test" \
REQUIRE_DB=1 REQUIRE_REDIS=1 REQUIRE_STORAGE=1 \
S3_ENDPOINT_URL="http://localhost:9000" \
S3_PUBLIC_ENDPOINT_URL="http://localhost:9000" \
S3_ACCESS_KEY_ID="minioadmin" \
S3_SECRET_ACCESS_KEY="local-test-placeholder" \
S3_BUCKET_ORIGINALS="sonara-originals" \
S3_BUCKET_MEDIA="sonara-media" \
S3_FORCE_PATH_STYLE=true \
.venv311/bin/pytest -m storage -rs
```

### Frontend
- **Lint, typecheck, production build, and unit tests:**
  ```bash
  cd frontend
  npm run lint && npm run typecheck && npm run build && npm test
  ```
- **Playwright E2E:**
  ```bash
  cd frontend
  npm run e2e
  ```

## Browser Compatibility Checklist

| Area | Chromium / Chrome | Firefox | Safari / WebKit | Notes |
|---|---|---|---|---|
| HLS fMP4 Playback (`hls.js` / native) | Tested in Playwright (`player.spec.ts`, `player-ui.spec.ts`) via `hls.js` MSE | Supported via `hls.js` MSE (verified feature detection) | Native HLS (`application/vnd.apple.mpegurl`) fallback in `lib/player/engine.ts` | Quality cap selector switches `hls.js` level; native HLS falls back to server-capped master playlist. |
| Media Session API | Supported (`navigator.mediaSession` metadata + play/pause/next/prev handlers) | Supported | Supported (iOS/macOS Safari) | Guarded by feature check (`"mediaSession" in navigator`). |
| Responsive Layout (`375px` / `768px` / `1280px`) | Verified in `e2e/design-system.spec.ts` | CSS Grid/Flexbox + Tailwind semantic tokens | CSS Grid/Flexbox + `env(safe-area-inset-bottom)` | Mobile bottom nav at `<768px`; persistent sidebar at `>=768px`. |
| Keyboard Accessibility | Verified (`Space` play/pause, `m` mute, slider `aria-*`) | Standard focus ring + ARIA | Standard focus ring + ARIA | Shortcuts ignore interactive form controls (`shouldIgnorePlayerShortcut`). |
| Security Headers & CSP | Verified in `e2e/security-headers.spec.ts` | Enforced by browser | Enforced by browser | `media-src` allows `blob:` (MSE) and configured CDN origin. |
