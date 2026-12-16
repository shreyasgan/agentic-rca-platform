"""Simulated Observability tools: Dynatrace golden signals, Splunk SPL parser, JIRA drafter."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from typing import Any, Dict, List


DYNATRACE_PROBLEMS: Dict[str, Dict[str, Any]] = {
    "INC-2026-0891": {
        "problem_id": "INC-2026-0891",
        "title": "Elevated p99 latency & 503 errors on payments-auth-svc",
        "severity": "SEV1",
        "impacted_service": "payments-auth-svc",
        "anomalous_services": ["api-gateway", "payments-auth-svc", "token-vault-db"],
        "golden_signals": {
            "payments-auth-svc": {"p99_latency_ms": 2140, "error_rate_pct": 8.4, "rps": 4200, "saturation_pct": 64},
            "token-vault-db": {"p99_latency_ms": 1890, "error_rate_pct": 12.1, "rps": 3950, "saturation_pct": 98},
            "api-gateway": {"p99_latency_ms": 2210, "error_rate_pct": 6.2, "rps": 8100, "saturation_pct": 52},
            "fraud-scoring-svc": {"p99_latency_ms": 48, "error_rate_pct": 0.1, "rps": 4100, "saturation_pct": 31},
        },
    },
    "INC-2026-0904": {
        "problem_id": "INC-2026-0904",
        "title": "Cache hit ratio drop & latency spike on fraud-scoring-svc",
        "severity": "SEV2",
        "impacted_service": "fraud-scoring-svc",
        "anomalous_services": ["api-gateway", "fraud-scoring-svc", "redis-session-cluster"],
        "golden_signals": {
            "fraud-scoring-svc": {"p99_latency_ms": 620, "error_rate_pct": 1.8, "rps": 3800, "saturation_pct": 55},
            "redis-session-cluster": {"p99_latency_ms": 410, "error_rate_pct": 4.5, "rps": 14200, "saturation_pct": 96},
            "api-gateway": {"p99_latency_ms": 680, "error_rate_pct": 1.2, "rps": 7900, "saturation_pct": 48},
        },
    },
}

SIMULATED_LOGS: List[Dict[str, str]] = [
    {"ts": "2026-12-16T01:58:01Z", "service": "token-vault-db", "level": "ERROR", "code": "POOL_EXHAUSTED", "msg": "PgBouncer max_client_conn reached (1000/1000)"},
    {"ts": "2026-12-16T01:58:04Z", "service": "token-vault-db", "level": "ERROR", "code": "POOL_EXHAUSTED", "msg": "Connection acquisition timeout after 1500ms"},
    {"ts": "2026-12-16T01:58:05Z", "service": "payments-auth-svc", "level": "ERROR", "code": "HTTP_503", "msg": "Upstream token-vault-db timeout"},
    {"ts": "2026-12-16T01:58:06Z", "service": "payments-auth-svc", "level": "WARN", "code": "RETRY_STORM", "msg": "Circuit breaker half-open for token-vault-db"},
    {"ts": "2026-12-16T01:58:08Z", "service": "api-gateway", "level": "ERROR", "code": "HTTP_503", "msg": "Downstream payments-auth-svc returned 503"},
    {"ts": "2026-12-16T02:05:10Z", "service": "redis-session-cluster", "level": "ERROR", "code": "OOM_EVICTION", "msg": "volatile-lru evicted 48200 keys in 10s"},
    {"ts": "2026-12-16T02:05:12Z", "service": "fraud-scoring-svc", "level": "WARN", "code": "CACHE_MISS", "msg": "Session cache hit ratio dropped to 58%"},
]


class ObservabilityToolbox:
    """Provides Dynatrace problem API, Splunk-style SPL query execution, and JIRA drafting."""

    def get_dynatrace_problem(self, problem_id: str) -> Dict[str, Any]:
        if problem_id not in DYNATRACE_PROBLEMS:
            return {
                "source_id": f"dynatrace:{problem_id}",
                "found": False,
                "error": f"Problem {problem_id} not found.",
            }
        data = dict(DYNATRACE_PROBLEMS[problem_id])
        data["source_id"] = f"dynatrace:{problem_id}"
        data["found"] = True
        return data

    def query_splunk_spl(self, spl: str) -> Dict[str, Any]:
        """Minimal Splunk SPL parser supporting `key=value` filters and `| stats count by <field>`."""
        parts = [p.strip() for p in spl.split("|")]
        filter_expr = parts[0]
        filters = dict(re.findall(r"([a-zA-Z_]+)=([a-zA-Z0-9_\-]+)", filter_expr))

        matched = []
        for entry in SIMULATED_LOGS:
            if all(entry.get(k, "").lower() == v.lower() for k, v in filters.items()):
                matched.append(entry)

        result: Dict[str, Any] = {
            "source_id": "splunk:spl_query",
            "spl": spl,
            "match_count": len(matched),
            "events": matched,
        }

        if len(parts) > 1:
            stats_match = re.match(r"stats\s+count\s+by\s+([a-zA-Z_]+)", parts[1], re.IGNORECASE)
            if stats_match:
                group_field = stats_match.group(1)
                counts = Counter(e.get(group_field, "unknown") for e in matched)
                result["stats"] = dict(counts)
        return result

    def draft_jira_ticket(
        self,
        summary: str,
        severity: str,
        root_cause_service: str,
        evidence_citations: List[str],
        recommended_actions: List[str],
    ) -> Dict[str, Any]:
        ticket_id = f"SRE-{uuid.uuid4().hex[:6].upper()}"
        return {
            "source_id": f"jira:{ticket_id}",
            "ticket_id": ticket_id,
            "project": "SRE-INCIDENTS",
            "severity": severity,
            "summary": summary,
            "root_cause_service": root_cause_service,
            "evidence_citations": evidence_citations,
            "recommended_actions": recommended_actions,
            "status": "DRAFTED",
        }
