"""Pre-Code Specification Ambiguity Gate & 8-Category Modular Diff Hunk Reviewer.

Implements two software-engineering governance gates for AI coding agents:
1. ``evaluate_spec_ambiguity_gate`` (grounded in ClarifySDK, arXiv:2612.04314):
   Detects contradictory clauses, unbound latency/retry quantifiers, and missing
   idempotency/error contracts before an agent mutates files, returning structured
   clarifying questions rather than guessing requirements.
2. ``score_legoreview_diff_hunks`` (grounded in LegoReview, arXiv:2612.00862):
   Audits pull-request diff hunks across 8 orthogonal defect categories and computes
   a resolution-readiness score before human code-owner review.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

LEGOREVIEW_CATEGORIES: tuple[str, ...] = (
    "secret_exposure",
    "unsafe_exec_or_eval",
    "unbounded_timeout_network",
    "swallowed_exception",
    "mutable_default_arg",
    "sql_string_interpolation",
    "missing_test_for_logic_branch",
    "debug_artifact_leftover",
)

_VAGUE_QUANTIFIER_RE = re.compile(
    r"\b(?:fast|scalable|as\s+needed|appropriate\s+timeout|handle\s+errors\s+gracefully|soon)\b",
    re.IGNORECASE,
)
_EXPLICIT_METRIC_RE = re.compile(
    r"(?:\b\d+\s*(?:ms|s|sec|seconds|rps|retries|mb|gb|%)\b|\bhttp\s*[45]\d\d\b)",
    re.IGNORECASE,
)
_CRITICAL_PATH_RE = re.compile(r"(?:api|auth|payment|ledger|db|store|gateway)", re.IGNORECASE)
_CONTRACT_CLAUSE_RE = re.compile(
    r"\b(?:idempoten|retry|timeout|unauthorized|401|403|422|rollback|schema)\b",
    re.IGNORECASE,
)

_HUNK_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "secret_exposure",
        re.compile(r"(?:sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|api_key\s*=\s*['\"][^'\"]{12,}['\"])"),
        "Move credential literal to secret manager or environment variable.",
    ),
    (
        "unsafe_exec_or_eval",
        re.compile(r"\b(?:eval|exec)\s*\(|subprocess\.(?:run|Popen)\([^)]*shell\s*=\s*True"),
        "Replace dynamic eval/exec or shell=True with typed parser or argv list.",
    ),
    (
        "unbounded_timeout_network",
        re.compile(r"\b(?:requests|httpx)\.(?:get|post|put|delete)\((?![^)]*timeout\s*=)[^)]*\)"),
        "Pass an explicit timeout=... bound on outbound HTTP calls.",
    ),
    (
        "swallowed_exception",
        re.compile(r"except\s*(?:Exception|BaseException)?\s*:\s*(?:pass|\.\.\.)\b"),
        "Handle specific exception classes and log or re-raise structured errors.",
    ),
    (
        "mutable_default_arg",
        re.compile(r"def\s+\w+\([^)]*=\s*(?:\[\]|\{\}|set\(\))"),
        "Use None default sentinel or immutable tuple instead of mutable default.",
    ),
    (
        "sql_string_interpolation",
        re.compile(
            r"(?:execute|executemany)\(\s*f['\"].*?(?:SELECT|INSERT|UPDATE|DELETE)\b",
            re.IGNORECASE,
        ),
        "Bind SQL parameters via placeholders (?, :name) rather than f-strings.",
    ),
    (
        "debug_artifact_leftover",
        re.compile(r"\b(?:breakpoint\(\)|pdb\.set_trace\(\)|console\.log\()"),
        "Remove interactive debugger or debug console statements before merge.",
    ),
)

_BRANCH_LOGIC_RE = re.compile(r"^\s*(?:if|elif|for|while|try)\b")


class SpecAmbiguityReport(BaseModel):
    """Pre-code specification clarity and contradiction verdict."""

    action: str
    ambiguity_score: float
    detected_hazards: list[str]
    clarifying_questions: list[str]


class ReviewDiffHunk(BaseModel):
    """Pull-request diff hunk submitted for 8-category modular verification."""

    hunk_id: str = Field(min_length=1)
    file_path: str = Field(min_length=1)
    added_lines: list[str] = Field(default_factory=list)
    removed_lines: list[str] = Field(default_factory=list)
    has_test_evidence: bool = True


class HunkReviewFinding(BaseModel):
    """Actionable resolution-oriented finding tied to a specific hunk and category."""

    hunk_id: str
    file_path: str
    category: str
    remediation: str


class LegoReviewReport(BaseModel):
    """Aggregate 8-category PR diff review verdict."""

    verdict: str
    total_hunks: int
    total_findings: int
    resolution_ready_score: float
    category_counts: dict[str, int]
    findings: list[HunkReviewFinding]


class CombinedPRGateReport(BaseModel):
    """Combined pre-code specification gate + 8-category diff review report."""

    spec_gate: SpecAmbiguityReport
    diff_review: LegoReviewReport


def evaluate_spec_ambiguity_gate(
    spec_text: str,
    *,
    target_files: Sequence[str] = (),
) -> SpecAmbiguityReport:
    """Audit a coding task specification for contradictions and missing contracts."""
    text = spec_text.strip()
    if not text:
        raise ValueError("spec_text must be non-empty")

    lower = text.lower()
    hazards: list[str] = []
    questions: list[str] = []

    has_stateless = "stateless" in lower or "zero-persistence" in lower
    has_persist = bool(
        re.search(r"persists?\s+session|stores?\s+in\s+database|saves?\s+state", lower)
    )
    if has_stateless and has_persist:
        hazards.append("contradictory_persistence_clause")
        questions.append(
            "Specification requests both stateless execution and session/database persistence; which invariant governs?"
        )

    has_readonly = "read-only" in lower or "immutable" in lower
    has_mutation = any(
        tok in lower for tok in ("delete rows", "mutate", "write back", "update ledger")
    )
    if has_readonly and has_mutation:
        hazards.append("contradictory_mutability_clause")
        questions.append(
            "Specification marks the path read-only while requesting write/delete mutations; should writes be rejected?"
        )

    if _VAGUE_QUANTIFIER_RE.search(text) and not _EXPLICIT_METRIC_RE.search(text):
        hazards.append("unbound_nonfunctional_quantifier")
        questions.append(
            "What explicit p95 latency (ms), timeout, and retry bounds replace qualitative terms in this specification?"
        )

    touches_critical = any(_CRITICAL_PATH_RE.search(fp) for fp in target_files)
    if touches_critical and not _CONTRACT_CLAUSE_RE.search(text):
        hazards.append("missing_critical_path_error_or_idempotency_contract")
        questions.append(
            "Target files touch API/auth/storage paths; what HTTP error codes, auth checks, and idempotency semantics are required?"
        )

    score = min(1.0, round(0.35 * len(hazards), 4))
    action = "HALT_AND_CLARIFY" if hazards else "PROCEED_TO_CODE"
    return SpecAmbiguityReport(
        action=action,
        ambiguity_score=score,
        detected_hazards=hazards,
        clarifying_questions=questions,
    )


def score_legoreview_diff_hunks(hunks: Sequence[ReviewDiffHunk]) -> LegoReviewReport:
    """Evaluate PR diff hunks across the 8 orthogonal LegoReview defect categories."""
    if not hunks:
        raise ValueError("hunks must contain at least one ReviewDiffHunk")

    counts = {cat: 0 for cat in LEGOREVIEW_CATEGORIES}
    findings: list[HunkReviewFinding] = []

    for hunk in hunks:
        joined_added = "\n".join(hunk.added_lines)
        for category, pattern, remediation in _HUNK_RULES:
            if pattern.search(joined_added):
                counts[category] += 1
                findings.append(
                    HunkReviewFinding(
                        hunk_id=hunk.hunk_id,
                        file_path=hunk.file_path,
                        category=category,
                        remediation=remediation,
                    )
                )

        is_test_file = "test_" in hunk.file_path or hunk.file_path.startswith("tests/")
        adds_branch = any(_BRANCH_LOGIC_RE.search(line) for line in hunk.added_lines)
        if adds_branch and not is_test_file and not hunk.has_test_evidence:
            counts["missing_test_for_logic_branch"] += 1
            findings.append(
                HunkReviewFinding(
                    hunk_id=hunk.hunk_id,
                    file_path=hunk.file_path,
                    category="missing_test_for_logic_branch",
                    remediation="Add unit/property test covering the new conditional or loop branch.",
                )
            )

    penalty = min(1.0, 0.25 * len(findings) / max(1, len(hunks)))
    ready_score = round(max(0.0, 1.0 - penalty), 4)
    verdict = "APPROVE" if not findings else "REQUEST_CHANGES"
    return LegoReviewReport(
        verdict=verdict,
        total_hunks=len(hunks),
        total_findings=len(findings),
        resolution_ready_score=ready_score,
        category_counts=counts,
        findings=findings,
    )
