"""Delta Residue Attribution (DRA) hunk dependency analyzer & Merkle-preserving trace pruner.

Isolates revertible exploration diff hunks and redundant failed/duplicate trajectory steps prior
to pull-request merge while preserving cryptographic SHA-256 Merkle lineage (arXiv:2611.34875).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from pydantic import BaseModel, Field

from tracegit.store.dag_store import compute_step_merkle_root
from tracegit.types import TraceStep


class DiffHunkSpec(BaseModel):
    """Single agent-authored code diff hunk within a multi-step coding trajectory."""

    hunk_id: str = Field(..., min_length=1)
    step_index: int = Field(..., ge=0)
    file_path: str = Field(..., min_length=1)
    symbols_defined: list[str] = Field(default_factory=list)
    symbols_used: list[str] = Field(default_factory=list)
    lines_changed: int = Field(default=1, ge=1)
    reverted_later: bool = False
    verified_by_test: bool = False


class PrunedResidueReport(BaseModel):
    """Delta Residue Attribution report with preserved original-to-pruned Merkle lineage."""

    total_hunks: int
    retained_hunk_ids: list[str]
    revertible_residue_hunk_ids: list[str]
    residue_hunk_ratio: float
    residue_lines_pruned: int
    original_step_count: int
    pruned_step_count: int
    original_merkle_root: str
    pruned_merkle_root: str
    lineage_attestation_sha256: str


def prune_exploration_steps(steps: Sequence[TraceStep]) -> list[TraceStep]:
    """Remove failed tool steps and consecutive duplicate read-only probes, re-indexing cleanly."""
    kept: list[TraceStep] = []
    seen_readonly: set[tuple[str, str]] = set()
    mutating_tools = {"edit_file", "write_file", "apply_patch", "git_commit"}

    for step in steps:
        if step.status != "ok":
            continue
        sig = (step.tool_name, step.args_summary)
        if step.tool_name in mutating_tools:
            # A mutation invalidates prior read caches on the workspace
            seen_readonly.clear()
            kept.append(step)
            continue
        if step.tool_name in {"read_file", "grep", "search_code"}:
            if sig in seen_readonly:
                continue
            seen_readonly.add(sig)
        kept.append(step)

    return [s.model_copy(update={"step_index": new_idx}) for new_idx, s in enumerate(kept)]


def analyze_delta_residue(
    steps: Sequence[TraceStep],
    hunks: Sequence[DiffHunkSpec],
) -> PrunedResidueReport:
    """Identify revertible exploration diff hunks via backward symbol-dependency reachability."""
    orig_list = list(steps)
    orig_root = compute_step_merkle_root(orig_list)
    pruned_steps = prune_exploration_steps(orig_list)
    pruned_root = compute_step_merkle_root(pruned_steps)

    if not hunks:
        attestation = hashlib.sha256(f"{orig_root}:{pruned_root}:NONE".encode()).hexdigest()
        return PrunedResidueReport(
            total_hunks=0,
            retained_hunk_ids=[],
            revertible_residue_hunk_ids=[],
            residue_hunk_ratio=0.0,
            residue_lines_pruned=0,
            original_step_count=len(orig_list),
            pruned_step_count=len(pruned_steps),
            original_merkle_root=orig_root,
            pruned_merkle_root=pruned_root,
            lineage_attestation_sha256=attestation,
        )

    # Identify superseded hunks: same (file_path, non-empty tuple(symbols_defined)) overwritten later
    latest_by_sig: dict[tuple[str, tuple[str, ...]], int] = {}
    for idx, h in enumerate(hunks):
        if not h.reverted_later and h.symbols_defined:
            sig = (h.file_path, tuple(sorted(h.symbols_defined)))
            latest_by_sig[sig] = idx

    superseded_indices: set[int] = set()
    for idx, h in enumerate(hunks):
        if h.symbols_defined:
            sig = (h.file_path, tuple(sorted(h.symbols_defined)))
            if sig in latest_by_sig and latest_by_sig[sig] > idx:
                superseded_indices.add(idx)

    # Map symbol -> active defining hunk indices
    sym_to_definers: dict[str, list[int]] = {}
    for idx, h in enumerate(hunks):
        if h.reverted_later or idx in superseded_indices:
            continue
        for sym in h.symbols_defined:
            sym_to_definers.setdefault(sym, []).append(idx)

    # Seed live set with verified hunks (if any verified flag exists); else non-reverted latest hunks
    any_verified_seed = any(h.verified_by_test and not h.reverted_later for h in hunks)
    live_indices: set[int] = set()
    worklist: list[int] = []

    for idx, h in enumerate(hunks):
        if h.reverted_later or idx in superseded_indices:
            continue
        if (any_verified_seed and h.verified_by_test) or (not any_verified_seed):
            live_indices.add(idx)
            worklist.append(idx)

    while worklist:
        cur = worklist.pop()
        for needed_sym in hunks[cur].symbols_used:
            for def_idx in sym_to_definers.get(needed_sym, []):
                if def_idx not in live_indices:
                    live_indices.add(def_idx)
                    worklist.append(def_idx)

    retained_ids = [h.hunk_id for i, h in enumerate(hunks) if i in live_indices]
    residue_ids = [h.hunk_id for i, h in enumerate(hunks) if i not in live_indices]
    lines_pruned = sum(h.lines_changed for i, h in enumerate(hunks) if i not in live_indices)
    ratio = len(residue_ids) / len(hunks)

    attest_payload = f"{orig_root}:{pruned_root}:{','.join(residue_ids)}"
    attestation = hashlib.sha256(attest_payload.encode()).hexdigest()

    return PrunedResidueReport(
        total_hunks=len(hunks),
        retained_hunk_ids=retained_ids,
        revertible_residue_hunk_ids=residue_ids,
        residue_hunk_ratio=round(ratio, 6),
        residue_lines_pruned=lines_pruned,
        original_step_count=len(orig_list),
        pruned_step_count=len(pruned_steps),
        original_merkle_root=orig_root,
        pruned_merkle_root=pruned_root,
        lineage_attestation_sha256=attestation,
    )
