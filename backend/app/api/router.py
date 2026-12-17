"""Router composition. Each module mounts its own router here when its task is implemented."""

from __future__ import annotations

from fastapi import APIRouter

from app.api import health
from app.modules.analytics.router import artists_analytics_router, trending_router
from app.modules.analytics.router import router as analytics_router
from app.modules.artists.router import albums_router
from app.modules.artists.router import router as artists_router
from app.modules.auth.router import router as auth_router
from app.modules.catalogue.router import albums_router as public_albums_router
from app.modules.catalogue.router import artists_songs_router, discover_router
from app.modules.catalogue.router import router as catalogue_router
from app.modules.observability.router import router as observability_router
from app.modules.playlists.library_router import (
    artists_follow_router,
    songs_like_router,
    users_library_router,
)
from app.modules.playlists.router import router as playlists_router
from app.modules.search.router import router as search_router
from app.modules.streaming.router import router as streaming_router
from app.modules.uploads.router import router as uploads_router
from app.modules.users.router import router as users_router

# Unversioned operational endpoints.
root_router = APIRouter()
root_router.include_router(health.router)
root_router.include_router(observability_router)

# Business API, mounted under /api/v1. Module routers are added by their build-plan tasks:
#   auth (T04/T05), artists (T06/T07), catalogue (T08-T10), uploads (T12/T13),
#   streaming (T18), search (T23), playlists (T26/T27), analytics (T21).
api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(artists_router)
api_v1_router.include_router(albums_router)
api_v1_router.include_router(public_albums_router)
api_v1_router.include_router(artists_songs_router)
api_v1_router.include_router(streaming_router)
api_v1_router.include_router(uploads_router)
api_v1_router.include_router(catalogue_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(artists_analytics_router)
api_v1_router.include_router(trending_router)
api_v1_router.include_router(discover_router)
api_v1_router.include_router(search_router)
api_v1_router.include_router(search_router)
api_v1_router.include_router(playlists_router)
api_v1_router.include_router(songs_like_router)
api_v1_router.include_router(artists_follow_router)
api_v1_router.include_router(users_library_router)
