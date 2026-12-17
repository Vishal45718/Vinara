"""Imports every model module so `Base.metadata` is complete (Alembic, tests).

Add a line here when a task introduces a new models module.
"""

from __future__ import annotations

from app.modules.analytics import models as analytics_models
from app.modules.artists import models as artists_models
from app.modules.auth import models as auth_models
from app.modules.catalogue import models as catalogue_models
from app.modules.playlists import models as playlists_models
from app.modules.uploads import models as uploads_models
from app.modules.users import models as users_models

registry_loaded = True

__all__ = [
    "analytics_models",
    "artists_models",
    "auth_models",
    "catalogue_models",
    "playlists_models",
    "registry_loaded",
    "uploads_models",
    "users_models",
]
