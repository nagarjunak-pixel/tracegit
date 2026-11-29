"""tracegit — Local-First Git for AI Agent Execution Traces, Diff/Bisect, CI Gate & MCP Server."""

from __future__ import annotations

from tracegit.gate.delta_residue_pruner import (
    DiffHunkSpec,
    PrunedResidueReport,
    analyze_delta_residue,
    prune_exploration_steps,
)

__version__ = "1.1.0"

__all__ = [
    "DiffHunkSpec",
    "PrunedResidueReport",
    "__version__",
    "analyze_delta_residue",
    "prune_exploration_steps",
]
