"""Automated CI/CD evaluation & A/B parity regression harness."""

from eval_harness.dataset import GOLDEN_BENCHMARK, EvalCase
from eval_harness.runner import run_ab_parity_evaluation
from eval_harness.scorer import CaseScore, score_case

__all__ = ["GOLDEN_BENCHMARK", "EvalCase", "CaseScore", "score_case", "run_ab_parity_evaluation"]
