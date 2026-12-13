"""Phase 7: FastAPI Backend Integration."""

from faultline.api.app import create_app
from faultline.api.service import InvestigationService

__all__ = [
    "InvestigationService",
    "create_app",
]
