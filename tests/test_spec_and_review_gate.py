"""Tests for pre-code specification ambiguity gate & 8-category LegoReview diff scorer."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tracegit import (
    LEGOREVIEW_CATEGORIES,
    ReviewDiffHunk,
    evaluate_spec_ambiguity_gate,
    score_legoreview_diff_hunks,
)
from tracegit.api.app import create_app


def test_spec_ambiguity_gate_detects_contradictions_and_missing_contracts() -> None:
    ambig = evaluate_spec_ambiguity_gate(
        "Build a stateless read-only payment endpoint that is fast, stores in database, "
        "and can update ledger rows.",
        target_files=["src/payment/api.py"],
    )
    assert ambig.action == "HALT_AND_CLARIFY"
    assert ambig.ambiguity_score == pytest.approx(1.0)
    assert len(ambig.detected_hazards) == 4
    assert len(ambig.clarifying_questions) == 4

    clear = evaluate_spec_ambiguity_gate(
        "Expose idempotent POST /v1/reconcile with 500 ms timeout, max 2 retries, "
        "and HTTP 422 schema validation.",
        target_files=["src/ledger/api.py"],
    )
    assert clear.action == "PROCEED_TO_CODE"
    assert clear.ambiguity_score == 0.0
    assert clear.detected_hazards == []

    with pytest.raises(ValueError):
        evaluate_spec_ambiguity_gate("   ")


def test_legoreview_8_category_diff_hunk_scorer() -> None:
    assert len(LEGOREVIEW_CATEGORIES) == 8
    bad_hunk = ReviewDiffHunk(
        hunk_id="h1",
        file_path="src/service/handler.py",
        added_lines=[
            'api_key = "sk-1234567890abcdef123456"',
            "def run(items=[]):",
            "    if items:",
            '        cursor.execute(f"SELECT * FROM users WHERE id = {items[0]}")',
            '        httpx.post("https://example.com/hook")',
            "        eval(items[0])",
            "        breakpoint()",
            "    try: x = 1",
            "    except Exception: pass",
        ],
        has_test_evidence=False,
    )
    rep = score_legoreview_diff_hunks([bad_hunk])
    assert rep.verdict == "REQUEST_CHANGES"
    assert rep.total_findings == 8
    assert all(rep.category_counts[c] == 1 for c in LEGOREVIEW_CATEGORIES)
    assert rep.resolution_ready_score == 0.0

    clean_hunk = ReviewDiffHunk(
        hunk_id="h2",
        file_path="src/service/math_utils.py",
        added_lines=[
            "def clamp_bps(val: float) -> float:",
            "    if val < 0.0:",
            "        return 0.0",
            "    return min(val, 10000.0)",
        ],
        has_test_evidence=True,
    )
    clean_rep = score_legoreview_diff_hunks([clean_hunk])
    assert clean_rep.verdict == "APPROVE"
    assert clean_rep.total_findings == 0
    assert clean_rep.resolution_ready_score == 1.0

    with pytest.raises(ValueError):
        score_legoreview_diff_hunks([])


def test_review_pr_fastapi_endpoint() -> None:
    client = TestClient(create_app())
    ok = client.post(
        "/api/v1/review-pr",
        json={
            "spec_text": "Implement idempotent endpoint with 250 ms timeout and HTTP 422 errors.",
            "target_files": ["src/api/routes.py"],
            "hunks": [
                {
                    "hunk_id": "h-clean",
                    "file_path": "src/api/routes.py",
                    "added_lines": ["return {'ok': True}"],
                    "has_test_evidence": True,
                }
            ],
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["spec_gate"]["action"] == "PROCEED_TO_CODE"
    assert body["diff_review"]["verdict"] == "APPROVE"

    bad = client.post(
        "/api/v1/review-pr",
        json={"spec_text": "   ", "hunks": []},
    )
    assert bad.status_code == 422
