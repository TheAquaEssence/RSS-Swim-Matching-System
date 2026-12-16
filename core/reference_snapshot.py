"""Freeze the selected reference inputs for matching and later explanation."""

import hashlib
import json
from pathlib import Path


REFERENCE_KEYS = ('personality_colors', 'instructor_styles', 'swimmer_types',
                  'swimmer_type_color_rankings', 'swimmer_type_style_rankings')


def snapshot_references(reference, app_root, default_dir, job_dir):
    target = Path(job_dir) / 'reference_inputs'
    target.mkdir(exist_ok=True)
    manifest = {}
    for key in REFERENCE_KEYS:
        selected = reference.get(key)
        source = (Path(app_root) / selected).resolve() if selected else Path(default_dir) / f'{key}.csv'
        content = source.read_bytes()  # Explicit invalid selections must fail, never fall back.
        destination = target / f'{key}.csv'
        destination.write_bytes(content)
        manifest[key] = {'source': str(source), 'snapshot': destination.name,
                         'sha256': hashlib.sha256(content).hexdigest()}
    (target / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return str(target)
