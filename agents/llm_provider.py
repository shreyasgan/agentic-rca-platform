"""Pluggable LLM provider interface with a deterministic offline reasoning engine."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List


class LLMProvider(ABC):
    """Abstract interface for plugging in OpenAI, Anthropic, Bedrock, or local reasoning."""

    @abstractmethod
    def generate_sql(self, question: str, spec_version: str = "v2") -> str:
        """Translate a natural-language financial question into a governed SQL query."""

    @abstractmethod
    def synthesize_financial_brief(
        self,
        question: str,
        sql_result: Dict[str, Any],
        rag_hits: List[Dict[str, Any]],
        graph_hits: List[Dict[str, Any]],
        spec_version: str = "v2",
    ) -> Dict[str, Any]:
        """Synthesize an evidence-backed financial research brief."""

    @abstractmethod
    def synthesize_sre_rca(
        self,
        incident_id: str,
        dynatrace: Dict[str, Any],
        splunk: Dict[str, Any],
        causal_candidates: List[Dict[str, Any]],
        runbooks: List[Dict[str, Any]],
        spec_version: str = "v2",
    ) -> Dict[str, Any]:
        """Synthesize an SRE root-cause analysis with confidence and mitigation actions."""


class DeterministicLocalReasoningEngine(LLMProvider):
    """Offline deterministic reasoning engine for reproducible testing and CI evaluation."""

    def generate_sql(self, question: str, spec_version: str = "v2") -> str:
        q = question.lower()
        quarter_match = re.search(r"(202[56]q[1-4])", q)
        quarter = quarter_match.group(1).upper() if quarter_match else None

        if "charge-off" in q or "charge off" in q or "nco" in q:
            where = f" WHERE quarter = '{quarter}'" if quarter else ""
            if spec_version == "v1":
                # v1 omits product grouping when not explicitly forced
                return f"SELECT quarter, ROUND(AVG(net_charge_off_rate_pct), 2) AS avg_nco_pct FROM card_metrics{where} GROUP BY quarter ORDER BY quarter"
            return (
                f"SELECT quarter, product, segment, net_charge_off_rate_pct "
                f"FROM card_metrics{where} ORDER BY quarter, net_charge_off_rate_pct DESC"
            )

        if "delinquency" in q:
            where = f" WHERE quarter = '{quarter}'" if quarter else ""
            return (
                f"SELECT quarter, product, segment, delinquency_30d_pct "
                f"FROM card_metrics{where} ORDER BY quarter, delinquency_30d_pct DESC"
            )

        if "spend" in q or "volume" in q:
            where = f" WHERE quarter = '{quarter}'" if quarter else ""
            return (
                f"SELECT quarter, ROUND(SUM(spend_volume_bn), 2) AS total_spend_bn "
                f"FROM card_metrics{where} GROUP BY quarter ORDER BY quarter"
            )

        if "roe" in q or "awm" in q or "aum" in q or "revenue" in q:
            where_clauses = []
            if quarter:
                where_clauses.append(f"quarter = '{quarter}'")
            for lob in ("AWM", "CCB", "CIB"):
                if lob.lower() in q:
                    where_clauses.append(f"lob = '{lob}'")
            where = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            return (
                f"SELECT quarter, lob, revenue_bn, net_income_bn, roe_pct, aum_trillion "
                f"FROM lob_financials{where} ORDER BY quarter, roe_pct DESC"
            )

        return "SELECT quarter, lob, revenue_bn, roe_pct FROM lob_financials ORDER BY quarter, lob"

    def synthesize_financial_brief(
        self,
        question: str,
        sql_result: Dict[str, Any],
        rag_hits: List[Dict[str, Any]],
        graph_hits: List[Dict[str, Any]],
        spec_version: str = "v2",
    ) -> Dict[str, Any]:
        rows = sql_result.get("rows", [])
        findings: List[str] = []
        citations: List[str] = [sql_result.get("source_id", "sql:governed_semantic_layer")]

        if rows:
            top_row = rows[0]
            formatted = ", ".join(f"{k}={v}" for k, v in top_row.items())
            findings.append(f"Governed SQL returned {len(rows)} row(s); leading record: {formatted}.")
            if len(rows) > 1:
                last_row = rows[-1]
                formatted_last = ", ".join(f"{k}={v}" for k, v in last_row.items())
                findings.append(f"Comparison record: {formatted_last}.")

        if rag_hits and (spec_version == "v2" or len(findings) == 0):
            top_doc = rag_hits[0]
            findings.append(f"Filing corroboration ({top_doc['title']}): {top_doc['snippet']}")
            citations.append(top_doc["source_id"])

        if graph_hits and spec_version == "v2":
            entities = ", ".join(h["node_id"] for h in graph_hits[:3])
            findings.append(f"Entity graph lineage links query scope to: {entities}.")
            citations.append(graph_hits[0]["source_id"])

        summary = (
            f"Evidence-backed financial brief for '{question}': "
            f"verified {len(rows)} governed SQL record(s) across {len(citations)} citation(s)."
        )
        return {
            "executive_summary": summary,
            "findings": findings or ["No matching financial records found."],
            "citations": list(dict.fromkeys(citations)),
        }

    def synthesize_sre_rca(
        self,
        incident_id: str,
        dynatrace: Dict[str, Any],
        splunk: Dict[str, Any],
        causal_candidates: List[Dict[str, Any]],
        runbooks: List[Dict[str, Any]],
        spec_version: str = "v2",
    ) -> Dict[str, Any]:
        impacted = dynatrace.get("impacted_service", "unknown-service")
        severity = dynatrace.get("severity", "SEV2")

        # v1 relies only on the symptom service without GraphRAG causal ranking
        if spec_version == "v1" or not causal_candidates:
            root_cause = impacted
            causal_conf = 0.62
        else:
            top_candidate = causal_candidates[0]
            root_cause = top_candidate["service"]
            causal_conf = top_candidate["causal_confidence"]

        citations = [dynatrace.get("source_id", f"dynatrace:{incident_id}")]
        findings = [
            f"Dynatrace {incident_id} ({severity}) impacted {impacted} with anomalous services: "
            f"{', '.join(dynatrace.get('anomalous_services', []))}."
        ]

        if splunk.get("match_count", 0) > 0:
            citations.append(splunk["source_id"])
            stats = splunk.get("stats", {})
            findings.append(f"Splunk SPL matched {splunk['match_count']} log event(s); error breakdown: {stats}.")

        if causal_candidates and spec_version == "v2":
            top = causal_candidates[0]
            citations.append(top["source_id"])
            findings.append(
                f"GraphRAG causal path {' -> '.join(top['dependency_path'])} scored "
                f"{top['service']} as primary root cause (confidence={top['causal_confidence']})."
            )

        recommended_actions = ["Verify service health dashboards and alert on-call owner."]
        if runbooks:
            rb = runbooks[0]
            citations.append(rb["source_id"])
            findings.append(f"Matched runbook {rb['title']}: {rb['snippet']}")
            recommended_actions = [
                f"Execute mitigation per {rb['title']}.",
                f"Isolate and remediate {root_cause} saturation/errors.",
                "Monitor golden signals (p99 latency, error rate) for 15 minutes post-mitigation.",
            ]

        summary = (
            f"Causal RCA for {incident_id} ({severity}): primary root cause identified as "
            f"'{root_cause}' (impacting '{impacted}') with confidence {causal_conf:.2f}."
        )
        return {
            "executive_summary": summary,
            "root_cause_service": root_cause,
            "causal_confidence": causal_conf,
            "findings": findings,
            "citations": list(dict.fromkeys(citations)),
            "recommended_actions": recommended_actions,
        }
