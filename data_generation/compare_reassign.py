"""Aggregate diagnostics for a completed independent Reassign job.

The caller verifies comparability of dates, times, program and purchased size,
then supplies {class_id: (member_ids, reference_instructor_id)} for this slot.
References never enter generation, history or scoring inputs.
"""

import json
from collections import Counter

from core.scoring import CompatibilityScorer
from core.swimmer_types import find_non_response_swimmer_type_id
from solvers.python_cpsat.engine.booking_scores import score_members, traits_complete
from solvers.python_cpsat.engine.config import CPSAT
from solvers.python_cpsat.engine.data_loader import DataLoader
from solvers.python_cpsat.engine.hard_constraints import instructor_qualification_gaps


def _equivalent(members, first, second, loader, scorer, history):
    """Sufficient test for an interchangeable edge, never an optimality claim."""
    if any(history.get(m.swimmer_id, {}).get("familiar") for m in members):
        return False
    if any(instructor_qualification_gaps(m, second) for m in members):
        return False
    # Exact equality also preserves the weakest partner and assessment count.
    return score_members(members, first, scorer, loader) == score_members(members, second, scorer, loader)


def compare_reassign(job, references):
    """Count outcomes and overlapping evidence for differences. Return no record values."""
    result = json.loads((job / "result.json").read_text(encoding="utf-8"))
    history = json.loads((job / "history_evidence.json").read_text(encoding="utf-8"))
    loader = DataLoader.from_files(
        job / "classes_eligible.csv", job / "swimmers_eligible.csv", job / "instructors_eligible.csv",
        job / "history_eligible.csv", job / "reference_inputs",
    )
    if not result["ok"] or any(row.instructor_id for row in loader.classes.values()):
        raise ValueError("Use a completed Reassign run with no retained assignments.")
    scorer = CompatibilityScorer(loader.color_rankings, loader.style_rankings)
    unknown = find_non_response_swimmer_type_id({k: v.swimmer_type_name for k, v in loader.swimmer_types.items()})
    selected = {m["class_id"]: m["instructor_id"] for m in result["matches"]}
    occupied = {iid: cid for cid, iid in selected.items()}
    groups = {row.class_id: members for group in loader.get_fixed_class_entities() for row, *members in group}
    membership = {cid: [m.swimmer_id for m in members] for cid, members in groups.items()}
    membership.update({g["class_id"]: g["ids"] for g in result["unassigned_groups"]})
    counts = Counter()
    for cid, (expected, reference) in references.items():
        if not reference or not expected or sorted(expected) != sorted(membership.get(cid, ())):
            counts["excluded_missing_or_changed"] += 1
            continue
        chosen = selected.get(cid)
        if not chosen:
            counts["unassigned"] += 1
            continue
        if chosen == reference:
            counts["same"] += 1
            continue
        counts["different"] += 1
        members = groups[cid]
        familiar = {iid for m in members for iid in history.get(m.swimmer_id, {}).get("familiar", [])}
        if not familiar:
            counts["no_counted_history"] += 1
        if chosen in familiar:
            counts["chosen_familiar"] += 1
        if reference in familiar:
            counts["reference_familiar"] += 1
        if any(m.swimmer_type_id == unknown for m in members):
            counts["missing_assessment"] += 1
        other = loader.instructors.get(reference)
        if not other:
            counts["outside_pool"] += 1
            continue
        if reference in occupied:
            counts["reference_occupied"] += 1
        gaps = {gap for m in members for gap in instructor_qualification_gaps(m, other)}
        if gaps:
            counts["qualification_gap"] += 1
            counts.update("requires_" + gap for gap in gaps)
            continue
        instructor = loader.instructors[chosen]
        displaced = occupied.get(reference)
        if _equivalent(members, instructor, other, loader, scorer, history) and (
            displaced is None or _equivalent(groups[displaced], other, instructor, loader, scorer, history)
        ):
            counts["equivalent_swap" if displaced else "equivalent_replacement"] += 1
        if not all(map(traits_complete, (instructor, other))):
            counts["missing_instructor_traits"] += 1
            continue
        current, alternative = (score_members(members, i, scorer, loader)[0] for i in (instructor, other))
        if current is None or alternative is None:
            counts["unscored"] += 1
            continue
        # Compare at solver precision. Equal booking scores do not imply a tied slot optimum.
        scale = CPSAT["score_scale_factor"]
        delta = round(current * scale) - round(alternative * scale)
        counts["equal_score" if not delta else "chosen_higher" if delta > 0 else "reference_higher"] += 1
    return dict(counts)
