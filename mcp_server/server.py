"""Runnable MCP (Model Context Protocol) JSON-RPC 2.0 server with stdio & FastAPI HTTP adapters."""

from __future__ import annotations

import json
import sys
import time
from typing import Any, Callable, Dict, List

from fastapi import FastAPI
from pydantic import BaseModel

from mcp_server.graph.knowledge_graph import KnowledgeGraph
from mcp_server.observability.tools import ObservabilityToolbox
from mcp_server.rag.retriever import HybridRAGRetriever
from mcp_server.semantic_layer.sql_engine import GovernedSemanticLayer


class MCPToolSpec(BaseModel):
    name: str
    modality: str
    description: str
    input_schema: Dict[str, Any]


class MCPServer:
    """JSON-RPC 2.0 MCP server unifying SQL, RAG, GraphRAG, and Observability tools."""

    def __init__(self) -> None:
        self.sql = GovernedSemanticLayer()
        self.rag = HybridRAGRetriever()
        self.graph = KnowledgeGraph()
        self.obs = ObservabilityToolbox()
        self._tools: Dict[str, Callable[..., Any]] = {}
        self._specs: Dict[str, MCPToolSpec] = {}
        self._register_default_tools()

    def _register(
        self,
        name: str,
        modality: str,
        description: str,
        input_schema: Dict[str, Any],
        handler: Callable[..., Any],
    ) -> None:
        self._tools[name] = handler
        self._specs[name] = MCPToolSpec(
            name=name, modality=modality, description=description, input_schema=input_schema
        )

    def _register_default_tools(self) -> None:
        self._register(
            "sql.list_metrics",
            "sql",
            "List canonical financial & Chase Card metrics in the governed semantic layer.",
            {"type": "object", "properties": {}},
            lambda **_: self.sql.list_canonical_metrics(),
        )
        self._register(
            "sql.query",
            "sql",
            "Execute a validated read-only SQL query against the governed semantic layer.",
            {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]},
            lambda sql: self.sql.execute_query(sql),
        )
        self._register(
            "rag.search",
            "rag",
            "Hybrid TF-IDF + n-gram search over financial filings and SRE runbooks.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "domain": {"type": "string"},
                    "top_k": {"type": "integer"},
                },
                "required": ["query"],
            },
            lambda query, domain=None, top_k=3: self.rag.search(query=query, domain=domain, top_k=top_k),
        )
        self._register(
            "graph.neighbors",
            "graph",
            "Multi-hop traversal over entity & microservice dependency graph.",
            {
                "type": "object",
                "properties": {
                    "start_node": {"type": "string"},
                    "max_hops": {"type": "integer"},
                    "relation": {"type": "string"},
                },
                "required": ["start_node"],
            },
            lambda start_node, max_hops=3, relation=None: self.graph.multi_hop_neighbors(
                start_node=start_node, max_hops=max_hops, relation=relation
            ),
        )
        self._register(
            "graph.causal_rca",
            "graph",
            "Score candidate root-cause services reachable from an impacted symptom service.",
            {
                "type": "object",
                "properties": {
                    "symptom_service": {"type": "string"},
                    "anomalous_services": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["symptom_service", "anomalous_services"],
            },
            lambda symptom_service, anomalous_services: self.graph.score_causal_root_causes(
                symptom_service=symptom_service, anomalous_services=anomalous_services
            ),
        )
        self._register(
            "obs.dynatrace_problem",
            "observability",
            "Fetch Dynatrace golden signals and anomalous services for an incident ID.",
            {"type": "object", "properties": {"problem_id": {"type": "string"}}, "required": ["problem_id"]},
            lambda problem_id: self.obs.get_dynatrace_problem(problem_id=problem_id),
        )
        self._register(
            "obs.splunk_spl",
            "observability",
            "Run a Splunk-style SPL query over simulated service logs.",
            {"type": "object", "properties": {"spl": {"type": "string"}}, "required": ["spl"]},
            lambda spl: self.obs.query_splunk_spl(spl=spl),
        )
        self._register(
            "obs.draft_jira",
            "observability",
            "Draft an automated SRE JIRA incident ticket with evidence citations.",
            {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "severity": {"type": "string"},
                    "root_cause_service": {"type": "string"},
                    "evidence_citations": {"type": "array", "items": {"type": "string"}},
                    "recommended_actions": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["summary", "severity", "root_cause_service", "evidence_citations", "recommended_actions"],
            },
            lambda **kwargs: self.obs.draft_jira_ticket(**kwargs),
        )

    def list_tools(self) -> List[Dict[str, Any]]:
        return [spec.model_dump() for spec in self._specs.values()]

    def call_tool(self, name: str, arguments: Dict[str, Any] | None = None) -> Dict[str, Any]:
        if name not in self._tools:
            raise KeyError(f"Unknown MCP tool: {name}")
        t0 = time.perf_counter()
        result = self._tools[name](**(arguments or {}))
        latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            "tool": name,
            "modality": self._specs[name].modality,
            "latency_ms": latency_ms,
            "result": result,
        }

    def handle_jsonrpc(self, request: Dict[str, Any]) -> Dict[str, Any]:
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}
        try:
            if method == "tools/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.list_tools()}}
            if method == "tools/call":
                name = params["name"]
                arguments = params.get("arguments", {})
                res = self.call_tool(name, arguments)
                return {"jsonrpc": "2.0", "id": req_id, "result": res}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def run_stdio(self) -> None:
        """Read newline-delimited JSON-RPC 2.0 requests from stdin and write responses to stdout."""
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            req = json.loads(line)
            resp = self.handle_jsonrpc(req)
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


def create_fastapi_app(mcp_server: MCPServer | None = None) -> FastAPI:
    """Create a lightweight OpenAPI/FastAPI HTTP gateway for the MCP server."""
    server = mcp_server or MCPServer()
    app = FastAPI(
        title="JPMC Agentic RCA & Research MCP Gateway",
        version="0.2.0",
        description="JSON-RPC 2.0 & REST adapter for governed SQL, Hybrid RAG, GraphRAG, and Observability tools.",
    )

    @app.get("/health")
    def health() -> Dict[str, str]:
        return {"status": "ok", "service": "mcp-gateway"}

    @app.get("/mcp/tools")
    def list_tools() -> Dict[str, Any]:
        return {"tools": server.list_tools()}

    @app.post("/mcp/rpc")
    def rpc_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
        return server.handle_jsonrpc(payload)

    return app


if __name__ == "__main__":
    MCPServer().run_stdio()
