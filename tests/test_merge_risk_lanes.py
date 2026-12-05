"""Tests for 3-Lane OrthogonalMergeRiskScorer (v1.3.0)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tracegit import OrthogonalMergeRiskScorer, PullRequestSlice
from tracegit.api.app import create_app


def test_green_yellow_and_red_merge_risk_lanes() -> None:
    scorer = OrthogonalMergeRiskScorer()

    green = scorer.score_work_package(
        "wp-green",
        [
            PullRequestSlice(
                pr_id="pr-1",
                repo_name="ui-docs",
                touched_files=["docs/guide.md"],
                downstream_dependents=0,
                diff_excerpt="+ Updated typo in quickstart",
                deterministic_tests_passed=True,
            )
        ],
    )
    assert green.lane == "GREEN_AUTO_MERGE"
    assert green.is_one_way_door is False

    yellow = scorer.score_work_package(
        "wp-yellow",
        [
            PullRequestSlice(
                pr_id="pr-2",
                repo_name="worker-pool",
                touched_files=["src/worker/pool.py"],
                downstream_dependents=2,
                diff_excerpt="+ lock = asyncio.Lock()",
                deterministic_tests_passed=True,
            ),
            PullRequestSlice(
                pr_id="pr-3",
                repo_name="api-gateway",
                touched_files=["src/gateway/routes.py"],
                downstream_dependents=1,
                diff_excerpt="+ call worker",
                deterministic_tests_passed=False,
            ),
        ],
    )
    assert yellow.lane == "YELLOW_PR_REVIEW"
    assert "concurrency_or_state_shift" in yellow.triggered_factors

    red = scorer.score_work_package(
        "wp-red",
        [
            PullRequestSlice(
                pr_id="pr-4",
                repo_name="core-ledger",
                touched_files=["migrations/0042_drop_legacy.sql"],
                downstream_dependents=6,
                diff_excerpt="ALTER TABLE settlements DROP COLUMN legacy_ref;",
                deterministic_tests_passed=True,
            )
        ],
    )
    assert red.lane == "RED_SPEC_SIGN_OFF"
    assert red.is_one_way_door is True


def test_merge_risk_validation_and_fastapi() -> None:
    scorer = OrthogonalMergeRiskScorer()
    with pytest.raises(ValueError):
        scorer.score_work_package("   ", [])
    with pytest.raises(ValueError):
        scorer.score_work_package("wp-empty", [])

    client = TestClient(create_app())
    ok = client.post(
        "/api/v1/merge-risk",
        json={
            "package_id": "wp-api",
            "prs": [
                {
                    "pr_id": "10",
                    "repo_name": "app",
                    "touched_files": ["src/ui/badge.tsx"],
                    "downstream_dependents": 0,
                }
            ],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["lane"] == "GREEN_AUTO_MERGE"

    bad = client.post("/api/v1/merge-risk", json={"package_id": " ", "prs": []})
    assert bad.status_code == 422
