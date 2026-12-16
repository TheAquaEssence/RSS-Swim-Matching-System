"""Remember only a completed local result; never promote it into teaching history."""

import json
import re
import secrets
import time
from pathlib import Path

from backend.services.result_contract import is_successful_result
from core.retention import RetentionPolicy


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
    try:
        root = Path(jobs_dir).resolve()
        value = json.loads((root / 'latest_result.json').read_text(encoding='utf-8'))['job_id']
        if not isinstance(value, str) or not re.fullmatch(r'job_[0-9a-f]{32}', value):
            return ''
        job = root / value
        if job.resolve() != job:
            return ''
        # Services select the latest job before startup retention cleanup runs.
        days = RetentionPolicy.from_environment().jobs_days
        if days == 0 or job.stat().st_mtime < time.time() - days * 86400:
            return ''
        result_path = job / 'result.json'
        for artifact in (result_path, job / 'classes_filled.csv'):
            if not artifact.is_file() or not artifact.resolve().is_relative_to(job):
                return ''
        result = json.loads(result_path.read_text(encoding='utf-8'))
        if not is_successful_result(result) or not isinstance(result.get('summary'), dict):
            return ''
        # Python's decoder accepts non-finite numbers and lone surrogates
        # that the latest-result response cannot encode as UTF-8 JSON.
        json.dumps(result, allow_nan=False, ensure_ascii=False).encode('utf-8')
        return str(job)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return ''
