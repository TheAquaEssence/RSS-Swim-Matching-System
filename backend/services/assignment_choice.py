"""Prepare an explicitly chosen keep/reassign policy without changing sources."""

import json

from core.instructor_profile import clean
from core.roster_scope import InputValidationError
from solvers.python_cpsat.engine.data_loader import (
    DataLoader, _optional_permission, _require_columns, _required_id,
)
from solvers.python_cpsat.engine.partial_roster import (
    _review_swimmer, instructor_trait_ids,
)
from solvers.python_cpsat.engine.qualifications import PERMISSIONS, qualification_gaps


class QualificationGap(InputValidationError):
    """An instructor who lacks, or never confirmed, a permission that one member needs."""

    def __init__(self, message, gaps, unknown):
        super().__init__(message)
        self.gaps, self.unknown = list(gaps), list(unknown)


def keep_validator(swimmers_path, instructors_path, reference_paths):
    reader = DataLoader('')

    def profiles(path, label, key):
        records = reader._read_csv(path, label)
        _require_columns(records, {key}, label)
        indexed = {}
        for number, row in enumerate(records.to_dict("records"), 2):
            identifier = _required_id(row[key], key, number)
            if identifier in indexed:
                raise InputValidationError(f"Cannot keep assignments with duplicate {key} in {label}")
            indexed[identifier] = (number, row)
        return indexed

    swimmers = profiles(swimmers_path, "swimmers", "swimmer_id")
    instructors = profiles(instructors_path, "instructors", "instructor_id")
    trait_ids = instructor_trait_ids(*reference_paths)

    def check(row, iid):
        instructor_row, instructor = instructors.get(iid, (None, None))
        if not instructor:
            raise InputValidationError(f'Cannot keep instructor {iid}: absent from the pool or assigned to more than one group')
        # Keep needs only the permissions this booking requires, never a complete profile.
        confirmed = clean(instructor, trait_ids)
        permissions = {field: _optional_permission(confirmed, field, instructor_row)
                       for field in PERMISSIONS.values()}
        ids = [row.get(k, '').strip() for k in ('swimmer_1_id', 'swimmer_2_id') if row.get(k, '').strip()]
        if not ids:
            raise InputValidationError('Keeping an assignment requires explicit swimmer group membership')
        for sid in ids:
            swimmer_row, swimmer = swimmers.get(sid, (None, None))
            if not swimmer or any(not swimmer.get(k, '').strip() for k in ('first_name', 'last_name')):
                raise InputValidationError(f'Cannot verify kept assignment for swimmer {sid}: required information is missing')
            member = _review_swimmer(sid, swimmer, swimmer_row, row)
            if gaps := qualification_gaps(
                age=member.age,
                age_needs=member.age_needs,
                has_special_needs=member.has_special_needs is not False,
                **permissions,
            ):
                unknown = [gap for gap in gaps if permissions[PERMISSIONS[gap]] is None]
                raise QualificationGap(
                    f'Cannot keep instructor {iid} for swimmer {sid}: '
                    + (f'permission unknown for {", ".join(unknown)}. Confirm it or choose Reassign'
                       if unknown == list(gaps) else 'required teaching qualification is missing'), gaps, unknown)

    return check


def validate_kept(frame, swimmers_path, instructors_path, reference_paths):
    check = keep_validator(swimmers_path, instructors_path, reference_paths)
    occupied = set()
    for row in frame.to_dict("records"):
        if iid := row.get("instructor_id", "").strip():
            if iid in occupied:
                raise InputValidationError(f"Cannot keep instructor {iid}: assigned to more than one group")
            check(row, iid)
            occupied.add(iid)


def existing_assignments(rows):
    found = []
    for row in rows:
        try:
            candidates = json.loads(row.get('existing_assignments') or '[]')
        except (json.JSONDecodeError, RecursionError) as exc:
            raise InputValidationError("Check the existing_assignments JSON for this booking") from exc
        if not isinstance(candidates, list) or any(
            not isinstance(item, list) or len(item) != 2 or not all(isinstance(v, str) for v in item)
            for item in candidates
        ):
            raise InputValidationError('Existing assignment information must contain instructor ID/name pairs')
        iid = row.get('instructor_id', '').strip()
        name = row.get('instructor_name', '').strip()
        if candidates and iid and all(item[0].strip() != iid for item in candidates):
            candidates.append([iid, name])
        if not candidates and (iid or name):
            candidates = [[iid, name]]
        if candidates:
            found.append({'class_id': row['class_id'], 'instructors': candidates})
    return found


def link_instructors(row):
    """Instructors named only by an active enrollment link. They never gain preference."""
    try:
        ids = json.loads(row.get("link_instructors") or "[]")
    except (json.JSONDecodeError, RecursionError) as exc:
        raise InputValidationError("Check the link_instructors JSON for this booking") from exc
    if not isinstance(ids, list) or not all(isinstance(iid, str) for iid in ids):
        raise InputValidationError("Linked instructors must be a list of IDs")
    return ids


def unavailable_conflicts(rows, assignments, pool):
    """Explain disputed bookings whose Classes instructor is outside the pool. They must be reassigned."""
    by_id = {row["class_id"]: row for row in rows}
    reasons = {}
    for assignment in assignments:
        linked = link_instructors(by_id[assignment["class_id"]])
        ids = [iid for iid, _ in assignment["instructors"]]
        if linked and ids and not set(ids) & set(pool):
            reasons[assignment["class_id"]] = (
                f"Reassign set automatically. Classes lists instructor {', '.join(ids)}, who is outside the confirmed "
                f"pool, so Keep is unavailable. Linked instructor {', '.join(linked)} gets no preference."
            )
    return reasons


def apply_choice(frame, assignments, choice):
    """Set or release each assignment and keep the imported one beside it."""
    if "original_assignments" not in frame:
        frame["original_assignments"] = "[]"
    for assignment in assignments:
        index = frame.index[frame['class_id'] == assignment['class_id']]
        frame.loc[index, "original_assignments"] = json.dumps(assignment["instructors"])
        decision = choice[assignment["class_id"]] if isinstance(choice, dict) else choice
        if decision == 'keep':
            if len(assignment['instructors']) != 1 or len(index) != 1:
                raise InputValidationError(f"Class {assignment['class_id']} has multiple existing instructors; correct the input or choose Reassign")
            iid, name = assignment['instructors'][0]
            iid = _required_id(iid, "instructor_id", int(index[0]) + 2)
        else:
            iid, name = '', ''
        frame.loc[index, 'instructor_id'] = iid
        frame.loc[index, 'instructor_name'] = name
    if 'existing_assignments' in frame:
        frame['existing_assignments'] = '[]'
