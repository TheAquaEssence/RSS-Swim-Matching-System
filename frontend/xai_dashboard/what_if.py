"""What-If Engine for instant swap/relax/tune queries using CompatibilityScorer."""

import math
from collections.abc import Collection
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from core.instructor_profile import TRAITS
from core.reference_values import reference_label
from core.entity_ids import EntityId
from core.roster_scope import InputValidationError
from core.scoring.compatibility_scorer import CompatibilityScorer
from core.scoring.ranking_loader import RankingLoader
from core.scoring.config import SCORING_WEIGHTS
from frontend.xai_dashboard.data_manager import match_swimmer_ids
from core.swimmer_types import find_non_response_swimmer_type_id
from solvers.python_cpsat.engine.booking_scores import combine
from solvers.python_cpsat.engine.qualifications import PERMISSIONS, qualification_gaps


_QUALIFICATION_BLOCKERS = {"adapted": "adapted", "baby": "babies", "adult": "adults"}


def _profile_reference_id(
    value: str | int, reference_ids: Collection[str], label: str, *, frozen: bool,
) -> str:
    if type(value) is int and frozen:
        # Older profiles stored int(float(csv_id)), which can collapse
        # distinct spellings and round large integers before conversion.
        matches = []
        for reference_id in reference_ids:
            try:
                numeric_id = int(float(reference_id))
            except (ValueError, OverflowError):
                continue
            if numeric_id == value:
                matches.append(reference_id)
        if len(matches) == 1:
            return matches[0]
        if matches:
            choices = ", ".join(repr(reference_id) for reference_id in sorted(matches))
            raise InputValidationError(
                f"This older run has an ambiguous {label} ID {value}: {choices}. "
                "Check the profile IDs in the source files and generate a new run to see the explanation."
            )
    elif str(value) in reference_ids:
        return str(value)
    raise InputValidationError(
        f"The {label} ID {value!r} stored with this run is missing from its reference table. "
        "Check the profile IDs in the source files and generate a new run to see the explanation."
    )


class WhatIfEngine:
    """Provides instant what-if queries using the CompatibilityScorer."""

    def __init__(self, data_manager, source_dir: str = "data/source"):
        self.dm = data_manager
        self._has_frozen_references = False
        job_dir = getattr(data_manager, 'job_dir', None)
        if isinstance(job_dir, (str, Path)):
            snapshot = Path(job_dir) / 'reference_inputs'
            if snapshot.is_dir():
                source_dir = str(snapshot)
                self._has_frozen_references = True
        loader = RankingLoader(source_dir)
        color_rankings, style_rankings = loader.load_all()
        self._default_scorer = CompatibilityScorer(color_rankings, style_rankings)
        self._color_rankings = color_rankings
        self._style_rankings = style_rankings
        self._swimmer_type_ids = {type_id for type_id, _ in color_rankings}

        types = pd.read_csv(Path(source_dir) / "swimmer_types.csv", dtype=str, keep_default_na=False)
        self._unknown = find_non_response_swimmer_type_id(dict(zip(
            types["swimmer_type_id"].str.strip(), types["swimmer_type_name"].str.strip())))
        colors = pd.read_csv(Path(source_dir) / "personality_colors.csv", dtype=str, keep_default_na=False)
        self._color_labels = {row["color_id"].strip(): reference_label(row, "color_name") for row in colors.to_dict("records")}
        styles = pd.read_csv(Path(source_dir) / "instructor_styles.csv", dtype=str, keep_default_na=False)
        style_ids = styles["style_id"].str.strip()
        self._style_labels = {row["style_id"].strip(): reference_label(row, "style_name") for row in styles.to_dict("records")}
        self._style_codes = dict(zip(style_ids, styles["style_code"].str.strip()))

    def group_profiles(self, swimmer_id: EntityId) -> List[Optional[Dict]]:
        for match in self.dm.matches:
            ids = match_swimmer_ids(match)
            if str(swimmer_id) in map(str, ids):
                return [self.dm.get_swimmer(sid) for sid in ids]
        for group in self.dm.unassigned_groups:
            ids = group["ids"]
            if str(swimmer_id) in map(str, ids):
                return [self.dm.get_swimmer(sid) for sid in ids]
        return [self.dm.get_swimmer(swimmer_id)]

    def score_group(self, profiles, instructor, scorer=None):
        """Compare a fixed booking using the same objective as compatibility matching."""
        if any(not profile for profile in profiles):
            return {"score": None, "detail": {}, "profile_missing": True}
        members = [self.score_swimmer_instructor(profile, instructor, scorer) for profile in profiles]
        result = combine([m["score"] for m in members])
        if len(members) == 1:
            return {**members[0], **result}
        aggregation = ("insufficient_information", "one_assessed_member", "harmonic_mean")[result["assessed_count"]]
        return {**result, "detail": {}, "member_scores": members, "aggregation": aggregation}

    def replacement_blocks(self, profiles, instructor):
        blocked = []
        for profile in profiles:
            if not profile:
                blocked.append('missing swimmer profile')
            else:
                blocked.extend(self.check_constraints(profile, instructor))
        if any(str(m.get('instructor_id')) == str(instructor['instructor_id']) for m in self.dm.matches):
            blocked.append('instructor already assigned to another group')
        return list(dict.fromkeys(blocked))

    def ranked_replacements(self, profiles, current_instructor_id: EntityId) -> List[Dict]:
        """Score and explain other instructors in stable descending score order."""
        alternatives = []
        for instructor in self.dm.all_instructors():
            instructor_id = instructor["instructor_id"]
            if str(instructor_id) == str(current_instructor_id):
                continue
            scores = self.score_group(profiles, instructor)
            scores["instructor_id"] = instructor_id
            scores["instructor_name"] = instructor.get("name", "")
            blocked = self.replacement_blocks(profiles, instructor)
            scores["eligible"] = not blocked
            scores["blocked_by"] = blocked
            scores["why_not"] = (
                "Not eligible: " + ", ".join(blocked) if blocked
                else "Available qualified replacement (compatibility comparison)"
            )
            alternatives.append(scores)
        alternatives.sort(key=lambda item: (item["score"] is not None, item["score"] or 0), reverse=True)
        return alternatives

    def score_swimmer_instructor(self, swimmer_profile: Dict, instructor_profile: Dict,
                                   scorer: Optional[CompatibilityScorer] = None) -> Dict:
        """Score a swimmer-instructor pair and return breakdown."""
        if swimmer_profile.get("swimmer_type_id") is None:
            return {"score": None, "detail": {}}
        s = scorer or self._default_scorer
        frozen = self._has_frozen_references
        type_id = _profile_reference_id(
            swimmer_profile["swimmer_type_id"], self._swimmer_type_ids, "swimmer type", frozen=frozen,
        )
        if type_id == self._unknown:
            return {"score": None, "detail": {}}
        if not all(instructor_profile.get(key) not in (None, "") for key in TRAITS):
            return {"score": None, "detail": {}, "traits_missing": True}
        pc_id = _profile_reference_id(instructor_profile["primary_color_id"], self._color_labels, "colour", frozen=frozen)
        sc_id = _profile_reference_id(instructor_profile["secondary_color_id"], self._color_labels, "colour", frozen=frozen)
        ps_id = _profile_reference_id(instructor_profile["primary_style_id"], self._style_labels, "style", frozen=frozen)
        ss_id = _profile_reference_id(instructor_profile["secondary_style_id"], self._style_labels, "style", frozen=frozen)
        result = s.score(
            swimmer_type_id=type_id,
            primary_color_id=pc_id,
            secondary_color_id=sc_id,
            primary_style_id=ps_id,
            secondary_style_id=ss_id,
            primary_style_code=self._style_codes.get(ps_id, ""),
        )

        cs = result.color_score
        ss = result.style_score

        return {
            "score": round(result.combined_score, 2),
            "color_score": round(cs.normalized, 4),
            "style_score": round(ss.normalized, 4),
            "is_dia": ss.is_dia,
            "detail": {
                "primary_color": {
                    "rank": cs.primary_rank,
                    "of": cs.total_options,
                    "points": cs.primary_points,
                    "weight": 2.0,
                    "weighted": cs.primary_weighted,
                    "label": self._color_labels.get(pc_id, "?"),
                },
                "secondary_color": {
                    "rank": cs.secondary_rank,
                    "of": cs.total_options,
                    "points": cs.secondary_points,
                    "weight": 1.0,
                    "weighted": cs.secondary_weighted,
                    "label": self._color_labels.get(sc_id, "?"),
                },
                "color_raw_total": cs.raw_total,
                "color_min": cs.bounds[0],
                "color_max": cs.bounds[1],
                "primary_style": {
                    "rank": ss.primary_rank,
                    "of": ss.total_options,
                    "points": ss.primary_points,
                    "weight": 2.0 if not ss.is_dia else 0,
                    "weighted": ss.primary_weighted,
                    "label": self._style_labels.get(ps_id, "?"),
                },
                "secondary_style": {
                    "rank": ss.secondary_rank,
                    "of": ss.total_options,
                    "points": ss.secondary_points,
                    "weight": 1.0 if not ss.is_dia else 2.0,
                    "weighted": ss.secondary_weighted,
                    "label": self._style_labels.get(ss_id, "?"),
                },
                "style_raw_total": ss.raw_total,
                "style_min": ss.bounds[0],
                "style_max": ss.bounds[1],
            },
        }

    def swap_explore(self, swimmer_id: EntityId, current_instructor_id: EntityId) -> Dict:
        """Compare current instructor with all alternatives for a swimmer."""
        swimmer = self.dm.get_swimmer(swimmer_id)
        if not swimmer:
            return {"error": "Swimmer not found"}

        current_instr = self.dm.get_instructor(current_instructor_id)
        profiles = self.group_profiles(swimmer_id)
        current_scores = self.score_group(profiles, current_instr) if current_instr else {}
        current_scores["instructor_id"] = current_instructor_id
        current_scores["instructor_name"] = current_instr.get("name", "") if current_instr else ""

        alternatives = self.ranked_replacements(profiles, current_instructor_id)
        for scores in alternatives:
            scores["delta"] = (round(scores["score"] - current_scores["score"], 2)
                               if None not in (scores["score"], current_scores.get("score")) else None)
        return {"current": current_scores, "alternatives": alternatives}

    def tune_weights(self, weights: Dict) -> List[Dict]:
        """Re-score all matches with adjusted weights."""
        merged = {**SCORING_WEIGHTS, **weights}
        tuned_scorer = CompatibilityScorer(self._color_rankings, self._style_rankings, weights=merged)

        results = []
        for match in self.dm.matches:
            ids = match_swimmer_ids(match)
            profiles = [self.dm.get_swimmer(sid) for sid in ids]
            instructor = self.dm.get_instructor(match["instructor_id"])
            if not instructor or not all(profiles):
                continue
            original = self.score_group(profiles, instructor)
            tuned = self.score_group(profiles, instructor, tuned_scorer)
            results.append({
                "swimmer_id": "+".join(map(str, ids)) if len(ids) == 2 else ids[0],
                "swimmer_ids": ids,
                "swimmer_name": " & ".join(profile.get("name", "") for profile in profiles),
                "instructor_id": match["instructor_id"],
                "instructor_name": match.get("instructor_name", ""),
                "original_score": original["score"],
                "tuned_score": tuned["score"],
                "delta": round(tuned["score"] - original["score"], 2) if original["score"] is not None else None,
            })
        return results

    def relax_constraint(self, swimmer_id: EntityId, constraint: str) -> Dict:
        """Explain a hypothetical change without granting replacement eligibility."""
        if not self.dm.get_swimmer(swimmer_id):
            return {"error": "Swimmer not found"}

        profiles = self.group_profiles(swimmer_id)
        affected = []
        for instructor in self.dm.all_instructors():
            blocked = self.replacement_blocks(profiles, instructor)
            if constraint not in blocked:
                continue
            affected.append({
                **self.score_group(profiles, instructor),
                "instructor_id": instructor["instructor_id"],
                "instructor_name": instructor.get("name", ""),
                "eligible": False,
                "blocked_by": blocked,
                "remaining_blockers": [reason for reason in blocked if reason != constraint],
            })

        affected.sort(key=lambda item: item["score"] or 0, reverse=True)
        return {
            "hypothetical": True,
            "swimmer_id": swimmer_id,
            "relaxed": constraint,
            "affected_instructors": affected,
        }

    def check_constraints(self, swimmer: Dict, instructor: Dict) -> List[str]:
        """Check which hard constraints block this swimmer-instructor pair."""
        blocked = []
        if swimmer.get("missing_information") or any(
            swimmer.get(key) is None for key in ("swimmer_type_id",)
        ):
            blocked.append('missing swimmer information')
        if str(instructor.get("instructor_id")) in (swimmer.get("blocked_instructors") or ()):
            blocked.append('blocked by staff')
        age = swimmer.get("age")
        if not isinstance(age, (int, float)) or not math.isfinite(age):
            age = None
        gaps = qualification_gaps(
            age=age,
            age_needs=tuple(needs) if (needs := swimmer.get("age_needs")) else None,
            has_special_needs=swimmer.get("has_special_needs") is not False,
            can_teach_babies=instructor.get("can_teach_babies"),
            can_teach_adults=instructor.get("can_teach_adults"),
            can_teach_adapted=instructor.get("can_teach_adapted"),
        )
        blocked.extend(
            _QUALIFICATION_BLOCKERS[gap] if instructor.get(PERMISSIONS[gap]) is not None
            else f"{gap} teaching permission unknown"
            for gap in gaps
        )
        return blocked
