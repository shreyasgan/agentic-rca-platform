"""Spec-driven multi-agent orchestrator enforcing PLAN -> GATHER -> VERIFY -> SYNTHESIZE -> ESCALATE."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from agents.llm_provider import DeterministicLocalReasoningEngine, LLMProvider
from mcp_server.server import MCPServer
from specs.memory.store import CrossPhaseMemoryStore
from specs.protocol import AgentSpec, Phase, get_agent_spec
from specs.validator import CheckpointValidator


@dataclass
class AgentRunResult:
    run_id: str
    workflow: str
    spec_version: str
    plan: Dict[str, Any]
    gather: Dict[str, Any]
    verify: Dict[str, Any]
    synthesize: Dict[str, Any]
    escalate: Dict[str, Any]
    total_latency_ms: float
    audit_trail: List[Dict[str, Any]] = field(default_factory=list)


class SpecDrivenOrchestrator:
    """Executes multi-agent workflows with strict JSON Schema checkpoints, backflow, and audit trail."""

    def __init__(
        self,
        mcp_server: Optional[MCPServer] = None,
        llm: Optional[LLMProvider] = None,
        memory: Optional[CrossPhaseMemoryStore] = None,
        validator: Optional[CheckpointValidator] = None,
    ) -> None:
        self.mcp = mcp_server or MCPServer()
        self.llm = llm or DeterministicLocalReasoningEngine()
        self.memory = memory or CrossPhaseMemoryStore(":memory:")
        self.validator = validator or CheckpointValidator()

    def _commit_phase(
        self, run_id: str, phase: Phase, payload: Dict[str, Any], attempt: int = 1
    ) -> None:
        self.validator.validate(phase, payload)
        self.memory.save_checkpoint(run_id, phase.value, payload, attempt=attempt)
        self.memory.log_audit(run_id, f"PHASE_{phase.value}_COMMITTED", {"attempt": attempt})

    def run_financial_research(
        self, question: str, spec_version: str = "v2"
    ) -> AgentRunResult:
        t0 = time.perf_counter()
        spec: AgentSpec = get_agent_spec(spec_version)
        run_id = f"fin-{uuid.uuid4().hex[:8]}"
        self.memory.log_audit(run_id, "RUN_STARTED", {"workflow": "financial_research", "spec": spec_version})

        # 1. PLAN
        tools_planned = ["sql.query", "rag.search"]
        if spec.require_multi_modal_evidence:
            tools_planned.append("graph.neighbors")
        plan_payload = {
            "run_id": run_id,
            "workflow": "financial_research",
            "spec_version": spec_version,
            "goal": f"Answer financial research question with governed evidence: {question}",
            "subtasks": [
                "Translate question into validated read-only SQL",
                "Retrieve corroborating SEC/earnings filings via Hybrid RAG",
                "Verify numerical consistency and citation grounding",
            ],
            "tools_planned": tools_planned,
            "constraints": list(spec.constraints),
        }
        self._commit_phase(run_id, Phase.PLAN, plan_payload)

        # 2. GATHER (+ optional backflow retry)
        attempt = 1
        sql_query = self.llm.generate_sql(question, spec_version=spec_version)
        sql_res, rag_hits, graph_hits = {}, [], []
        gather_payload: Dict[str, Any] = {}
        verify_payload: Dict[str, Any] = {}

        while True:
            tool_calls = []
            evidence_items = []
            modalities = set()

            sql_call = self.mcp.call_tool("sql.query", {"sql": sql_query})
            sql_res = sql_call["result"]
            tool_calls.append({"tool": "sql.query", "status": "ok", "latency_ms": sql_call["latency_ms"]})
            modalities.add("sql")
            evidence_items.append(
                {
                    "source_id": sql_res["source_id"],
                    "modality": "sql",
                    "summary": f"Returned {sql_res['row_count']} governed row(s).",
                }
            )

            rag_call = self.mcp.call_tool("rag.search", {"query": question, "domain": "financial", "top_k": 2})
            rag_hits = rag_call["result"]
            tool_calls.append({"tool": "rag.search", "status": "ok", "latency_ms": rag_call["latency_ms"]})
            modalities.add("rag")
            for hit in rag_hits:
                evidence_items.append(
                    {"source_id": hit["source_id"], "modality": "rag", "summary": hit["title"]}
                )

            if spec.require_multi_modal_evidence or attempt > 1:
                start_entity = "AWM" if "awm" in question.lower() else "CCB"
                graph_call = self.mcp.call_tool("graph.neighbors", {"start_node": start_entity, "max_hops": 2})
                graph_hits = graph_call["result"]
                tool_calls.append({"tool": "graph.neighbors", "status": "ok", "latency_ms": graph_call["latency_ms"]})
                modalities.add("graph")
                for gh in graph_hits[:2]:
                    evidence_items.append(
                        {"source_id": gh["source_id"], "modality": "graph", "summary": f"Entity {gh['node_id']}"}
                    )

            gather_payload = {
                "run_id": run_id,
                "tool_calls": tool_calls,
                "evidence_items": evidence_items,
                "modalities_covered": sorted(modalities),
            }
            self._commit_phase(run_id, Phase.GATHER, gather_payload, attempt=attempt)

            # 3. VERIFY
            issues: List[str] = []
            confidence = 0.55
            if sql_res.get("row_count", 0) > 0:
                confidence += 0.20
            else:
                issues.append("SQL query returned zero rows.")
            if rag_hits and rag_hits[0]["score"] > 0.05:
                confidence += 0.12
            if graph_hits:
                confidence += 0.08
            confidence = min(0.98, round(confidence, 3))

            needs_backflow = (
                confidence < spec.min_confidence_for_synthesis
                and attempt <= spec.max_backflow_retries
            )
            verify_payload = {
                "run_id": run_id,
                "checks_passed": len(issues) == 0 and confidence >= spec.min_confidence_for_synthesis,
                "confidence_score": confidence,
                "grounded_citations": [e["source_id"] for e in evidence_items],
                "issues": issues,
                "backflow_triggered": needs_backflow,
                "backflow_target": Phase.GATHER.value if needs_backflow else None,
            }
            self._commit_phase(run_id, Phase.VERIFY, verify_payload, attempt=attempt)

            if needs_backflow:
                self.memory.log_audit(run_id, "BACKFLOW_TRIGGERED", {"from": "VERIFY", "to": "GATHER"})
                attempt += 1
                continue
            break

        # 4. SYNTHESIZE
        brief = self.llm.synthesize_financial_brief(
            question=question,
            sql_result=sql_res,
            rag_hits=rag_hits,
            graph_hits=graph_hits,
            spec_version=spec_version,
        )
        escalation_required = verify_payload["confidence_score"] < spec.escalation_confidence_threshold
        synth_payload = {
            "run_id": run_id,
            "executive_summary": brief["executive_summary"],
            "findings": brief["findings"],
            "citations": brief["citations"],
            "confidence_score": verify_payload["confidence_score"],
            "escalation_required": escalation_required,
            "sql_query": sql_query,
            "root_cause_service": None,
        }
        self._commit_phase(run_id, Phase.SYNTHESIZE, synth_payload)

        # 5. ESCALATE
        escalate_payload = {
            "run_id": run_id,
            "escalated": escalation_required,
            "severity": "SEV3" if escalation_required else "NONE",
            "reason": (
                "Confidence below threshold; routed for analyst review."
                if escalation_required
                else "All financial governance and grounding checks passed."
            ),
            "jira_ticket_id": None,
            "recommended_actions": ["Review SQL output and SEC filing citations."],
        }
        self._commit_phase(run_id, Phase.ESCALATE, escalate_payload)

        total_ms = round((time.perf_counter() - t0) * 1000, 3)
        return AgentRunResult(
            run_id=run_id,
            workflow="financial_research",
            spec_version=spec_version,
            plan=plan_payload,
            gather=gather_payload,
            verify=verify_payload,
            synthesize=synth_payload,
            escalate=escalate_payload,
            total_latency_ms=total_ms,
            audit_trail=self.memory.get_audit_trail(run_id),
        )

    def run_sre_incident_rca(
        self, incident_id: str, spec_version: str = "v2"
    ) -> AgentRunResult:
        t0 = time.perf_counter()
        spec: AgentSpec = get_agent_spec(spec_version)
        run_id = f"sre-{uuid.uuid4().hex[:8]}"
        self.memory.log_audit(run_id, "RUN_STARTED", {"workflow": "sre_incident_rca", "spec": spec_version})

        # 1. PLAN
        tools_planned = ["obs.dynatrace_problem", "obs.splunk_spl", "rag.search"]
        if spec.require_graph_causal_scoring:
            tools_planned.append("graph.causal_rca")
        plan_payload = {
            "run_id": run_id,
            "workflow": "sre_incident_rca",
            "spec_version": spec_version,
            "goal": f"Perform causal root-cause analysis and triage for incident {incident_id}",
            "subtasks": [
                "Inspect Dynatrace golden signals and anomalous services",
                "Correlate error logs via Splunk SPL",
                "Score causal dependency paths via GraphRAG and match SRE runbooks",
            ],
            "tools_planned": tools_planned,
            "constraints": list(spec.constraints),
        }
        self._commit_phase(run_id, Phase.PLAN, plan_payload)

        # 2. GATHER
        tool_calls = []
        evidence_items = []
        modalities = set()

        dt_call = self.mcp.call_tool("obs.dynatrace_problem", {"problem_id": incident_id})
        dynatrace = dt_call["result"]
        tool_calls.append({"tool": "obs.dynatrace_problem", "status": "ok", "latency_ms": dt_call["latency_ms"]})
        modalities.add("observability")
        evidence_items.append(
            {
                "source_id": dynatrace["source_id"],
                "modality": "observability",
                "summary": dynatrace.get("title", "Dynatrace incident"),
            }
        )

        anomalous = dynatrace.get("anomalous_services", [])
        impacted = dynatrace.get("impacted_service", "")
        spl_query = f"level=ERROR | stats count by service"
        sp_call = self.mcp.call_tool("obs.splunk_spl", {"spl": spl_query})
        splunk = sp_call["result"]
        tool_calls.append({"tool": "obs.splunk_spl", "status": "ok", "latency_ms": sp_call["latency_ms"]})
        evidence_items.append(
            {
                "source_id": splunk["source_id"],
                "modality": "observability",
                "summary": f"Matched {splunk['match_count']} error logs.",
            }
        )

        causal_candidates: List[Dict[str, Any]] = []
        if spec.require_graph_causal_scoring and impacted:
            g_call = self.mcp.call_tool(
                "graph.causal_rca",
                {"symptom_service": impacted, "anomalous_services": anomalous},
            )
            causal_candidates = g_call["result"]
            tool_calls.append({"tool": "graph.causal_rca", "status": "ok", "latency_ms": g_call["latency_ms"]})
            modalities.add("graph")
            if causal_candidates:
                evidence_items.append(
                    {
                        "source_id": causal_candidates[0]["source_id"],
                        "modality": "graph",
                        "summary": f"Top causal candidate: {causal_candidates[0]['service']}",
                    }
                )

        runbook_query = f"{impacted} {' '.join(anomalous)} {dynatrace.get('title', '')}"
        rb_call = self.mcp.call_tool("rag.search", {"query": runbook_query, "domain": "sre_runbook", "top_k": 2})
        runbooks = rb_call["result"]
        tool_calls.append({"tool": "rag.search", "status": "ok", "latency_ms": rb_call["latency_ms"]})
        modalities.add("rag")
        for rb in runbooks:
            evidence_items.append({"source_id": rb["source_id"], "modality": "rag", "summary": rb["title"]})

        gather_payload = {
            "run_id": run_id,
            "tool_calls": tool_calls,
            "evidence_items": evidence_items,
            "modalities_covered": sorted(modalities),
        }
        self._commit_phase(run_id, Phase.GATHER, gather_payload)

        # 3. VERIFY
        rca = self.llm.synthesize_sre_rca(
            incident_id=incident_id,
            dynatrace=dynatrace,
            splunk=splunk,
            causal_candidates=causal_candidates,
            runbooks=runbooks,
            spec_version=spec_version,
        )
        confidence = round(min(0.99, rca["causal_confidence"]), 3)
        verify_payload = {
            "run_id": run_id,
            "checks_passed": bool(dynatrace.get("found")) and confidence >= spec.min_confidence_for_synthesis,
            "confidence_score": confidence,
            "grounded_citations": rca["citations"],
            "issues": [] if dynatrace.get("found") else ["Incident not found in Dynatrace."],
            "backflow_triggered": False,
            "backflow_target": None,
        }
        self._commit_phase(run_id, Phase.VERIFY, verify_payload)

        # 4. SYNTHESIZE
        severity = dynatrace.get("severity", "SEV2")
        escalation_required = severity in ("SEV1", "SEV2") or confidence < spec.escalation_confidence_threshold
        synth_payload = {
            "run_id": run_id,
            "executive_summary": rca["executive_summary"],
            "findings": rca["findings"],
            "citations": rca["citations"],
            "confidence_score": confidence,
            "escalation_required": escalation_required,
            "sql_query": None,
            "root_cause_service": rca["root_cause_service"],
        }
        self._commit_phase(run_id, Phase.SYNTHESIZE, synth_payload)

        # 5. ESCALATE (Draft JIRA ticket for SEV1/SEV2)
        jira_id = None
        if escalation_required:
            jira_call = self.mcp.call_tool(
                "obs.draft_jira",
                {
                    "summary": f"[{severity}] RCA for {incident_id}: {rca['root_cause_service']}",
                    "severity": severity,
                    "root_cause_service": rca["root_cause_service"],
                    "evidence_citations": rca["citations"],
                    "recommended_actions": rca["recommended_actions"],
                },
            )
            jira_id = jira_call["result"]["ticket_id"]

        escalate_payload = {
            "run_id": run_id,
            "escalated": escalation_required,
            "severity": severity if escalation_required else "NONE",
            "reason": f"Automated {severity} escalation with JIRA ticket drafted." if escalation_required else "No escalation required.",
            "jira_ticket_id": jira_id,
            "recommended_actions": rca["recommended_actions"],
        }
        self._commit_phase(run_id, Phase.ESCALATE, escalate_payload)

        total_ms = round((time.perf_counter() - t0) * 1000, 3)
        return AgentRunResult(
            run_id=run_id,
            workflow="sre_incident_rca",
            spec_version=spec_version,
            plan=plan_payload,
            gather=gather_payload,
            verify=verify_payload,
            synthesize=synth_payload,
            escalate=escalate_payload,
            total_latency_ms=total_ms,
            audit_trail=self.memory.get_audit_trail(run_id),
        )
