# Sonara Local CDN Edge Proxy (`infra/edge`)

The `edge` service is the local development analogue of a CDN edge validation layer (ADR-009):

1. FastAPI (`GET /api/v1/songs/{song_id}/stream`) authorises playback, caps quality by user preference and entitlement (`64|128|320` kbps), and returns a short-lived HMAC prefix-token URL (`Cache-Control: private, no-store`):
   `http://localhost:9080/s/<token>/media/<song_id>/v<version>/aac/master.m3u8`
2. HLS clients fetch `master.m3u8`, `{kbps}k/index.m3u8`, `init.mp4`, and `seg_*.m4s` directly from `edge:9080` using relative paths under `/s/<token>/media/<song_id>/v<version>/aac/`.
3. `edge_proxy.py` validates:
   - constant-time HMAC-SHA256 signature over `(version, exp, max_quality_kbps, prefix)`
   - expiration (`now <= exp`) -> `403` when expired or tampered
   - path-prefix lock (`media/{song_id}/v{version}/{codec}/`) and traversal safety
   - bitrate directory cap (`kbps <= max_quality_kbps`) -> `403` if an unauthorised quality segment/playlist is requested directly
   - `master.m3u8` tier filtering -> strips variants above `max_quality_kbps`
4. Origin requests to `sonara-media` are signed with AWS SigV4 (`Origin Access` equivalent) so the MinIO bucket stays private (`mc anonymous set none`).
5. Signed tokens are redacted (`/s/<redacted>/...`) in both API and edge logs.

## Production CloudFront Signed-Cookie / Signed-Policy Variant

In production, replace `HmacEdgeStreamSigner` + `edge_proxy.py` with a CloudFront `StreamSigner` implementation (no API or player changes required):

- **Private S3 Origin Access Control (OAC):** `sonara-media` stays completely private; CloudFront signs origin fetches to S3 via OAC.
- **Wildcard Policy / Signed Cookies:** issue `CloudFront-Policy` (or signed policy URL) scoped to resource `https://cdn.example.com/media/<song_id>/v<version>/aac/*` with `DateLessThan` = 5 minutes (`expires_at`), or attach CloudFront signed cookies (`CloudFront-Policy`, `CloudFront-Signature`, `CloudFront-Key-Pair-Id`) and enforce `max_quality_kbps` via either a signed header/path claim verified in a CloudFront Function or per-tier prefixed manifests.
- **Caching:** variant playlists and fMP4 init/segments keep immutable/shared CDN cache keys (`media/...`) because auth claims stay out of the S3 origin key.
