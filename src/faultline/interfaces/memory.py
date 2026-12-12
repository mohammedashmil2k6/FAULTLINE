"""Persistent investigation memory interface."""

from typing import Protocol, runtime_checkable

from faultline.models.investigation import EngineeringReport, InvestigationState


@runtime_checkable
class InvestigationStore(Protocol):
    """Storage contract for saving and retrieving prior investigations."""

    def save_state(self, state: InvestigationState) -> None:
        """Persist or update the current investigation state."""
        ...

    def load_state(self, investigation_id: str) -> InvestigationState | None:
        """Load an investigation state by ID, or return None if absent."""
        ...

    def save_report(self, report: EngineeringReport) -> None:
        """Persist the final engineering report."""
        ...

    def search_similar(self, bug_description: str, limit: int = 5) -> list[EngineeringReport]:
        """Retrieve relevant historical reports for reference (never trusted blindly)."""
        ...
