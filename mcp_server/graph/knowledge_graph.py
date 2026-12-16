"""In-memory Cypher-style Knowledge Graph / GraphRAG with multi-hop causal path scoring."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class GraphNode:
    node_id: str
    label: str
    properties: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphEdge:
    source: str
    target: str
    relation: str
    weight: float = 1.0  # Causal propagation weight in [0, 1]


class KnowledgeGraph:
    """Entity & microservice dependency graph supporting multi-hop traversal and causal RCA."""

    def __init__(self) -> None:
        self.nodes: Dict[str, GraphNode] = {}
        self.adjacency: Dict[str, List[GraphEdge]] = {}
        self._seed_graph()

    def add_node(self, node_id: str, label: str, **props: Any) -> None:
        self.nodes[node_id] = GraphNode(node_id=node_id, label=label, properties=props)
        self.adjacency.setdefault(node_id, [])

    def add_edge(self, source: str, target: str, relation: str, weight: float = 0.8) -> None:
        self.adjacency.setdefault(source, []).append(
            GraphEdge(source=source, target=target, relation=relation, weight=weight)
        )

    def _seed_graph(self) -> None:
        # Microservice dependency topology
        services = [
            ("api-gateway", "Service", {"tier": "edge", "owner": "Platform-SRE"}),
            ("payments-auth-svc", "Service", {"tier": "core", "owner": "Payments-SRE"}),
            ("fraud-scoring-svc", "Service", {"tier": "ml", "owner": "Trust-AI"}),
            ("card-ledger-svc", "Service", {"tier": "core", "owner": "Card-Core"}),
            ("token-vault-db", "Database", {"tier": "data", "owner": "DBA-Core"}),
            ("redis-session-cluster", "Cache", {"tier": "data", "owner": "Platform-SRE"}),
            ("kafka-settlement-bus", "Queue", {"tier": "messaging", "owner": "Payments-SRE"}),
            ("core-banking-mainframe", "Mainframe", {"tier": "legacy", "owner": "Core-Banking"}),
        ]
        for nid, label, props in services:
            self.add_node(nid, label, **props)

        # Edges: A -[:DEPENDS_ON]-> B means failure in B propagates to A
        deps = [
            ("api-gateway", "payments-auth-svc", "DEPENDS_ON", 0.92),
            ("api-gateway", "redis-session-cluster", "DEPENDS_ON", 0.78),
            ("payments-auth-svc", "token-vault-db", "DEPENDS_ON", 0.95),
            ("payments-auth-svc", "fraud-scoring-svc", "DEPENDS_ON", 0.85),
            ("payments-auth-svc", "card-ledger-svc", "DEPENDS_ON", 0.80),
            ("fraud-scoring-svc", "redis-session-cluster", "DEPENDS_ON", 0.82),
            ("card-ledger-svc", "kafka-settlement-bus", "DEPENDS_ON", 0.88),
            ("kafka-settlement-bus", "core-banking-mainframe", "DEPENDS_ON", 0.90),
        ]
        for src, dst, rel, w in deps:
            self.add_edge(src, dst, rel, w)

        # Financial entity graph
        fin_nodes = [
            ("JPMC", "Firm", {"ticker": "JPM"}),
            ("CCB", "LOB", {"name": "Consumer & Community Banking"}),
            ("AWM", "LOB", {"name": "Asset & Wealth Management"}),
            ("CIB", "LOB", {"name": "Corporate & Investment Bank"}),
            ("Sapphire Reserve", "CardProduct", {"segment": "Affluent"}),
            ("Freedom Unlimited", "CardProduct", {"segment": "Core"}),
            ("Ink Business", "CardProduct", {"segment": "Small Business"}),
        ]
        for nid, label, props in fin_nodes:
            self.add_node(nid, label, **props)

        fin_edges = [
            ("JPMC", "CCB", "OPERATES", 1.0),
            ("JPMC", "AWM", "OPERATES", 1.0),
            ("JPMC", "CIB", "OPERATES", 1.0),
            ("CCB", "Sapphire Reserve", "OFFERS", 0.9),
            ("CCB", "Freedom Unlimited", "OFFERS", 0.9),
            ("CCB", "Ink Business", "OFFERS", 0.85),
        ]
        for src, dst, rel, w in fin_edges:
            self.add_edge(src, dst, rel, w)

    def multi_hop_neighbors(
        self, start_node: str, max_hops: int = 3, relation: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """BFS multi-hop traversal returning reachable nodes and cumulative path scores."""
        if start_node not in self.nodes:
            return []
        visited = {start_node}
        queue: deque[Tuple[str, int, List[str], float]] = deque([(start_node, 0, [start_node], 1.0)])
        results: List[Dict[str, Any]] = []

        while queue:
            curr, depth, path, score = queue.popleft()
            if depth >= max_hops:
                continue
            for edge in self.adjacency.get(curr, []):
                if relation and edge.relation != relation:
                    continue
                next_score = round(score * edge.weight, 4)
                next_path = path + [edge.target]
                if edge.target not in visited:
                    visited.add(edge.target)
                    node = self.nodes[edge.target]
                    results.append(
                        {
                            "source_id": f"graph:{edge.target}",
                            "node_id": edge.target,
                            "label": node.label,
                            "hops": depth + 1,
                            "path": next_path,
                            "causal_score": next_score,
                            "properties": node.properties,
                        }
                    )
                    queue.append((edge.target, depth + 1, next_path, next_score))
        results.sort(key=lambda x: x["causal_score"], reverse=True)
        return results

    def score_causal_root_causes(
        self, symptom_service: str, anomalous_services: List[str]
    ) -> List[Dict[str, Any]]:
        """Rank candidate root-cause services reachable from symptom_service."""
        neighbors = self.multi_hop_neighbors(symptom_service, max_hops=4, relation="DEPENDS_ON")
        anomalous_set = set(anomalous_services)
        candidates: List[Dict[str, Any]] = []

        for item in neighbors:
            nid = item["node_id"]
            is_anomalous = nid in anomalous_set
            # Leaf/deeper anomalous dependencies get boosted as root-cause candidates
            out_degree = len(self.adjacency.get(nid, []))
            leaf_bonus = 0.12 if out_degree == 0 else 0.0
            anomaly_bonus = 0.25 if is_anomalous else -0.35
            final_score = max(0.0, min(1.0, round(item["causal_score"] * 0.7 + leaf_bonus + anomaly_bonus, 4)))
            candidates.append(
                {
                    "source_id": f"graph:causal:{nid}",
                    "service": nid,
                    "label": item["label"],
                    "hops_from_symptom": item["hops"],
                    "dependency_path": item["path"],
                    "anomalous": is_anomalous,
                    "causal_confidence": final_score,
                }
            )
        candidates.sort(key=lambda x: x["causal_confidence"], reverse=True)
        return candidates
