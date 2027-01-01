"""Random synthetic fixed slots for comparing the two slot optimizers.

A case is fully determined by its kind, size and seed. All names and IDs are
invented. ``solve`` runs the production continuity and optimization passes.
"""

from dataclasses import dataclass, field
from random import Random

from solvers.python_cpsat.engine.data_loader import (
    Class, HistoricalPairing, Instructor, Swimmer, SwimmerType,
)
from solvers.python_cpsat.engine.fixed_class_workflow import (
    compatibility_pass_fixed_rosters, continuity_pass_fixed_rosters,
)

# "unlike_history" is a stress case for claims recorded in different units.
KINDS = ("ordinary", "full", "shortage", "no_history", "mixed_assessment", "tied", "familiar",
         "incomplete_traits", "no_traits")
UNKNOWN_TYPE = "8"


@dataclass
class SlotCase:
    singles: list = field(default_factory=list)
    pairs: list = field(default_factory=list)
    staff: list = field(default_factory=list)
    history: list = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    scores: dict = field(default_factory=dict)
    kept: list = field(default_factory=list)

    # The scorer and loader interfaces used by the two passes.
    swimmer_types = {"1": SwimmerType("1", "Synthetic"),
                     UNKNOWN_TYPE: SwimmerType(UNKNOWN_TYPE, "Non-Response / Unknown")}

    def get_style_code(self, _style_id):
        return None

    def score_match_value(self, swimmer, instructor, _style_lookup=None):
        return self.scores[swimmer.swimmer_id, instructor.instructor_id]

    @property
    def groups(self):
        return {row.class_id: members for row, *members in [*self.singles, *self.pairs]}


def make_slot(kind, bookings, seed, *, staff=None):
    """Build one slot. ``kind`` is one of ``KINDS``."""
    rng = Random(f"{kind}/{bookings}/{seed}")
    if staff is None:
        spare = max(1, bookings // 5)
        staff = {"ordinary": bookings + spare, "full": bookings, "shortage": max(1, bookings - spare)}.get(
            kind, bookings + rng.choice((-spare, 0, spare)))
    staff = max(1, staff)
    case = SlotCase()
    for n in range(staff):
        case.staff.append(Instructor(
            f"{n + 1:04}", "Coach", f"I{n + 1:04}", "1", "2", "1", "2", False, True,
            rng.random() < 0.7, rng.random() < 0.8,
            rng.random() < (0.5 if kind == "unlike_history" else 0.6)))
        if kind == "no_traits" or kind == "incomplete_traits" and rng.random() < 0.4:
            setattr(case.staff[-1], rng.choice(("primary_color_id", "secondary_color_id", "secondary_style_id")), None)
    ids = [coach.instructor_id for coach in case.staff]
    unknown = {"mixed_assessment": 0.4, "ordinary": 0.1, "shortage": 0.1}.get(kind, 0)
    term = rng.choice(("Spring", "Fall", ""))
    # Mixed evidence units exercise the comparison of unlike histories.
    units = rng.choice((("actual", "scheduled"), ("scheduled",), ("actual", "scheduled")))
    number = 0
    for n in range(bookings):
        members = []
        for _ in range(1 + (rng.random() < 0.4)):
            number += 1
            sid = f"{number:05}"
            age = rng.choice((8, 8, 8, 8, 9, 2, 19)) if not members else members[0].age
            members.append(Swimmer(sid, "Swimmer", sid, UNKNOWN_TYPE if rng.random() < unknown else "1",
                                   3, age, rng.random() < (0.4 if kind == "unlike_history" else 0.15)))
            for iid in ids:
                case.scores[sid, iid] = (
                    rng.choice((50, 60, 70)) if kind == "tied"
                    else rng.randrange(7500, 9501) / 100 if kind == "familiar"
                    else rng.randrange(2000, 10001) / 100)
            if kind != "no_history" and rng.random() < 0.5:
                iid = rng.choice(ids)
                count = rng.randrange(1, 4 if kind == "tied" else 25)
                if kind != "familiar" or rng.random() < 0.2:
                    case.history.append(HistoricalPairing(sid, iid, "Earlier", count))
                known = ([rng.choice(("actual", "scheduled"))] if kind == "unlike_history" else
                         [unit for unit in units if rng.random() < 0.8] or [units[0]])
                case.evidence[sid] = {"instructor_id": iid,
                                      "counts": {unit: count + rng.randrange(3) for unit in known}}
            if kind != "no_history" and rng.random() < (0.9 if kind == "familiar" else 0.3):
                past = rng.sample(ids, min(len(ids), rng.randrange(1, 4)))
                case.evidence.setdefault(sid, {})["familiar"] = past
                # Some past instructors have counted lessons. The rest are only familiar.
                backups = {iid: {"counts": {rng.choice(("reported", "estimated")): rng.randrange(1, 4 if kind == "tied" else 25)},
                                 "last": rng.choice(("", "2026-03-30", "2026-06-29"))}
                           for iid in past if rng.random() < 0.5 and iid != case.evidence[sid].get("instructor_id")}
                case.evidence[sid]["backups"] = backups
        row = Class(f"{n + 1:04}", "Mon", "16:00", "16:30", None, *(s.swimmer_id for s in members),
                    booking_type=rng.choice(("private", "")) if len(members) == 1 else "", session=term)
        (case.singles if len(members) == 1 else case.pairs).append((row, *members))
    if rng.random() < 0.3:
        case.kept.append(dict(type="individual", compatibility_score=rng.choice((None, 55.5, 82.0))))
    return case


def solve(case, optimizer, **config):
    """Return matches by booking and the plan with its reasons and flags."""
    plan = continuity_pass_fixed_rosters(
        case.singles, case.pairs, case.staff, case.history, evidence=case.evidence)
    matches = compatibility_pass_fixed_rosters(
        case.singles, case.pairs, case.staff, case, case,
        config={"fixed_optimizer": optimizer, **config}, plan=plan, kept=case.kept)
    return {m["class_id"]: m for m in matches}, plan
