"""Prepare an explicitly chosen keep/reassign policy without changing sources."""

import json

from core.roster_scope import InputValidationError
from solvers.python_cpsat.engine.config import DATA_VALIDATION
from solvers.python_cpsat.engine.data_loader import (
    DataLoader, _coerce_bool, _require_columns, _required_float, _required_id,
)
from solvers.python_cpsat.engine.notes_parser import notes_exclude_instructor
from solvers.python_cpsat.engine.partial_roster import (
    _review_swimmer, instructor_trait_ids, missing_instructor_fields, pair_problem,
)
from solvers.python_cpsat.engine.qualifications import qualification_gaps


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
        if missing_instructor_fields(instructor, trait_ids):
            raise InputValidationError(f'Cannot keep instructor {iid}: complete their profile first, or choose Reassign')
        can_teach_babies = _coerce_bool(instructor['can_teach_babies'], 'can_teach_babies', instructor_row)
        can_teach_adults = _coerce_bool(instructor['can_teach_adults'], 'can_teach_adults', instructor_row)
        can_teach_adapted = _coerce_bool(instructor['can_teach_adapted'], 'can_teach_adapted', instructor_row)
        ids = [row.get(k, '').strip() for k in ('swimmer_1_id', 'swimmer_2_id') if row.get(k, '').strip()]
        if not ids:
            raise InputValidationError('Keeping an assignment requires explicit swimmer group membership')
        members = []
        for sid in ids:
            swimmer_row, swimmer = swimmers.get(sid, (None, None))
            if not swimmer or any(not swimmer.get(k, '').strip() for k in ('first_name', 'last_name', 'age', 'skill_level', 'has_special_needs')):
                raise InputValidationError(f'Cannot verify kept assignment for swimmer {sid}: required information is missing')
            members.append(_review_swimmer(sid, swimmer, swimmer_row))
            name = f"{instructor['first_name']} {instructor['last_name']}".strip()
            if notes_exclude_instructor(swimmer.get("notes", ""), name):
                raise InputValidationError("Swimmer exclusion prevents Keep. Choose Reassign.")
            age = _required_float(swimmer['age'], 'age', swimmer_row,
                                  minimum=DATA_VALIDATION['min_age'], maximum=DATA_VALIDATION['max_age'])
            if qualification_gaps(
                age=age,
                has_special_needs=_coerce_bool(swimmer['has_special_needs'], 'has_special_needs', swimmer_row),
                can_teach_babies=can_teach_babies,
                can_teach_adults=can_teach_adults,
                can_teach_adapted=can_teach_adapted,
            ):
                raise InputValidationError(f'Cannot keep instructor {iid} for swimmer {sid}: required teaching qualification is missing')

        if len(members) == 2 and (problem := pair_problem(row["class_id"], *members)):
            raise InputValidationError(problem)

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


def apply_choice(frame, assignments, choice):
    for assignment in assignments:
        index = frame.index[frame['class_id'] == assignment['class_id']]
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
