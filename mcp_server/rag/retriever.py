"""Hybrid TF-IDF + character n-gram vector retriever for financial filings & SRE runbooks."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class DocumentChunk:
    doc_id: str
    title: str
    domain: str  # "financial" or "sre_runbook"
    content: str
    metadata: Dict[str, str]


DEFAULT_CORPUS: List[DocumentChunk] = [
    DocumentChunk(
        doc_id="filing:jpmc_2025q4_10k_ccb",
        title="JPMC 2025 Q4 10-K — Consumer & Community Banking (Card Services)",
        domain="financial",
        content=(
            "Chase Card Services net charge-off rate rose modestly in 2025Q4 to 3.68% on Freedom Unlimited "
            "and 1.91% on Sapphire Reserve driven by seasonal holiday balances and vintage maturation. "
            "Total card spend volume reached $155.5B in 2025Q4 before normalizing in 2026Q1."
        ),
        metadata={"quarter": "2025Q4", "lob": "CCB", "source": "SEC 10-K"},
    ),
    DocumentChunk(
        doc_id="filing:jpmc_2026q1_earnings_awm",
        title="JPMC 2026 Q1 Earnings Release — Asset & Wealth Management",
        domain="financial",
        content=(
            "Asset & Wealth Management (AWM) delivered record ROE of 37.0% in 2026Q1 with AUM reaching "
            "$4.3 trillion, supported by strong net inflows into active fixed income and alternatives "
            "and disciplined operating leverage."
        ),
        metadata={"quarter": "2026Q1", "lob": "AWM", "source": "Earnings Release"},
    ),
    DocumentChunk(
        doc_id="filing:jpmc_2026q1_risk_credit",
        title="JPMC 2026 Q1 Credit Risk & Delinquency Commentary",
        domain="financial",
        content=(
            "30+ day card delinquency rates stabilized in 2026Q1 across all segments: Affluent Sapphire "
            "Reserve at 1.19%, Small Business Ink at 1.52%, and Core Freedom Unlimited at 2.44%. "
            "Allowance for credit losses remains conservatively reserved."
        ),
        metadata={"quarter": "2026Q1", "lob": "CCB", "source": "Risk Supplement"},
    ),
    DocumentChunk(
        doc_id="runbook:sre_token_vault_pool",
        title="SRE Runbook RB-402 — Token Vault DB Connection Pool Exhaustion",
        domain="sre_runbook",
        content=(
            "Symptom: payments-auth-svc p99 latency spikes above 1500ms and HTTP 503 errors surge. "
            "Root cause: token-vault-db connection pool exhaustion triggered by unindexed query regression "
            "or stale idle connections after failover. Mitigation: recycle PgBouncer pool, rollback "
            "offending release, and scale read replicas."
        ),
        metadata={"service": "token-vault-db", "severity": "SEV1"},
    ),
    DocumentChunk(
        doc_id="runbook:sre_redis_eviction",
        title="SRE Runbook RB-318 — Redis Session Cluster Eviction & Cache Stampede",
        domain="sre_runbook",
        content=(
            "Symptom: api-gateway and fraud-scoring-svc latency increases with cache hit ratio dropping "
            "below 70%. Root cause: redis-session-cluster memory pressure causing volatile-lru evictions. "
            "Mitigation: increase maxmemory, enable request coalescing, and verify TTL policies."
        ),
        metadata={"service": "redis-session-cluster", "severity": "SEV2"},
    ),
    DocumentChunk(
        doc_id="runbook:sre_kafka_lag",
        title="SRE Runbook RB-510 — Kafka Settlement Bus Consumer Lag",
        domain="sre_runbook",
        content=(
            "Symptom: card-ledger-svc settlement posting delays exceed 5 minutes. Root cause: "
            "kafka-settlement-bus consumer group rebalance storm or downstream core-banking-mainframe "
            "throttling. Mitigation: pause non-critical batch consumers and increase partition concurrency."
        ),
        metadata={"service": "kafka-settlement-bus", "severity": "SEV2"},
    ),
]


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def _char_ngrams(text: str, n: int = 3) -> List[str]:
    cleaned = re.sub(r"\s+", " ", text.lower()).strip()
    if len(cleaned) < n:
        return [cleaned] if cleaned else []
    return [cleaned[i : i + n] for i in range(len(cleaned) - n + 1)]


def _cosine(vec_a: Dict[str, float], vec_b: Dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a) & set(vec_b)
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class HybridRAGRetriever:
    """Hybrid lexical (TF-IDF) + subword (char 3-gram) retriever with citation IDs."""

    def __init__(self, corpus: List[DocumentChunk] | None = None) -> None:
        self._corpus = corpus or list(DEFAULT_CORPUS)
        self._idf = self._compute_idf()

    def _compute_idf(self) -> Dict[str, float]:
        n_docs = len(self._corpus)
        df: Counter[str] = Counter()
        for doc in self._corpus:
            tokens = set(_tokenize(doc.title + " " + doc.content))
            for tok in tokens:
                df[tok] += 1
        return {tok: math.log((n_docs + 1) / (count + 1)) + 1.0 for tok, count in df.items()}

    def _tfidf_vec(self, text: str) -> Dict[str, float]:
        counts = Counter(_tokenize(text))
        total = sum(counts.values()) or 1
        return {tok: (cnt / total) * self._idf.get(tok, 1.0) for tok, cnt in counts.items()}

    def _ngram_vec(self, text: str) -> Dict[str, float]:
        counts = Counter(_char_ngrams(text, 3))
        total = sum(counts.values()) or 1
        return {ng: cnt / total for ng, cnt in counts.items()}

    def search(
        self, query: str, domain: str | None = None, top_k: int = 3
    ) -> List[Dict[str, Any]]:
        q_tfidf = self._tfidf_vec(query)
        q_ngram = self._ngram_vec(query)
        scored = []
        for doc in self._corpus:
            if domain and doc.domain != domain:
                continue
            full_text = f"{doc.title} {doc.content}"
            tfidf_score = _cosine(q_tfidf, self._tfidf_vec(full_text))
            ngram_score = _cosine(q_ngram, self._ngram_vec(full_text))
            hybrid_score = round(0.7 * tfidf_score + 0.3 * ngram_score, 4)
            scored.append(
                {
                    "source_id": doc.doc_id,
                    "title": doc.title,
                    "domain": doc.domain,
                    "score": hybrid_score,
                    "snippet": doc.content,
                    "metadata": doc.metadata,
                }
            )
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]
