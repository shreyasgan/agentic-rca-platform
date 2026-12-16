"""Unit tests for spec-driven protocol, JSON Schema checkpoint validation, and memory store."""

import pytest

from specs.memory.store import CrossPhaseMemoryStore
from specs.protocol import Phase, get_agent_spec
from specs.validator import CheckpointValidationError, CheckpointValidator


def test_agent_specs_and_transitions():
    v1 = get_agent_spec("v1")
    v2 = get_agent_spec("v2")
    assert v2.min_confidence_for_synthesis > v1.min_confidence_for_synthesis
    assert v2.can_transition(Phase.PLAN, Phase.GATHER)
    assert v2.can_transition(Phase.VERIFY, Phase.GATHER)  # backflow
    assert not v2.can_transition(Phase.ESCALATE, Phase.PLAN)


def test_checkpoint_validator_accepts_valid_and_rejects_invalid():
    validator = CheckpointValidator()
    valid_plan = {
        "run_id": "run-123",
        "workflow": "financial_research",
        "spec_version": "v2",
        "goal": "Analyze Chase Card net charge-off rate",
        "subtasks": ["Run SQL", "Search filings"],
        "tools_planned": ["sql.query", "rag.search"],
        "constraints": ["Read-only SQL"],
    }
    validator.validate(Phase.PLAN, valid_plan)

    invalid_plan = dict(valid_plan)
    invalid_plan["workflow"] = "unknown_workflow"
    with pytest.raises(CheckpointValidationError):
        validator.validate(Phase.PLAN, invalid_plan)


def test_cross_phase_memory_store_persistence_and_audit():
    store = CrossPhaseMemoryStore(":memory:")
    store.save_checkpoint("run-1", "PLAN", {"goal": "test"}, attempt=1)
    store.log_audit("run-1", "PHASE_PLAN_COMMITTED", {"attempt": 1})

    cp = store.get_checkpoint("run-1", "PLAN")
    assert cp == {"goal": "test"}
    assert len(store.get_run_history("run-1")) == 1
    assert store.get_audit_trail("run-1")[0]["event_type"] == "PHASE_PLAN_COMMITTED"
    store.close()
