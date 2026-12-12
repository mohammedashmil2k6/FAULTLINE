"""Phase 4: Investigation State Machine, Tools, LLM Clients, and Hypothesis Engine."""

from faultline.agent.engine import InvestigationEngine
from faultline.agent.hypotheses import HypothesisManager
from faultline.agent.llm_clients import (
    LlamaCppLLMProvider,
    OllamaLLMProvider,
    create_llm_provider,
)
from faultline.agent.tools import build_investigation_registry

__all__ = [
    "HypothesisManager",
    "InvestigationEngine",
    "LlamaCppLLMProvider",
    "OllamaLLMProvider",
    "build_investigation_registry",
    "create_llm_provider",
]
