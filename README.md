# Spec-Driven Multi-Agent Platform (MCP + GraphRAG + Causal RCA & Eval Harness)

A runnable, offline-verifiable Python platform for **spec-driven multi-agent orchestration** across two regulated enterprise workflows:
1. **Workflow A — Financial Research & Governed Text-to-SQL Brief:** Translates natural-language financial and Chase Card queries into validated read-only SQL, corroborates numbers against SEC/earnings filings via hybrid RAG, and links entities via a knowledge graph.
2. **Workflow B — SRE Incident Triage & Causal Root-Cause Analysis (RCA):** Correlates Dynatrace golden signals, Splunk SPL error logs, multi-hop GraphRAG dependency scoring, and SRE runbooks to identify the underlying root-cause service and draft a SEV1/SEV2 JIRA ticket.

Every phase transition (`PLAN -> GATHER -> VERIFY -> SYNTHESIZE -> ESCALATE`) is validated against JSON Schema checkpoints and persisted to a SQLite cross-phase memory store with an audit trail.

---

## Architecture

```mermaid
flowchart TD
    User[Query / Incident ID] --> Orch[SpecDrivenOrchestrator]
    Orch --> Plan[1. PLAN<br/>JSON Schema Check]
    Plan --> Gather[2. GATHER<br/>MCP Tool Calls]
    Gather --> Verify[3. VERIFY<br/>Confidence & Grounding]
    Verify -->|Confidence < Threshold<br/>Backflow Retry| Gather
    Verify --> Synth[4. SYNTHESIZE<br/>Cited Brief / RCA]
    Synth --> Escalate[5. ESCALATE<br/>SEV1/SEV2 JIRA Draft]

    Orch <--> Mem[(SQLite Cross-Phase<br/>Memory & Audit Log)]
    Gather <--> MCP[MCP Server<br/>JSON-RPC 2.0 / FastAPI]

    MCP --> SQL[Governed SQLite<br/>Semantic Layer]
    MCP --> RAG[Hybrid TF-IDF + N-gram<br/>Filings & Runbooks]
    MCP --> Graph[In-Memory GraphRAG<br/>Causal Path Scorer]
    MCP --> Obs[Observability Tools<br/>Dynatrace / Splunk / JIRA]

    Eval[Eval Harness CLI<br/>v1 vs v2 A/B Parity] --> Orch
    Eval --> Gate[CI Merge Gate<br/>Pass / Fail Exit Code]
```

---

## Verified Eval Harness Scoreboard (`v1` vs `v2`)

Actual output from running `python3 -m eval_harness.cli --output-dir eval_artifacts`:

**Merge Gate Status:** `PASS`

| Metric | Spec v1 (Baseline) | Spec v2 (Candidate) | Delta (v2 - v1) | Gate Threshold | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| SQL Accuracy | 0.95 | 1.0 | +0.05 | >= 0.9 | PASS |
| RCA Root-Cause Accuracy | 0.0 | 1.0 | +1.0 | >= 1.0 | PASS |
| Groundedness | 0.5833 | 1.0 | +0.4167 | >= 0.95 | PASS |
| Faithfulness | 1.0 | 1.0 | 0.0 | >= 0.95 | PASS |
| Avg Latency (ms) | 4.2787 | 3.7288 | -0.5499 | <= 250.0 | PASS |

- **Why `v2` outperforms `v1`:**
  - `v1` stops SRE triage at the reported symptom service (`payments-auth-svc`, `fraud-scoring-svc`), yielding `0.0` root-cause accuracy. `v2` enables `graph.causal_rca`, traversing `DEPENDS_ON` edges to pinpoint `token-vault-db` and `redis-session-cluster`.
  - `v2` enforces multi-modal evidence gathering (`SQL + RAG + Graph` or `Observability + Graph + RAG`), raising groundedness from `0.5833` to `1.0`.
- **Unit & Integration Tests:** `pytest -v` passes `11/11` tests covering schema validation, SQL injection/DDL blocking, RAG citation retrieval, GraphRAG causal scoring, Splunk SPL parsing, FastAPI MCP gateway, both workflows, and the A/B eval harness.

---

## Quickstart

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run unit & integration tests
pytest -v

# 3. Run A/B parity evaluation & CI merge gate
python3 -m eval_harness.cli --output-dir eval_artifacts

# 4. (Optional) Start the FastAPI MCP HTTP gateway
uvicorn mcp_server.server:create_fastapi_app --factory --host 0.0.0.0 --port 8000

# 5. (Optional) Run the MCP server over stdio (JSON-RPC 2.0)
python3 -m mcp_server.server
```

---

## Key Trade-Offs, Failure Modes, and Limits

See [docs/ADR.md](docs/ADR.md) for full architectural decision records. Summary of practical limits:
- **SQL Validator:** Uses regex allow-listing (`SELECT`/`WITH` + approved tables) rather than a full SQL AST parser (`sqlglot`); sufficient for the SQLite reference layer, but production requires AST parsing plus DB-level read-only roles.
- **Offline Reasoning Engine:** Defaults to `DeterministicLocalReasoningEngine` so CI and local tests are 100% reproducible without API keys. Production deployments swap in an OpenAI/Anthropic/Bedrock implementation of `LLMProvider`.
- **Causal Graph Assumptions:** Scores anomalous leaf dependencies higher than edge callers. Multi-root-cause outages or cyclic service graphs would require temporal change-point correlation alongside topology weights.

---

## Repository Layout

- `specs/` — Phase protocol (`PLAN -> GATHER -> VERIFY -> SYNTHESIZE -> ESCALATE`), `v1`/`v2` agent specs, JSON Schema checkpoint validators (`specs/schemas/`), and SQLite cross-phase memory store (`specs/memory/`).
- `mcp_server/` — JSON-RPC 2.0 MCP server (`stdio` + FastAPI HTTP gateway) unifying `semantic_layer/`, `rag/`, `graph/`, and `observability/`.
- `agents/` — `SpecDrivenOrchestrator`, pluggable `LLMProvider`, and end-to-end workflows (`workflows.py`).
- `eval_harness/` — Golden benchmark dataset, deterministic rubric scorer, A/B parity runner, and CLI merge gate.
- `tests/` — Pytest suite covering all layers.
- `docs/ADR.md` — Architecture Decision Records.

---

## Resume Bullets (Tailored for JPMC Agentic AI / SRE / Analytics Roles)

- **Spec-Driven Multi-Agent Platform:** Architected a phase-gated multi-agent orchestrator (`PLAN -> GATHER -> VERIFY -> SYNTHESIZE -> ESCALATE`) with Draft 2020-12 JSON Schema checkpoint validation, bounded backflow retries, and a SQLite cross-phase audit store.
- **Unified MCP Gateway (SQL + RAG + GraphRAG + Observability):** Built a JSON-RPC 2.0 / FastAPI MCP server exposing a governed read-only SQL semantic layer (canonical Chase Card & LOB metrics), hybrid TF-IDF/n-gram filing & runbook retriever, and in-memory dependency GraphRAG.
- **Causal SRE Root-Cause Analysis:** Implemented multi-hop GraphRAG causal path scoring fused with Dynatrace golden signals, Splunk SPL log aggregation, and automated SEV1/SEV2 JIRA ticket drafting, lifting RCA root-cause accuracy from `0.0` (symptom-only baseline) to `1.0` on benchmark incidents.
- **Automated CI/CD Eval Harness & Merge Gate:** Built an A/B parity evaluation harness measuring SQL accuracy, RCA accuracy, groundedness, faithfulness, and latency across agent spec versions, gating GitHub Actions CI merges on non-regression thresholds.
