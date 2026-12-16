"""Prepare an explicitly chosen keep/reassign policy without changing sources."""

import json

from solvers.python_cpsat.engine.data_loader import DataLoader, _coerce_bool, _required_float
from solvers.python_cpsat.engine.partial_roster import missing_instructor_fields


def validate_kept(frame, swimmers_path, instructors_path):
    reader = DataLoader('')
    swimmers = {r['swimmer_id']: r for r in reader._read_csv(swimmers_path, 'swimmers').to_dict('records')}
    instructors = {}
    for profile in reader._read_csv(instructors_path, 'instructors').to_dict('records'):
        iid = profile.get('instructor_id', '').strip()
        if not iid or iid in instructors:
            raise ValueError('Cannot keep assignments with missing or duplicate instructor IDs')
        instructors[iid] = profile
    occupied = set()
    for row in frame.to_dict('records'):
        iid = row.get('instructor_id', '').strip()
        if not iid:
            continue
        instructor = instructors.get(iid)
        if not instructor or iid in occupied:
            raise ValueError(f'Cannot keep instructor {iid}: absent from the pool or assigned to more than one group')
        occupied.add(iid)
        if missing_instructor_fields(instructor):
            raise ValueError(f'Cannot keep instructor {iid}: complete their profile first, or choose Reassign')
        ids = [row.get(k, '').strip() for k in ('swimmer_1_id', 'swimmer_2_id') if row.get(k, '').strip()]
        if not ids:
            raise ValueError('Keeping an assignment requires explicit swimmer group membership')
        for sid in ids:
            swimmer = swimmers.get(sid)
            if not swimmer or any(not swimmer.get(k, '').strip() for k in ('first_name', 'last_name', 'age', 'skill_level', 'has_special_needs')):
                raise ValueError(f'Cannot verify kept assignment for swimmer {sid}: required information is missing')
            age = _required_float(swimmer['age'], 'age', 0, minimum=0, maximum=100)
            requirements = []
            if age < 2.5:
                requirements.append('can_teach_babies')
            if age >= 18:
                requirements.append('can_teach_adults')
            if _coerce_bool(swimmer['has_special_needs'], 'has_special_needs', 0):
                requirements.append('can_teach_adapted')
            if any(not _coerce_bool(instructor[key], key, 0) for key in requirements):
                raise ValueError(f'Cannot keep instructor {iid} for swimmer {sid}: required teaching qualification is missing')


def existing_assignments(rows):
    found = []
    for row in rows:
        candidates = json.loads(row.get('existing_assignments') or '[]')
        if not isinstance(candidates, list) or any(
            not isinstance(item, list) or len(item) != 2 or not all(isinstance(v, str) for v in item)
            for item in candidates
        ):
            raise ValueError('Existing assignment information must contain instructor ID/name pairs')
        if not candidates and (row.get('instructor_id', '').strip() or row.get('instructor_name', '').strip()):
            candidates = [[row.get('instructor_id', ''), row.get('instructor_name', '')]]
        if candidates:
            found.append({'class_id': row['class_id'], 'instructors': candidates})
    return found


def apply_choice(frame, assignments, choice):
    for assignment in assignments:
        index = frame.index[frame['class_id'] == assignment['class_id']]
        if choice == 'keep':
            if len(assignment['instructors']) != 1 or len(index) != 1:
                raise ValueError(f"Class {assignment['class_id']} has multiple existing instructors; correct the input or choose Reassign")
            iid, name = assignment['instructors'][0]
            if not iid:
                raise ValueError(f"Class {assignment['class_id']}: keeping an instructor requires their ID")
        else:
            iid, name = '', ''
        frame.loc[index, 'instructor_id'] = iid
        frame.loc[index, 'instructor_name'] = name
    if 'existing_assignments' in frame:
        frame['existing_assignments'] = '[]'
