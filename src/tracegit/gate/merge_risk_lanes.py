"""3-Orthogonal Merge-Risk Architecture Scorer & Lane Router (v1.3.0).

Scores pull requests and cross-repository AI work packages out-of-session across
three orthogonal engineering risk axes:
1. ``blast_radius_score``: downstream services, shared libraries, and repo fan-out.
2. ``behavioral_complexity_score``: lock/async concurrency, state-machine shifts,
   and retry/ordering changes independent of raw line count.
3. ``potential_damage_score``: reversible two-way config/UI changes vs irreversible
   one-way-door database migrations, ledger schemas, or cryptographic key edits.

Routes changes into ``GREEN_AUTO_MERGE``, ``YELLOW_PR_REVIEW``, or
``RED_SPEC_SIGN_OFF``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

_CONCURRENCY_RE = re.compile(
    r"\b(?:asyncio\.Lock|threading\.Lock|Semaphore|state_machine|atomic|transaction|race|deadlock)\b",
    re.IGNORECASE,
)
_ONE_WAY_PATH_RE = re.compile(
    r"(?:migrations?/|alembic/|schema\.sql|ledger|crypto|kms|auth/keys|terraform/)",
    re.IGNORECASE,
)
_ONE_WAY_DIFF_RE = re.compile(
    r"\b(?:DROP\s+TABLE|ALTER\s+TABLE|TRUNCATE\b|rotate_master_key|irreversible)",
    re.IGNORECASE,
)


class PullRequestSlice(BaseModel):
    """Single PR inside a single-repo or multi-repo AI work package."""

    pr_id: str = Field(min_length=1)
    repo_name: str = Field(min_length=1)
    touched_files: list[str] = Field(min_length=1)
    downstream_dependents: int = Field(default=0, ge=0)
    diff_excerpt: str = ""
    deterministic_tests_passed: bool = True


class MergeRiskAssessment(BaseModel):
    """3-axis orthogonal merge-risk breakdown and routing lane."""

    package_id: str
    repo_count: int
    pr_count: int
    blast_radius_score: float
    behavioral_complexity_score: float
    potential_damage_score: float
    is_one_way_door: bool
    lane: str
    triggered_factors: list[str]


class OrthogonalMergeRiskScorer:
    """Scores PRs and multi-repo work packages into Green, Yellow, or Red lanes."""

    def score_work_package(
        self,
        package_id: str,
        prs: Sequence[PullRequestSlice],
    ) -> MergeRiskAssessment:
        if not package_id.strip():
            raise ValueError("package_id must be non-empty")
        if not prs:
            raise ValueError("prs must contain at least one PullRequestSlice")

        repos = {p.repo_name for p in prs}
        all_files = [f for p in prs for f in p.touched_files]
        max_dependents = max(p.downstream_dependents for p in prs)
        joined_diffs = "\n".join(p.diff_excerpt for p in prs)
        all_tests_green = all(p.deterministic_tests_passed for p in prs)

        blast = min(
            100.0,
            (len(repos) - 1) * 20.0 + max_dependents * 8.0 + min(30.0, len(all_files) * 3.0),
        )

        has_concurrency = bool(_CONCURRENCY_RE.search(joined_diffs))
        complexity = min(
            100.0,
            (45.0 if has_concurrency else 0.0) + min(40.0, len(prs) * 8.0),
        )

        one_way_path = any(_ONE_WAY_PATH_RE.search(f) for f in all_files)
        one_way_diff = bool(_ONE_WAY_DIFF_RE.search(joined_diffs))
        is_one_way = one_way_path or one_way_diff
        damage = 90.0 if is_one_way else min(45.0, max_dependents * 6.0)

        factors: list[str] = []
        if len(repos) > 1:
            factors.append(f"multi_repo_fanout:{len(repos)}")
        if has_concurrency:
            factors.append("concurrency_or_state_shift")
        if is_one_way:
            factors.append("one_way_door_schema_or_crypto")
        if not all_tests_green:
            factors.append("deterministic_tests_failed")

        if is_one_way or damage >= 75.0 or blast >= 70.0:
            lane = "RED_SPEC_SIGN_OFF"
        elif not all_tests_green or blast >= 30.0 or complexity >= 40.0:
            lane = "YELLOW_PR_REVIEW"
        else:
            lane = "GREEN_AUTO_MERGE"

        return MergeRiskAssessment(
            package_id=package_id,
            repo_count=len(repos),
            pr_count=len(prs),
            blast_radius_score=round(blast, 2),
            behavioral_complexity_score=round(complexity, 2),
            potential_damage_score=round(damage, 2),
            is_one_way_door=is_one_way,
            lane=lane,
            triggered_factors=factors,
        )
