"""Unit tests for MCP server, governed SQL semantic layer, RAG, GraphRAG, and Observability tools."""

import pytest
from fastapi.testclient import TestClient

from mcp_server.semantic_layer.sql_engine import SQLValidationError
from mcp_server.server import MCPServer, create_fastapi_app


def test_sql_semantic_layer_validation_and_execution():
    server = MCPServer()
    res = server.call_tool(
        "sql.query",
        {"sql": "SELECT quarter, product, net_charge_off_rate_pct FROM card_metrics WHERE quarter = '2025Q4'"},
    )
    assert res["result"]["row_count"] == 3

    with pytest.raises(SQLValidationError):
        server.call_tool("sql.query", {"sql": "DROP TABLE card_metrics"})

    with pytest.raises(SQLValidationError):
        server.call_tool("sql.query", {"sql": "SELECT * FROM secret_table"})


def test_rag_hybrid_retriever_citations():
    server = MCPServer()
    res = server.call_tool("rag.search", {"query": "token-vault-db connection pool exhaustion", "domain": "sre_runbook"})
    hits = res["result"]
    assert len(hits) >= 1
    assert hits[0]["source_id"] == "runbook:sre_token_vault_pool"


def test_graph_causal_rca_scoring():
    server = MCPServer()
    res = server.call_tool(
        "graph.causal_rca",
        {
            "symptom_service": "payments-auth-svc",
            "anomalous_services": ["api-gateway", "payments-auth-svc", "token-vault-db"],
        },
    )
    candidates = res["result"]
    assert candidates[0]["service"] == "token-vault-db"
    assert candidates[0]["causal_confidence"] >= 0.85


def test_observability_splunk_and_jira():
    server = MCPServer()
    spl_res = server.call_tool("obs.splunk_spl", {"spl": "level=ERROR | stats count by service"})
    assert spl_res["result"]["match_count"] >= 4
    assert "token-vault-db" in spl_res["result"]["stats"]

    jira_res = server.call_tool(
        "obs.draft_jira",
        {
            "summary": "[SEV1] Token vault DB pool exhaustion",
            "severity": "SEV1",
            "root_cause_service": "token-vault-db",
            "evidence_citations": ["dynatrace:INC-2026-0891"],
            "recommended_actions": ["Recycle PgBouncer pool"],
        },
    )
    assert jira_res["result"]["ticket_id"].startswith("SRE-")


def test_mcp_jsonrpc_and_fastapi_gateway():
    server = MCPServer()
    rpc_list = server.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(rpc_list["result"]["tools"]) == 8

    app = create_fastapi_app(server)
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    resp = client.post(
        "/mcp/rpc",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "sql.list_metrics", "arguments": {}}},
    )
    assert resp.status_code == 200
    assert "net_charge_off_rate" in resp.json()["result"]["result"]
