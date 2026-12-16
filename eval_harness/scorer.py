"""Deterministic rubric / LLM-as-judge scorer for SQL accuracy, faithfulness, groundedness, and RCA."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from agents.orchestrator import AgentRunResult
from eval_harness.dataset import EvalCase


@dataclass
class CaseScore:
    case_id: str
    workflow: str
    spec_version: str
    sql_accuracy: Optional[float]
    rca_accuracy: Optional[float]
    groundedness: float
    faithfulness: float
    latency_ms: float
    estimated_cost_usd: float


def score_case(case: EvalCase, result: AgentRunResult) -> CaseScore:
    synth = result.synthesize
    citations = synth.get("citations", [])

    # 1. SQL accuracy (for financial_research)
    sql_acc: Optional[float] = None
    if case.workflow == "financial_research":
        sql_text = (synth.get("sql_query") or "").lower()
        hits = sum(1 for kw in case.expected_sql_keywords if kw.lower() in sql_text)
        sql_acc = round(hits / max(1, len(case.expected_sql_keywords)), 3)

    # 2. RCA root-cause accuracy (for sre_incident_rca)
    rca_acc: Optional[float] = None
    if case.workflow == "sre_incident_rca":
        rca_acc = 1.0 if synth.get("root_cause_service") == case.expected_root_cause else 0.0

    # 3. Groundedness: fraction of required citation prefixes present in synthesis citations
    prefix_hits = sum(
        1
        for pref in case.required_citation_prefixes
        if any(c.startswith(pref) for c in citations)
    )
    groundedness = round(prefix_hits / max(1, len(case.required_citation_prefixes)), 3)

    # 4. Faithfulness: every synthesis citation must exist in verified gather evidence
    gathered_ids = {item["source_id"] for item in result.gather.get("evidence_items", [])}
    verified_count = sum(1 for c in citations if c in gathered_ids)
    faithfulness = round(verified_count / max(1, len(citations)), 3) if citations else 0.0

    # 5. Simulated token cost estimate (deterministic proxy based on tool calls + findings)
    est_tokens = 350 + 120 * len(result.gather.get("tool_calls", [])) + 40 * len(synth.get("findings", []))
    est_cost = round((est_tokens / 1_000_000) * 3.0, 6)

    return CaseScore(
        case_id=case.case_id,
        workflow=case.workflow,
        spec_version=result.spec_version,
        sql_accuracy=sql_acc,
        rca_accuracy=rca_acc,
        groundedness=groundedness,
        faithfulness=faithfulness,
        latency_ms=result.total_latency_ms,
        estimated_cost_usd=est_cost,
    )
