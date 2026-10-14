"""Imports every ORM model module so `Base.metadata` is complete for Alembic.

Add one import line per module as its models are created, e.g.:

    from app.identity import models as identity_models  # noqa: F401
"""

from app.core.db import Base

metadata = Base.metadata

__all__ = ["metadata"]
