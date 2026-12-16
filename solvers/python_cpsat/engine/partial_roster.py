"""Partition incomplete fixed groups before strict solver loading.

Missing values never become fabricated ages, levels or qualifications. Complete
rows still pass through the normal strict loader and hard-constraint validator.
"""

from dataclasses import dataclass, field
from pathlib import Path

from core.roster_scope import validate_single_slot

from .data_loader import (
    DataLoader, _coerce_bool, _reject_duplicate_keys, _require_columns,
    _required_float, _required_int,
)


@dataclass
class ReviewSwimmer:
    swimmer_id: str
    name: str
    age: float | None = None
    skill_level: int | None = None
    has_special_needs: bool | None = None


@dataclass
class PartialRoster:
    paths: dict
    swimmers: list = field(default_factory=list)
    diagnostics: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)
    excluded_instructors: list = field(default_factory=list)


_INSTRUCTOR_NAMES = ("first_name", "last_name")
_TRAITS = ("primary_color_id", "secondary_color_id", "primary_style_id", "secondary_style_id")
_QUALIFICATIONS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")


def missing_instructor_fields(row):
    """Use the same completion checks for Keep and worker eligibility."""
    missing = [f for f in _INSTRUCTOR_NAMES if not str(row.get(f, "")).strip()]
    for field in _TRAITS:
        try:
            _required_int(row.get(field), field, 0, minimum=1)
        except ValueError:
            missing.append(field)
    for field in _QUALIFICATIONS:
        try:
            _coerce_bool(row.get(field), field, 0)
        except ValueError:
            missing.append(field)
    if (str(row.get("profile_source", "")).strip() not in {"", "0"}
            or str(row.get("used_default_profile", "")).strip().lower() not in {"", "0", "false", "no", "n"}):
        missing.append("profile_completion")
    return missing


def prepare_partial_roster(classes_path, swimmers_path, instructors_path, historical_path, job_dir):
    result = PartialRoster(dict(classes=classes_path, swimmers=swimmers_path,
                                instructors=instructors_path, history=historical_path))
    reader = DataLoader('')
    classes = reader._read_csv(classes_path, 'classes')
    if not {'swimmer_1_id', 'swimmer_2_id'} & set(classes.columns):
        return result
    validate_single_slot(classes.to_dict('records'))
    _require_columns(classes, {'class_id'}, 'classes')
    classes['class_id'] = classes['class_id'].str.strip()
    _reject_duplicate_keys(classes, ['class_id'], 'classes')
    swimmers = reader._read_csv(swimmers_path, 'swimmers')
    instructors = reader._read_csv(instructors_path, 'instructors')
    for frame, key, label in ((swimmers, 'swimmer_id', 'swimmers'),
                              (instructors, 'instructor_id', 'instructors')):
        _require_columns(frame, {key}, label)
        frame[key] = frame[key].str.strip()
        _reject_duplicate_keys(frame, [key], label)
        if any(not str(v).strip() for v in frame[key]):
            raise ValueError(f'{label} contains a missing {key}')
    swimmer_fields = ['first_name', 'last_name', 'age', 'skill_level', 'has_special_needs']
    _require_columns(swimmers, set(swimmer_fields), 'swimmers')
    _require_columns(instructors, {*_INSTRUCTOR_NAMES, *_TRAITS, *_QUALIFICATIONS}, 'instructors')
    by_id = {r['swimmer_id'].strip(): r for r in swimmers.to_dict('records')}
    missing = {sid: [f for f in swimmer_fields if not str(row[f]).strip()]
               for sid, row in by_id.items()}
    usable_instructors = []
    for row in instructors.to_dict('records'):
        fields = missing_instructor_fields(row)
        if fields:
            result.excluded_instructors.append({
                'instructor_id': row['instructor_id'], 'missing_fields': fields,
                'flag_codes': ['missing_required_information'],
            })
        else:
            usable_instructors.append(row['instructor_id'])

    membership = {}
    blocked = set()
    for index, row in classes.iterrows():
        cid = row['class_id']
        ids = [str(row.get(f, '')).strip() for f in ('swimmer_1_id', 'swimmer_2_id')]
        ids = [sid for sid in ids if sid]
        for sid in ids:
            if sid in membership:
                raise ValueError(f'Swimmer {sid} has repeated fixed-roster membership')
            membership[sid] = cid
        details = {sid: missing.get(sid, ['swimmer_record']) for sid in ids
                   if missing.get(sid, ['swimmer_record'])}
        if not ids:
            details = {'class': ['registered_swimmers']}
        if details:
            reason = 'Missing information: ' + '; '.join(
                f'{sid}: {", ".join(fields)}' for sid, fields in details.items())
            diagnostic = {'flag_codes': ['missing_required_information'], 'reason': reason,
                          'missing_information': details, 'class_id': cid}
            result.groups[cid] = {'ids': ids, **diagnostic}
            for sid in ids:
                blocked.add(sid)
                result.diagnostics[sid] = diagnostic
            for f in ('swimmer_1_id', 'swimmer_2_id'):
                classes.loc[index, f] = ''
        elif instructors.empty:
            # Retain membership for strict pair validation, even with no staff.
            diagnostic = {
                "class_id": cid,
                "flag_codes": ["missing_required_information"],
                "reason": "No available instructors. Select an instructor pool for this slot.",
                "missing_information": {"class": ["available_instructors"]},
            }
            result.groups[cid] = {"ids": ids, **diagnostic}
            for sid in ids:
                result.diagnostics[sid] = diagnostic
    for sid in by_id:
        if sid not in membership:
            blocked.add(sid)
            result.diagnostics[sid] = {
                'flag_codes': ['missing_required_information'],
                'reason': 'Missing information: registered class membership',
                'missing_information': {sid: ['registered_class']},
            }
    for sid in sorted(blocked):
        row = by_id.get(sid, {})
        name = ' '.join(str(row.get(f, '')).strip() for f in ('first_name', 'last_name')).strip()
        # Review-only objects are never passed into optimization or validation.
        age = str(row.get('age', '')).strip()
        level = str(row.get('skill_level', '')).strip()
        needs = str(row.get('has_special_needs', '')).strip()
        result.swimmers.append(ReviewSwimmer(
            sid, name or sid,
            _required_float(age, 'age', 0, minimum=0, maximum=100) if age else None,
            _required_int(level, 'skill_level', 0, minimum=1, maximum=12) if level else None,
            _coerce_bool(needs, 'has_special_needs', 0) if needs else None,
        ))

    swimmers = swimmers[swimmers['swimmer_id'].isin(set(membership) - blocked)].copy()
    # Explicit class membership is authoritative; do not create a second pairing
    # system from legacy pair_id fields in the filtered working input.
    if 'pair_id' in swimmers.columns:
        swimmers['pair_id'] = ''
    instructors = instructors[instructors['instructor_id'].isin(usable_instructors)]
    frames = {'classes': classes, 'swimmers': swimmers, 'instructors': instructors}
    if historical_path:
        history = reader._read_csv(historical_path, 'historical pairings')
        _require_columns(history, {'swimmer_id', 'instructor_id'}, 'historical pairings')
        frames['history'] = history[
            history['swimmer_id'].isin(swimmers['swimmer_id']) &
            history['instructor_id'].isin(instructors['instructor_id'])]
    for key, frame in frames.items():
        path = Path(job_dir) / f'{key}_eligible.csv'
        frame.to_csv(path, index=False)
        result.paths[key] = str(path)
    return result
