"""tracegit — Local-First Git for AI Agent Execution Traces, Diff/Bisect, CI Gate & MCP Server."""

from __future__ import annotations

from tracegit.gate.delta_residue_pruner import (
    DiffHunkSpec,
    PrunedResidueReport,
    analyze_delta_residue,
    prune_exploration_steps,
)
from tracegit.gate.spec_and_review_gate import (
    LEGOREVIEW_CATEGORIES,
    CombinedPRGateReport,
    HunkReviewFinding,
    LegoReviewReport,
    ReviewDiffHunk,
    SpecAmbiguityReport,
    evaluate_spec_ambiguity_gate,
    score_legoreview_diff_hunks,
)

__version__ = "1.2.0"

__all__ = [
    "CombinedPRGateReport",
    "DiffHunkSpec",
    "HunkReviewFinding",
    "LEGOREVIEW_CATEGORIES",
    "LegoReviewReport",
    "PrunedResidueReport",
    "ReviewDiffHunk",
    "SpecAmbiguityReport",
    "__version__",
    "analyze_delta_residue",
    "evaluate_spec_ambiguity_gate",
    "prune_exploration_steps",
    "score_legoreview_diff_hunks",
]
