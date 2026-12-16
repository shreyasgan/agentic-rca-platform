"""High-level entrypoints for Workflow A (Financial Research) and Workflow B (SRE Causal RCA)."""

from __future__ import annotations

from agents.orchestrator import AgentRunResult, SpecDrivenOrchestrator


def run_financial_research(question: str, spec_version: str = "v2") -> AgentRunResult:
    """Workflow A: Evidence-backed Financial Research & Text-to-SQL Brief."""
    return SpecDrivenOrchestrator().run_financial_research(question=question, spec_version=spec_version)


def run_sre_incident_rca(incident_id: str, spec_version: str = "v2") -> AgentRunResult:
    """Workflow B: SRE Incident Triage & Causal Root-Cause Analysis (RCA)."""
    return SpecDrivenOrchestrator().run_sre_incident_rca(incident_id=incident_id, spec_version=spec_version)
