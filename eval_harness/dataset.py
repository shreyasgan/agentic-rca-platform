"""Golden benchmark dataset for financial Text-to-SQL and SRE Causal RCA evaluation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    workflow: str  # "financial_research" | "sre_incident_rca"
    input_prompt: str
    expected_sql_keywords: List[str] = field(default_factory=list)
    expected_root_cause: Optional[str] = None
    required_citation_prefixes: List[str] = field(default_factory=list)
    max_latency_ms: float = 500.0


GOLDEN_BENCHMARK: List[EvalCase] = [
    EvalCase(
        case_id="FIN-001",
        workflow="financial_research",
        input_prompt="What was the Chase Card net charge-off rate by product in 2025Q4?",
        expected_sql_keywords=["SELECT", "card_metrics", "product", "net_charge_off_rate_pct", "2025Q4"],
        required_citation_prefixes=["sql:", "filing:"],
    ),
    EvalCase(
        case_id="FIN-002",
        workflow="financial_research",
        input_prompt="Summarize AWM ROE and AUM performance in 2026Q1.",
        expected_sql_keywords=["SELECT", "lob_financials", "AWM", "roe_pct", "2026Q1"],
        required_citation_prefixes=["sql:", "filing:"],
    ),
    EvalCase(
        case_id="FIN-003",
        workflow="financial_research",
        input_prompt="Compare 30+ day card delinquency rates across segments in 2026Q1.",
        expected_sql_keywords=["SELECT", "card_metrics", "delinquency_30d_pct", "2026Q1"],
        required_citation_prefixes=["sql:", "filing:"],
    ),
    EvalCase(
        case_id="FIN-004",
        workflow="financial_research",
        input_prompt="What was total Chase Card spend volume in 2025Q4?",
        expected_sql_keywords=["SELECT", "card_metrics", "spend_volume_bn", "2025Q4"],
        required_citation_prefixes=["sql:", "filing:"],
    ),
    EvalCase(
        case_id="SRE-001",
        workflow="sre_incident_rca",
        input_prompt="INC-2026-0891",
        expected_root_cause="token-vault-db",
        required_citation_prefixes=["dynatrace:", "splunk:", "graph:", "runbook:"],
    ),
    EvalCase(
        case_id="SRE-002",
        workflow="sre_incident_rca",
        input_prompt="INC-2026-0904",
        expected_root_cause="redis-session-cluster",
        required_citation_prefixes=["dynatrace:", "splunk:", "graph:", "runbook:"],
    ),
]
