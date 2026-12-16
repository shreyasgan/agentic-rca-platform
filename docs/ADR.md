# Architecture Decision Records (ADR)

This document records the core technical choices, trade-offs, failure modes, and operational limits of `jpmc-agentic-rca-platform`.

---

## ADR-001: JSON Schema Phase Checkpoints Instead of Free-Form Agent Loops

- **Context:** Multi-step agents that pass unstructured text between prompts silently drop citations, skip verification, or hallucinate tool outputs.
- **Decision:** Enforce a fixed state machine (`PLAN -> GATHER -> VERIFY -> SYNTHESIZE -> ESCALATE`) where every phase output is validated against a Draft 2020-12 JSON Schema (`specs/schemas/*.json`) before being persisted to SQLite (`specs/memory/store.py`).
- **Trade-offs:**
  - *Pros:* Deterministic contract enforcement, replayable cross-phase state, explicit backflow (`VERIFY -> GATHER`) bounded by `max_backflow_retries`, and a queryable audit log.
  - *Cons:* Adding a new field to a workflow requires updating the corresponding schema file; rigid phases are less flexible for open-ended exploratory chat.
- **Failure Modes & Limits:** Schema validation catches structural and type violations, not subtle semantic errors inside valid strings. Semantic errors are caught downstream by the `VERIFY` checks and the `eval_harness`.

---

## ADR-002: Unified MCP Server (JSON-RPC 2.0) Across Four Tool Modalities

- **Context:** Financial research and SRE triage both require combining structured data, unstructured text, topology graphs, and operational telemetry. Coupling agents directly to database or API clients makes testing and governance difficult.
- **Decision:** Expose all 8 tools behind a single MCP JSON-RPC 2.0 server (`mcp_server/server.py`) with both a `stdio` transport (for CLI/IDE agents) and a FastAPI HTTP adapter (`/mcp/rpc`, `/mcp/tools`).
- **Trade-offs:**
  - *Pros:* Uniform latency instrumentation, centralized tool discovery (`tools/list`), and clean separation between reasoning (`agents/`) and data access (`mcp_server/`).
  - *Cons:* Single-process in-memory state in this reference build; production deployment requires stateless horizontal scaling backed by external Postgres/Snowflake, Neo4j, and real Dynatrace/Splunk endpoints.

---

## ADR-003: Governed Read-Only SQL Semantic Layer

- **Context:** Text-to-SQL agents pose two primary risks in regulated financial environments: destructive queries (DDL/DML) and inconsistent metric definitions (e.g., different teams computing Net Charge-Off Rate differently).
- **Decision:** Maintain a canonical metric registry (`CANONICAL_METRICS`) and enforce a pre-execution SQL validator (`GovernedSemanticLayer.validate_sql`) that rejects multi-statement queries, non-`SELECT`/`WITH` statements, DDL/DML keywords, and unapproved table names.
- **Limits:** Regex-based SQL validation is sufficient for this SQLite reference layer, but production deployments should parse queries with an AST parser (e.g., `sqlglot`) and enforce database-level read-only roles and row-level security.

---

## ADR-004: Hybrid Lexical/Subword RAG + In-Memory Causal GraphRAG

- **Context:** Pure keyword search misses morphological variants and service naming patterns; pure symptom-based SRE alerting misidentifies upstream callers as root causes.
- **Decision:**
  - Use a zero-dependency hybrid retriever (`0.7 * TF-IDF + 0.3 * char-3gram cosine`) over filings and SRE runbooks, always returning stable `source_id` citations.
  - Model service dependencies as a directed graph (`A -[:DEPENDS_ON]-> B`) and score root-cause candidates by combining multi-hop propagation weights, anomaly overlap, and leaf-node bonuses.
- **Failure Modes & Limits:** The causal scorer assumes a DAG-like dependency topology where deeper anomalous leaf nodes (databases, caches, queues) are more likely root causes than edge callers. Circular dependencies or simultaneous dual-root-cause outages require time-series change-point correlation in addition to static topology.

---

## ADR-005: Deterministic Local Reasoning Engine + CI Merge-Gate Eval Harness

- **Context:** Relying on external LLM APIs during CI introduces non-determinism, flakiness, and API key management overhead.
- **Decision:** Define an abstract `LLMProvider` interface (`agents/llm_provider.py`) with a `DeterministicLocalReasoningEngine` default, and run an A/B parity harness (`eval_harness/`) comparing `v1` vs `v2` specs on every PR.
- **Merge-Gate Rules:** `v2` must pass absolute thresholds (`sql_accuracy >= 0.90`, `rca_accuracy >= 1.00`, `groundedness >= 0.95`, `faithfulness >= 0.95`, `avg_latency_ms <= 250.0`) and show non-regression against `v1`.
