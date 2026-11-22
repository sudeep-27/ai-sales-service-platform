"""Imports every ORM model module so `Base.metadata` is complete for Alembic."""

from app.ai.llm import models as ai_models  # noqa: F401
from app.assistant import models as assistant_models  # noqa: F401
from app.audit import models as audit_models  # noqa: F401
from app.catalog import models as catalog_models  # noqa: F401
from app.core.db import Base
from app.crm import models as crm_models  # noqa: F401
from app.engagement import models as engagement_models  # noqa: F401
from app.feedback import models as feedback_models  # noqa: F401
from app.fieldservice import models as fieldservice_models  # noqa: F401
from app.identity import models as identity_models  # noqa: F401
from app.inventory import models as inventory_models  # noqa: F401
from app.knowledge import models as knowledge_models  # noqa: F401
from app.recommendations import models as recommendation_models  # noqa: F401
from app.sales import models as sales_models  # noqa: F401
from app.support import models as support_models  # noqa: F401
from app.tenancy import models as tenancy_models  # noqa: F401

metadata = Base.metadata

__all__ = ["metadata"]
