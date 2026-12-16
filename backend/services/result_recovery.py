"""Remember only a completed local result; never promote it into teaching history."""

import json
import re
import secrets
from pathlib import Path


def remember_result(job_dir):
    job = Path(job_dir)
    destination = job.parent / 'latest_result.json'
    temporary = destination.with_suffix(f'.{secrets.token_hex(8)}.tmp')
    try:
        temporary.write_text(json.dumps({'job_id': job.name}), encoding='utf-8')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def recover_result(jobs_dir):
    root = Path(jobs_dir).resolve()
    try:
        value = json.loads((root / 'latest_result.json').read_text(encoding='utf-8'))['job_id']
        if not isinstance(value, str) or not re.fullmatch(r'job_[0-9a-f]{32}', value):
            return ''
        job = (root / value).resolve()
        if not job.is_relative_to(root):
            return ''
        result = json.loads((job / 'result.json').read_text(encoding='utf-8'))
        if not isinstance(result, dict) or result.get('ok') is not True or not (job / 'classes_filled.csv').is_file():
            return ''
        if not isinstance(result.get('matches'), list) or not isinstance(result.get('summary'), dict):
            return ''
        return str(job)
    except (OSError, ValueError, KeyError, TypeError):
        return ''
