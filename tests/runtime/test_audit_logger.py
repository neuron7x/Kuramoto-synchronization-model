# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Verify that audit events respect the selected destination."""

import json
from pathlib import Path

import pytest

from runtime import audit_logger


def test_audit_uses_default_path_only_without_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit destination and the default receive only their own event."""
    default_path = tmp_path / "default.jsonl"
    custom_path = tmp_path / "nested" / "custom.jsonl"
    monkeypatch.setattr(audit_logger, "DEFAULT_AUDIT_PATH", default_path)

    for path, description in ((None, "default"), (custom_path, "custom")):
        audit_logger.log_action(
            "test",
            "control",
            description,
            F_now=1.0,
            F_next=0.75,
            decision="approved",
            reason="test evidence",
            system_state="stable",
            dual_approved=True,
            audit_path=path,
        )

    assert json.loads(default_path.read_text(encoding="utf-8"))["description"] == "default"
    assert json.loads(custom_path.read_text(encoding="utf-8"))["description"] == "custom"
