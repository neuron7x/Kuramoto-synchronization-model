#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Teeth for Delta-4: the freeze block is verifiable by someone who distrusts us.

The decisive test is not that our own function agrees with itself — that would
be the same category error as v1's self-hash. It is that ``sed`` and
``sha256sum``, two programs this repository did not write, reproduce the
declared digest from the published bytes.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.evidence_protocol.freeze import (
    FREEZE_MARKER,
    FreezeError,
    canonicalize,
    declared_payload_sha256,
    payload_digest,
    render_report,
    split_report,
    verify_report,
)

GENERATED_AT = "2026-07-29T09:00:00+00:00"
DEADLINE = "2026-07-29T23:00:00+03:00"


def build(payload: str = "# EVIDENCE REPORT\n\nbody with 257 and 99\n") -> str:
    return render_report(payload, generated_at=GENERATED_AT, deadline=DEADLINE, budget_status="met")


def test_external_tools_reproduce_the_declared_digest(tmp_path: Path) -> None:
    """BLOCKER-1 is dead only if a third party can recompute the value."""
    # A skip here would delete the only test that proves a THIRD PARTY can
    # recompute the digest — the claim would silently become unverified while
    # the suite stayed green. Missing tools are a broken environment, not a
    # reason to stop checking (cf. project_geosync_unrunnable_tests).
    assert shutil.which("sed") and shutil.which("sha256sum"), (
        "sed and sha256sum are required: this test exists to prove the frozen "
        "digest is reproducible with tools this repository did not write"
    )
    report = tmp_path / "evidence-report.md"
    report.write_text(build(), encoding="utf-8")

    completed = subprocess.run(
        f"sed '/^## FREEZE$/,$d' {report} | sha256sum",
        shell=True,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    external = completed.stdout.split()[0]
    declared = declared_payload_sha256(report.read_bytes())
    assert external == declared, (
        "BLOCKER-1 REGRESSION: the published digest is not reproducible from the "
        f"published bytes (sed+sha256sum={external}, declared={declared})"
    )


def test_declared_digest_survives_appending_the_block() -> None:
    """The prefix hash must not change when the block that quotes it is added."""
    payload = "# EVIDENCE REPORT\n\nbody\n"
    before = payload_digest(payload)
    ok, computed, declared = verify_report(build(payload).encode("utf-8"))
    assert ok
    assert computed == declared == before


def test_tampering_with_the_payload_is_detected() -> None:
    report = build().replace("257", "258")
    ok, computed, declared = verify_report(report.encode("utf-8"))
    assert not ok
    assert computed != declared


def test_tampering_with_the_declared_value_is_detected() -> None:
    report = build()
    digest = declared_payload_sha256(report.encode("utf-8"))
    forged = report.replace(digest, "0" * 64)
    ok, _, declared = verify_report(forged.encode("utf-8"))
    assert not ok
    assert declared == "0" * 64


def test_a_freeze_marker_inside_the_payload_is_refused() -> None:
    """Otherwise sed cuts early and the published digest is unreproducible."""
    with pytest.raises(FreezeError, match="FREEZE_MARKER_IN_PAYLOAD"):
        render_report(
            f"# report\n\n{FREEZE_MARKER}\npayload_sha256: deadbeef\n",
            generated_at=GENERATED_AT,
            deadline=DEADLINE,
            budget_status="met",
        )


def test_missing_freeze_block_is_an_error_not_a_zero() -> None:
    with pytest.raises(FreezeError, match="FREEZE_BLOCK_MISSING"):
        verify_report(b"# report\n\nno block here\n")


def test_block_without_payload_sha_is_an_error() -> None:
    data = "# report\n\n## FREEZE\ngenerated_at: x\n".encode()
    with pytest.raises(FreezeError, match="PAYLOAD_SHA_MISSING"):
        declared_payload_sha256(data)


def test_split_matches_sed_semantics_exactly() -> None:
    data = b"a\nb\n## FREEZE\npayload_sha256: x\n"
    payload, block = split_report(data)
    assert payload == b"a\nb\n"
    assert block.startswith(b"## FREEZE\n")


def test_canonicalization_is_declared_and_applied() -> None:
    """CRLF input must hash as LF, because the block says LF."""
    crlf = "# report\r\n\r\nbody\r\n"
    assert canonicalize(crlf) == "# report\n\nbody\n"
    report = render_report(crlf, generated_at=GENERATED_AT, deadline=DEADLINE, budget_status="met")
    assert b"\r\n" not in report.encode("utf-8")
    ok, _, _ = verify_report(report.encode("utf-8"))
    assert ok


def test_canonicalize_appends_the_missing_final_newline() -> None:
    assert canonicalize("abc") == "abc\n"
    assert canonicalize("abc\n") == "abc\n"


def test_report_that_begins_with_the_marker_still_splits_correctly() -> None:
    """index == 0 is a legal split point, not a missing block."""
    payload, block = split_report(b"\n## FREEZE\npayload_sha256: x\n")
    assert payload == b"\n"
    assert block.startswith(b"## FREEZE\n")


def test_freeze_block_is_immutable() -> None:
    """A later stage must not be able to edit the digest it was handed."""
    from dataclasses import FrozenInstanceError

    from tools.evidence_protocol.freeze import FreezeBlock

    block = FreezeBlock(
        payload_sha256="0" * 64,
        generated_at=GENERATED_AT,
        deadline=DEADLINE,
        budget_timebox_status="met",
    )
    with pytest.raises(FrozenInstanceError):
        block.payload_sha256 = "1" * 64  # type: ignore[misc]


def test_digest_is_over_bytes_not_over_a_python_object() -> None:
    payload = "# report\n\nbody\n"
    assert payload_digest(payload) == hashlib.sha256(payload.encode("utf-8")).hexdigest()


def test_report_is_deterministic_for_identical_inputs() -> None:
    assert build() == build()
