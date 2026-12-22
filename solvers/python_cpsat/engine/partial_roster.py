"""Partition incomplete fixed groups before strict solver loading.

Missing values never become fabricated ages, levels or qualifications. Complete
rows still pass through the normal strict loader and hard-constraint validator.
"""

import re
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path

from core.roster_scope import InputValidationError, validate_single_slot
from core.scoring.ranking_loader import reference_ids

from .config import DATA_VALIDATION

from .data_loader import (
    adapted_precaution,
    DataLoader, _coerce_bool, _reject_duplicate_keys, _require_columns,
    _required_float, _required_id, _required_int,
)
from .pairing_rules import pair_gaps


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
    swimmers: list = dataclass_field(default_factory=list)
    diagnostics: dict = dataclass_field(default_factory=dict)
    groups: dict = dataclass_field(default_factory=dict)
    excluded_instructors: list = dataclass_field(default_factory=list)
    # Private profile data stays separate from unassigned results and reports.
    review_rows: dict = dataclass_field(default_factory=dict, repr=False)


_INSTRUCTOR_NAMES = ("first_name", "last_name")
_TRAITS = ("primary_color_id", "secondary_color_id", "primary_style_id", "secondary_style_id")
_QUALIFICATIONS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")


def instructor_trait_ids(colors, styles):
    """Use the selected tables for preview and the frozen tables for matching."""
    reader = DataLoader("")
    result = {}
    for trait, path in (("color", colors), ("style", styles)):
        key = f"{trait}_id"
        frame = reader._read_csv(path, f"instructor {trait} reference")
        _require_columns(frame, {key}, f"instructor {trait} reference")
        result[trait] = reference_ids(frame.to_dict("records"), key)
    return result


def missing_instructor_fields(row, trait_ids):
    """Use the same completion checks for Keep and worker eligibility."""
    missing = [f for f in _INSTRUCTOR_NAMES if not str(row.get(f) or "").strip()]
    for field in _TRAITS:
        value = str(row.get(field) or "").strip()
        if value not in trait_ids[field.split("_")[1]]:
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


def validate_membership(classes):
    """Check the complete booking structure before filtering any profiles."""
    if "swimmer_1_id" not in classes:
        raise InputValidationError(
            "Missing booking membership. Supply swimmer_1_id and optional swimmer_2_id "
            "for each class_id, or import a bundle with active enrollment links."
        )
    for column in classes:
        if re.fullmatch(r"swimmer_?\d+(?:_?id)?", column.strip(), re.IGNORECASE) and column not in (
            "swimmer_1_id", "swimmer_2_id"
        ):
            raise InputValidationError(
                "Only one or two swimmers per booking are supported. "
                "Use swimmer_1_id and optional swimmer_2_id."
            )
    _require_columns(classes, {"class_id"}, "classes")
    classes["class_id"] = classes["class_id"].str.strip()
    _reject_duplicate_keys(classes, ["class_id"], "classes")
    membership = set()
    for number, row in enumerate(classes.to_dict("records"), 2):
        first = row["swimmer_1_id"].strip()
        if row.get("swimmer_2_id", "").strip() and not first:
            raise InputValidationError(f"Row {number}: swimmer_2_id requires swimmer_1_id")
        for field in ("swimmer_1_id", "swimmer_2_id"):
            if not row.get(field, "").strip():
                continue
            sid = _required_id(row[field], field, number)
            if sid in membership:
                raise InputValidationError(f"Row {number}: swimmer {sid} has repeated fixed-roster membership")
            membership.add(sid)
    return membership


def _review_swimmer(sid, row, number):
    name = " ".join(row.get(f, "").strip() for f in ("first_name", "last_name")).strip()
    age = row.get("age", "").strip()
    level = row.get("skill_level", "").strip()
    needs = row.get("has_special_needs", "").strip()
    # Do not round fractional values into an RSS level through float conversion.
    if level and not re.fullmatch(r"[0-9]+(?:\.0+)?", level):
        raise InputValidationError(f"Swimmers row {number}: skill_level must be a whole RSS level")
    return ReviewSwimmer(
        sid, name or sid,
        _required_float(age, "age", number, minimum=DATA_VALIDATION["min_age"],
                        maximum=DATA_VALIDATION["max_age"]) if age else None,
        _required_int(level, "skill_level", number, minimum=DATA_VALIDATION["min_skill_level"],
                      maximum=DATA_VALIDATION["max_skill_level"]) if level else None,
        _coerce_bool(needs, "has_special_needs", number) if needs else None,
    )


def pair_problem(cid, first, second):
    # A missing field cannot hide a known violation of another constraint.
    for gap in pair_gaps(first, second, allow_missing=True):
        label = "RSS level" if gap.field == "skill_level" else "age in years"
        return (
            f"Class {cid}: the difference in {label} between booked swimmers must be at most {gap.limit}"
        )


def _missing_information(reason, fields):
    return {
        "flag_codes": ["missing_required_information"],
        "reason_code": "missing_required_information",
        "reason": reason,
        "reason_details": {"missing_information": fields},
        "missing_information": fields,
    }


def prepare_partial_roster(classes_path, swimmers_path, instructors_path, historical_path, job_dir,
                           *, reference_paths, require_fixed_roster=False, preview=False):
    result = PartialRoster(dict(classes=classes_path, swimmers=swimmers_path,
                                instructors=instructors_path, history=historical_path))
    reader = DataLoader('')
    classes = reader._read_csv(classes_path, 'classes')
    if not require_fixed_roster and not {'swimmer_1_id', 'swimmer_2_id'} & set(classes.columns):
        return result
    validate_single_slot(classes.to_dict('records'))
    membership = validate_membership(classes)
    if not swimmers_path or not instructors_path:
        raise InputValidationError("Select the swimmer profiles and available instructors for this slot")
    swimmers = reader._read_csv(swimmers_path, 'swimmers')
    instructors = reader._read_csv(instructors_path, 'instructors')
    for frame, key, label in ((swimmers, 'swimmer_id', 'swimmers'),
                              (instructors, 'instructor_id', 'instructors')):
        _require_columns(frame, {key}, label)
        frame[key] = frame[key].str.strip()
        _reject_duplicate_keys(frame, [key], label)
        for number, value in enumerate(frame[key], 2):
            _required_id(value, key, number)
    swimmer_fields = ['first_name', 'last_name', 'age', 'skill_level', 'has_special_needs']
    _require_columns(swimmers, set(swimmer_fields), 'swimmers')
    _require_columns(instructors, {*_INSTRUCTOR_NAMES, *_TRAITS, *_QUALIFICATIONS}, 'instructors')
    by_id = {r['swimmer_id'].strip(): r for r in swimmers.to_dict('records')}
    profiles = {sid: _review_swimmer(sid, row, number)
                for number, (sid, row) in enumerate(by_id.items(), 2)}
    missing = {sid: [f for f in swimmer_fields if not str(row[f]).strip()]
               for sid, row in by_id.items()}
    for sid, fields in missing.items():
        if "has_special_needs" in fields and adapted_precaution(by_id[sid]):
            fields.remove("has_special_needs")
        if "skill_level" in fields and by_id[sid].get("level_review"):
            fields.append(by_id[sid]["level_review"])
    trait_ids = instructor_trait_ids(*reference_paths)
    usable_instructors = []
    for row in instructors.to_dict('records'):
        fields = missing_instructor_fields(row, trait_ids)
        if fields:
            result.excluded_instructors.append({
                'instructor_id': row['instructor_id'], 'missing_fields': fields,
                'flag_codes': ['missing_required_information'],
            })
        else:
            usable_instructors.append(row['instructor_id'])

    blocked = set()
    for index, row in classes.iterrows():
        cid = row['class_id']
        ids = [str(row.get(f, '')).strip() for f in ('swimmer_1_id', 'swimmer_2_id')]
        ids = [sid for sid in ids if sid]
        if len(ids) == 2 and all(sid in profiles for sid in ids):
            problem = pair_problem(cid, profiles[ids[0]], profiles[ids[1]])
        else:
            problem = None
        details = {sid: missing.get(sid, ['swimmer_record']) for sid in ids
                   if missing.get(sid, ['swimmer_record'])}
        if not ids:
            details = {'class': ['roster_review' if row.get('roster_review') else 'registered_swimmers']}
        if problem:
            details["class"] = ["pair_limits"]
        if details:
            if not preview and row.get("instructor_id", "").strip():
                raise InputValidationError("Cannot keep a held booking. Correct it or choose Reassign.")
            reason = problem or 'Missing information: ' + '; '.join(
                f'{sid}: {", ".join(fields)}' for sid, fields in details.items())
            diagnostic = {"class_id": cid, **_missing_information(reason, details)}
            if problem:
                diagnostic["reason_code"] = "pair_limits"
            result.groups[cid] = {'ids': ids, **diagnostic}
            for sid in ids:
                blocked.add(sid)
                result.diagnostics[sid] = diagnostic
            for f in ('swimmer_1_id', 'swimmer_2_id'):
                classes.loc[index, f] = ''
        elif not usable_instructors:
            # Retain membership for strict pair validation, even with no staff.
            if instructors.empty:
                reason = "No available instructors. Select an instructor pool for this slot."
                fields = {"class": ["available_instructors"]}
            else:
                reason = "No supplied instructor has a complete profile. Review the missing instructor fields."
                fields = {item["instructor_id"]: item["missing_fields"] for item in result.excluded_instructors}
            diagnostic = {"class_id": cid, **_missing_information(reason, fields)}
            result.groups[cid] = {"ids": ids, **diagnostic}
            for sid in ids:
                result.diagnostics[sid] = diagnostic
    for sid in by_id:
        if sid not in membership:
            blocked.add(sid)
            result.diagnostics[sid] = _missing_information(
                "Missing information: registered class membership", {sid: ["registered_class"]},
            )
    review_fields = ['swimmer_id', *swimmer_fields, 'swimmer_type_id', 'notes', 'special_needs_details']
    for sid in sorted(blocked):
        result.swimmers.append(profiles.get(sid) or ReviewSwimmer(sid, sid))
        if sid in by_id:
            result.review_rows[sid] = {key: by_id[sid].get(key, '') for key in review_fields}

    swimmers = swimmers[swimmers['swimmer_id'].isin(membership - blocked)].copy()
    instructors = instructors[instructors['instructor_id'].isin(usable_instructors)].copy()
    # Fixed membership replaces legacy pair_id. Keep optional fields available
    # to the profile exporter without inventing survey answers or capabilities.
    swimmers['pair_id'] = ''
    for frame, fields in ((swimmers, ('notes', 'swimmer_type_id')),
                          (instructors, ('is_team_captain', 'can_teach_NL'))):
        for field_name in fields:
            if field_name not in frame:
                frame[field_name] = ''
    frames = {'classes': classes, 'swimmers': swimmers, 'instructors': instructors}
    if historical_path:
        history = reader._read_csv(historical_path, 'historical pairings')
        _require_columns(history, {'swimmer_id', 'instructor_id'}, 'historical pairings')
        frames['history'] = history[
            history['swimmer_id'].isin(swimmers['swimmer_id']) &
            history['instructor_id'].isin(instructors['instructor_id'])]
    for key, frame in frames.items():
        path = Path(job_dir) / f'{key}_eligible.csv'
        # Quote carriage returns in free text even on platforms that use LF.
        frame.to_csv(path, index=False, lineterminator='\r\n' if key == 'swimmers' else None)
        result.paths[key] = str(path)
    return result
