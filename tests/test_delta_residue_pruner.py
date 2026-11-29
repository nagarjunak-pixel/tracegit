"""Tests for Delta Residue Attribution (DRA) hunk dependency pruning and Merkle lineage attestation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tracegit.api.app import create_app
from tracegit.gate.delta_residue_pruner import (
    DiffHunkSpec,
    analyze_delta_residue,
    prune_exploration_steps,
)
from tracegit.types import TraceStep


def test_delta_residue_prunes_reverted_superseded_and_dead_exploration_hunks() -> None:
    steps = [
        TraceStep(step_index=0, tool_name="read_file", args_summary="auth.py", status="ok"),
        TraceStep(step_index=1, tool_name="read_file", args_summary="auth.py", status="ok"),
        TraceStep(step_index=2, tool_name="run_pytest", args_summary="tests/", status="error"),
        TraceStep(step_index=3, tool_name="edit_file", args_summary="auth.py", status="ok"),
        TraceStep(step_index=4, tool_name="read_file", args_summary="auth.py", status="ok"),
        TraceStep(step_index=5, tool_name="run_pytest", args_summary="tests/", status="ok"),
    ]
    pruned = prune_exploration_steps(steps)
    # Duplicate read (#1) and failed test (#2) removed; read after edit (#4) kept
    assert len(pruned) == 4
    assert [s.step_index for s in pruned] == [0, 1, 2, 3]

    hunks = [
        DiffHunkSpec(
            hunk_id="h_draft_v1",
            step_index=1,
            file_path="src/auth.py",
            symbols_defined=["verify_token"],
            lines_changed=12,
        ),
        DiffHunkSpec(
            hunk_id="h_helper",
            step_index=2,
            file_path="src/crypto_util.py",
            symbols_defined=["constant_time_eq"],
            lines_changed=8,
        ),
        DiffHunkSpec(
            hunk_id="h_final_v2",
            step_index=3,
            file_path="src/auth.py",
            symbols_defined=["verify_token"],
            symbols_used=["constant_time_eq"],
            lines_changed=10,
            verified_by_test=True,
        ),
        DiffHunkSpec(
            hunk_id="h_debug_print",
            step_index=3,
            file_path="src/scratch_debug.py",
            symbols_defined=["dump_env"],
            lines_changed=6,
            verified_by_test=False,
        ),
        DiffHunkSpec(
            hunk_id="h_reverted_exp",
            step_index=2,
            file_path="src/legacy.py",
            symbols_defined=["old_hook"],
            lines_changed=15,
            reverted_later=True,
        ),
    ]

    rep = analyze_delta_residue(steps, hunks)
    assert rep.retained_hunk_ids == ["h_helper", "h_final_v2"]
    assert rep.revertible_residue_hunk_ids == ["h_draft_v1", "h_debug_print", "h_reverted_exp"]
    assert rep.residue_lines_pruned == 12 + 6 + 15
    assert rep.original_merkle_root != rep.pruned_merkle_root
    assert len(rep.lineage_attestation_sha256) == 64


def test_delta_residue_empty_and_unverified_fallback_and_api() -> None:
    empty_rep = analyze_delta_residue([], [])
    assert empty_rep.total_hunks == 0
    assert empty_rep.residue_hunk_ratio == 0.0

    # When no hunk carries verified_by_test=True, non-reverted latest hunks stay live
    unverified_hunks = [
        DiffHunkSpec(
            hunk_id="h_only",
            step_index=0,
            file_path="src/a.py",
            symbols_defined=["fn"],
            lines_changed=4,
        )
    ]
    fallback_rep = analyze_delta_residue([], unverified_hunks)
    assert fallback_rep.retained_hunk_ids == ["h_only"]

    client = TestClient(create_app())
    r = client.post(
        "/api/v1/prune-residue",
        json={
            "steps": [
                {"step_index": 0, "tool_name": "read_file", "args_summary": "x.py", "status": "ok"}
            ],
            "hunks": [
                {
                    "hunk_id": "h1",
                    "step_index": 0,
                    "file_path": "x.py",
                    "symbols_defined": ["f"],
                    "lines_changed": 5,
                    "reverted_later": True,
                }
            ],
        },
    )
    assert r.status_code == 200
    assert r.json()["revertible_residue_hunk_ids"] == ["h1"]
