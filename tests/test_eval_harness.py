"""Tests for the A/B parity evaluation harness and CI merge gate."""

from eval_harness.runner import render_markdown_scoreboard, run_ab_parity_evaluation


def test_ab_parity_eval_harness_passes_merge_gate(tmp_path):
    report = run_ab_parity_evaluation(output_dir=tmp_path)
    assert report["merge_gate"]["passed"] is True
    assert report["summary"]["v2"]["rca_accuracy"] == 1.0
    assert report["summary"]["v2"]["rca_accuracy"] > report["summary"]["v1"]["rca_accuracy"]
    assert report["summary"]["v2"]["sql_accuracy"] >= 0.95
    assert (tmp_path / "scoreboard.json").exists()
    assert (tmp_path / "scoreboard.md").exists()

    md = render_markdown_scoreboard(report)
    assert "PASS" in md
    assert "RCA Root-Cause Accuracy" in md
