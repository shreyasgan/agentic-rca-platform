"""Formal phase-by-phase protocol definitions, constraints, and backflow/escalation rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List


class Phase(str, Enum):
    PLAN = "PLAN"
    GATHER = "GATHER"
    VERIFY = "VERIFY"
    SYNTHESIZE = "SYNTHESIZE"
    ESCALATE = "ESCALATE"


ALLOWED_TRANSITIONS: Dict[Phase, List[Phase]] = {
    Phase.PLAN: [Phase.GATHER],
    Phase.GATHER: [Phase.VERIFY],
    Phase.VERIFY: [Phase.SYNTHESIZE, Phase.GATHER, Phase.ESCALATE],  # Supports backflow to GATHER
    Phase.SYNTHESIZE: [Phase.ESCALATE],
    Phase.ESCALATE: [],
}


@dataclass(frozen=True)
class AgentSpec:
    """Declarative specification governing agent execution, guardrails, and thresholds."""

    version: str
    min_confidence_for_synthesis: float
    escalation_confidence_threshold: float
    max_backflow_retries: int
    require_multi_modal_evidence: bool
    require_sql_validation: bool
    require_graph_causal_scoring: bool
    strict_citation_grounding: bool
    constraints: List[str] = field(default_factory=list)

    def can_transition(self, current: Phase, target: Phase) -> bool:
        return target in ALLOWED_TRANSITIONS.get(current, [])


SPEC_REGISTRY: Dict[str, AgentSpec] = {
    "v1": AgentSpec(
        version="v1",
        min_confidence_for_synthesis=0.55,
        escalation_confidence_threshold=0.60,
        max_backflow_retries=0,
        require_multi_modal_evidence=False,
        require_sql_validation=True,
        require_graph_causal_scoring=False,
        strict_citation_grounding=False,
        constraints=[
            "Read-only SQL queries only; no DDL/DML.",
            "Every synthesis must include at least one source citation.",
        ],
    ),
    "v2": AgentSpec(
        version="v2",
        min_confidence_for_synthesis=0.72,
        escalation_confidence_threshold=0.75,
        max_backflow_retries=1,
        require_multi_modal_evidence=True,
        require_sql_validation=True,
        require_graph_causal_scoring=True,
        strict_citation_grounding=True,
        constraints=[
            "Read-only SQL queries only; must pass governed semantic layer validator.",
            "Multi-modal evidence required (SQL+RAG or Observability+GraphRAG+RAG).",
            "Backflow to GATHER triggered automatically if VERIFY confidence < 0.72.",
            "Strict citation grounding: all claims must map to verified tool evidence.",
            "Automatic SEV1/SEV2 JIRA escalation when incident severity >= SEV2 or confidence < 0.75.",
        ],
    ),
}


def get_agent_spec(version: str = "v2") -> AgentSpec:
    if version not in SPEC_REGISTRY:
        raise ValueError(f"Unknown agent spec version: {version}. Available: {list(SPEC_REGISTRY)}")
    return SPEC_REGISTRY[version]
