"""A/B parity runner comparing v1 vs v2 agent specs with automated merge-gate checks."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List

from agents.orchestrator import SpecDrivenOrchestrator
from eval_harness.dataset import GOLDEN_BENCHMARK, EvalCase
from eval_harness.scorer import CaseScore, score_case


MERGE_GATE_THRESHOLDS = {
    "sql_accuracy": 0.90,
    "rca_accuracy": 1.00,
    "groundedness": 0.95,
    "faithfulness": 0.95,
    "avg_latency_ms": 250.0,
}


def _avg(values: List[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def _aggregate(scores: List[CaseScore]) -> Dict[str, float]:
    sql_vals = [s.sql_accuracy for s in scores if s.sql_accuracy is not None]
    rca_vals = [s.rca_accuracy for s in scores if s.rca_accuracy is not None]
    return {
        "sql_accuracy": _avg(sql_vals),
        "rca_accuracy": _avg(rca_vals),
        "groundedness": _avg([s.groundedness for s in scores]),
        "faithfulness": _avg([s.faithfulness for s in scores]),
        "avg_latency_ms": _avg([s.latency_ms for s in scores]),
        "total_cost_usd": round(sum(s.estimated_cost_usd for s in scores), 6),
    }


def _run_suite(spec_version: str, cases: List[EvalCase]) -> List[CaseScore]:
    orch = SpecDrivenOrchestrator()
    scores: List[CaseScore] = []
    for case in cases:
        if case.workflow == "financial_research":
            res = orch.run_financial_research(case.input_prompt, spec_version=spec_version)
        else:
            res = orch.run_sre_incident_rca(case.input_prompt, spec_version=spec_version)
        scores.append(score_case(case, res))
    return scores


def render_markdown_scoreboard(report: Dict[str, Any]) -> str:
    v1 = report["summary"]["v1"]
    v2 = report["summary"]["v2"]
    gate = report["merge_gate"]
    lines = [
        "# Eval Harness A/B Parity Scoreboard (v1 vs v2)",
        "",
        f"**Merge Gate Status:** `{'PASS' if gate['passed'] else 'FAIL'}`",
        "",
        "| Metric | Spec v1 (Baseline) | Spec v2 (Candidate) | Delta (v2 - v1) | Gate Threshold | Status |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    rows = [
        ("SQL Accuracy", "sql_accuracy", ">="),
        ("RCA Root-Cause Accuracy", "rca_accuracy", ">="),
        ("Groundedness", "groundedness", ">="),
        ("Faithfulness", "faithfulness", ">="),
        ("Avg Latency (ms)", "avg_latency_ms", "<="),
    ]
    for label, key, op in rows:
        delta = round(v2[key] - v1[key], 4)
        sign = "+" if delta > 0 else ""
        thresh = MERGE_GATE_THRESHOLDS[key]
        ok = (v2[key] >= thresh) if op == ">=" else (v2[key] <= thresh)
        lines.append(
            f"| {label} | {v1[key]} | {v2[key]} | {sign}{delta} | {op} {thresh} | {'PASS' if ok else 'FAIL'} |"
        )
    lines.append("")
    lines.append(f"- **Estimated Cost (v1):** `${v1['total_cost_usd']:.6f}` | **(v2):** `${v2['total_cost_usd']:.6f}`")
    lines.append(f"- **Total Benchmark Cases:** `{len(report['cases']['v2'])}`")
    return "\n".join(lines) + "\n"


def run_ab_parity_evaluation(
    cases: List[EvalCase] | None = None,
    output_dir: Path | None = None,
) -> Dict[str, Any]:
    suite = cases or GOLDEN_BENCHMARK
    v1_scores = _run_suite("v1", suite)
    v2_scores = _run_suite("v2", suite)
    v1_agg = _aggregate(v1_scores)
    v2_agg = _aggregate(v2_scores)

    checks = {
        "sql_accuracy": v2_agg["sql_accuracy"] >= MERGE_GATE_THRESHOLDS["sql_accuracy"],
        "rca_accuracy": v2_agg["rca_accuracy"] >= MERGE_GATE_THRESHOLDS["rca_accuracy"],
        "groundedness": v2_agg["groundedness"] >= MERGE_GATE_THRESHOLDS["groundedness"],
        "faithfulness": v2_agg["faithfulness"] >= MERGE_GATE_THRESHOLDS["faithfulness"],
        "avg_latency_ms": v2_agg["avg_latency_ms"] <= MERGE_GATE_THRESHOLDS["avg_latency_ms"],
        "non_regression_rca": v2_agg["rca_accuracy"] >= v1_agg["rca_accuracy"],
        "non_regression_groundedness": v2_agg["groundedness"] >= v1_agg["groundedness"],
    }
    report: Dict[str, Any] = {
        "summary": {"v1": v1_agg, "v2": v2_agg},
        "merge_gate": {
            "passed": all(checks.values()),
            "thresholds": MERGE_GATE_THRESHOLDS,
            "checks": checks,
        },
        "cases": {
            "v1": [asdict(s) for s in v1_scores],
            "v2": [asdict(s) for s in v2_scores],
        },
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "scoreboard.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        (output_dir / "scoreboard.md").write_text(render_markdown_scoreboard(report), encoding="utf-8")

    return report
