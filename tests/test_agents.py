"""End-to-end tests for Workflow A (Financial Research) and Workflow B (SRE Causal RCA)."""

from agents.workflows import run_financial_research, run_sre_incident_rca


def test_workflow_a_financial_research_v2():
    res = run_financial_research(
        "What was the Chase Card net charge-off rate by product in 2025Q4?",
        spec_version="v2",
    )
    assert res.workflow == "financial_research"
    assert res.verify["checks_passed"] is True
    assert res.synthesize["confidence_score"] >= 0.80
    assert any(c.startswith("sql:") for c in res.synthesize["citations"])
    assert any(c.startswith("filing:") for c in res.synthesize["citations"])
    assert len(res.audit_trail) >= 6


def test_workflow_b_sre_incident_rca_v2_vs_v1():
    res_v1 = run_sre_incident_rca("INC-2026-0891", spec_version="v1")
    res_v2 = run_sre_incident_rca("INC-2026-0891", spec_version="v2")

    # v1 stops at the symptom service; v2 uses GraphRAG causal scoring to pinpoint token-vault-db
    assert res_v1.synthesize["root_cause_service"] == "payments-auth-svc"
    assert res_v2.synthesize["root_cause_service"] == "token-vault-db"
    assert res_v2.escalate["escalated"] is True
    assert res_v2.escalate["jira_ticket_id"].startswith("SRE-")
