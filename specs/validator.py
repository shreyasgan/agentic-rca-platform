"""JSON Schema checkpoint validator for enforcing spec-driven phase contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from jsonschema import Draft202012Validator

from specs.protocol import Phase

SCHEMA_DIR = Path(__file__).parent / "schemas"

PHASE_SCHEMA_FILES: Dict[Phase, str] = {
    Phase.PLAN: "plan_checkpoint.json",
    Phase.GATHER: "gather_checkpoint.json",
    Phase.VERIFY: "verify_checkpoint.json",
    Phase.SYNTHESIZE: "synthesize_checkpoint.json",
    Phase.ESCALATE: "escalate_checkpoint.json",
}


class CheckpointValidationError(ValueError):
    """Raised when a phase payload violates its JSON Schema contract."""


class CheckpointValidator:
    """Loads and caches JSON Schemas for each phase and validates checkpoints."""

    def __init__(self, schema_dir: Path | None = None) -> None:
        self._schema_dir = schema_dir or SCHEMA_DIR
        self._validators: Dict[Phase, Draft202012Validator] = {}
        for phase, filename in PHASE_SCHEMA_FILES.items():
            path = self._schema_dir / filename
            schema = json.loads(path.read_text(encoding="utf-8"))
            self._validators[phase] = Draft202012Validator(schema)

    def validate(self, phase: Phase, payload: Dict[str, Any]) -> None:
        validator = self._validators[phase]
        errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
        if errors:
            details = "; ".join(
                f"{'.'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
                for err in errors
            )
            raise CheckpointValidationError(
                f"Checkpoint validation failed for phase {phase.value}: {details}"
            )
