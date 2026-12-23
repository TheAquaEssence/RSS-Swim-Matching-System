"""Edit the current run through immutable source copies and stale-view checks."""

import hashlib
import json
import math
import secrets
from typing import TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.request_validation import NonBlank, read_body
from backend.services.swimmer_review import correct_field
from core.age import parse_day
from backend.services.source_readiness import preview_swimmers, readiness_directory
from solvers.python_cpsat.engine.data_loader import DataLoader, _coerce_bool


REQUIRED_FIELDS = {'swimmer_id', 'first_name', 'last_name', 'age', 'skill_level', 'has_special_needs'}
OPTIONAL_TEXT = ('special_needs_details',)
OPTIONAL_FIELDS = ('swimmer_type_id', 'dob', *OPTIONAL_TEXT)
EDITABLE = (REQUIRED_FIELDS - {'swimmer_id'}).union(OPTIONAL_FIELDS)


class SwimmerEdit(TypedDict):
    version: NonBlank
    swimmer_id: NonBlank
    changes: dict[str, str]


def create_swimmers_router(services, save_settings):
    router = APIRouter()
    state = services.state
    headers = {'Cache-Control': 'no-store'}

    def path_for(key):
        value = state.settings.get('last_selected_files', {}).get(key)
        if not value:
            raise ValueError(f'Select a {key} file first')
        return (services.paths.app_root / value).resolve()

    def load():
        path = path_for('swimmers')
        with readiness_directory(services.paths.app_data_root) as directory:
            source = preview_swimmers(path, directory)
            frame = DataLoader('')._read_csv(str(source), 'swimmers')
        if not REQUIRED_FIELDS.issubset(frame.columns):
            raise ValueError('Select a Jackrabbit student export or an internal swimmer CSV before editing')
        for field in OPTIONAL_FIELDS:
            if field not in frame:
                frame[field] = ''
        ids = frame['swimmer_id'].str.strip()
        if ids.duplicated().any() or (ids == '').any():
            raise ValueError('Swimmer IDs must be present and unique before editing')
        frame['swimmer_id'] = ids
        frame['has_special_needs'] = [
            str(int(_coerce_bool(value, 'has_special_needs', number))) if value.strip() else ''
            for number, value in enumerate(frame['has_special_needs'], start=2)
        ]
        # Bind to selected roster too, so an old view cannot update a newer run.
        context = str(path) + str(state.settings.get('last_selected_files', {}).get('classes', ''))
        version = hashlib.sha256(context.encode() + path.read_bytes()).hexdigest()
        types = DataLoader('')._read_csv(str(path_for('swimmer_types')), 'swimmer types')
        options = [{'id': r['swimmer_type_id'], 'name': r['swimmer_type_name']}
                   for r in types.to_dict('records')]
        return frame, version, options

    @router.get('/api/swimmers/current')
    def current():
        try:
            with state.settings_lock:
                frame, version, options = load()
            return JSONResponse({'ok': True, 'version': version,
                                 'swimmers': frame.drop(columns='notes', errors='ignore').to_dict('records'), 'types': options}, headers=headers)
        except (ValueError, OSError, KeyError) as exc:
            return JSONResponse({'ok': False, 'error': str(exc)}, status_code=400, headers=headers)

    @router.post('/api/swimmers/current')
    async def save(request: Request):
        body = await read_body(request, SwimmerEdit)
        try:
            changes = body['changes']
            if not changes or set(changes) - EDITABLE:
                raise ValueError('Only swimmer profile fields can be edited; IDs and groups are fixed')
            with state.generate_guard_lock:
                if state.generate_in_progress:
                    return JSONResponse({'ok': False, 'error': 'Wait for matching to finish before saving'},
                                        status_code=409, headers=headers)
                with state.settings_lock:
                    frame, version, options = load()
                    if body.get('version') != version:
                        return JSONResponse({'ok': False, 'error': 'The selected run changed. Reload the swimmer editor.'},
                                            status_code=409, headers=headers)
                    index = frame.index[frame['swimmer_id'] == body.get('swimmer_id')]
                    if len(index) != 1:
                        raise ValueError('The swimmer is not in the selected run')
                    for field, value in changes.items():
                        if '\x00' in value:
                            raise ValueError(f'{field} contains an invalid character')
                        if field != 'special_needs_details':
                            value = value.strip()
                        if len(value) > (10000 if field in OPTIONAL_TEXT else 200):
                            raise ValueError(f'{field} is too long')
                        if field == 'age' and value:
                            age = float(value)
                            if not math.isfinite(age) or not 0 <= age <= 100:
                                raise ValueError('Age must be between 0 and 100')
                        if field == 'dob' and value and parse_day(value) is None:
                            raise ValueError('Enter the date of birth as YYYY-MM-DD')
                        if field == 'skill_level' and value and (not value.isascii() or not value.isdigit() or not 1 <= int(value) <= 12):
                            raise ValueError('RSS level must be an integer from 1 to 12, or unknown')
                        if field == 'has_special_needs' and value not in ('', '0', '1'):
                            raise ValueError('Requires adapted teaching must be unknown, yes or no')
                        if field == 'swimmer_type_id' and value not in {o['id'] for o in options}:
                            raise ValueError('Select a swimmer type from the reference list')
                        row: dict[str, str] = {}
                        correct_field(row, field, value)
                        if field == 'skill_level':
                            row['rss_evidence'] = ''
                        for name, corrected in row.items():
                            if name not in frame:
                                frame[name] = ''
                            frame.loc[index[0], name] = corrected
                    # A complete new file is published by the atomic settings write.
                    # Existing source files and generated jobs remain untouched.
                    directory = services.paths.app_data_root / 'data' / 'run_edits'
                    directory.mkdir(parents=True, exist_ok=True)
                    destination = directory / f'swimmers_{secrets.token_hex(16)}.csv'
                    settings = json.loads(json.dumps(state.settings))
                    settings['last_selected_files']['swimmers'] = str(destination)
                    try:
                        # Quote embedded carriage returns as well as line feeds.
                        frame.to_csv(destination, index=False, lineterminator='\r\n')
                        save_settings(settings)
                    except Exception:
                        destination.unlink(missing_ok=True)
                        raise
                    state.settings.clear()
                    state.settings.update(settings)
            return current()
        except (ValueError, OSError, KeyError) as exc:
            return JSONResponse({'ok': False, 'error': str(exc)}, status_code=400, headers=headers)

    return router
