"""Unattached voice transcription usage records.

Every completed transcription (upload route or realtime stream) writes
runtime/transcriptions/<uuid>.json. POST /api/cases moves the listed
records into the new case's usage books (voice calls first). Records
older than 24 h can no longer be attached; prune_stale() deletes them.
"""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from agent_kit import progress
from agent_kit.usage import cached_tokens
from agent_kit.settings import ROOT

DIR = ROOT / 'runtime' / 'transcriptions'
MAX_AGE = timedelta(hours=24)
_ID = re.compile(r'\A[0-9a-f]{32}\Z')
VOICE_PURPOSE = 'voice transcription'
_TOKEN_FIELDS = ('input_tokens', 'output_tokens', 'total_tokens')


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def save_record(*, model, mode, audio_seconds, duration_s, usage):
    """Write one record; return it. usage is a token dict or None."""
    record = {'id': uuid.uuid4().hex, 'model': model, 'mode': mode,
              'audio_seconds': audio_seconds, 'duration_s': duration_s,
              'usage': dict(usage) if isinstance(usage, dict) else None,
              'created_at': now_iso()}
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / (record['id'] + '.json')).write_text(
        json.dumps(record, indent=2, sort_keys=True), encoding='utf-8')
    return record


def _record_path(record_id):
    if not isinstance(record_id, str) or not _ID.match(record_id):
        raise ValueError('Invalid transcription id')
    return DIR / (record_id + '.json')


def load_record(record_id):
    """Read and age-check one record. Raises ValueError when unusable."""
    path = _record_path(record_id)
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ValueError(
            'Transcription record not found or already attached')
    if not isinstance(record, dict):
        raise ValueError(
            'Transcription record not found or already attached')
    try:
        created = datetime.fromisoformat(record.get('created_at') or '')
    except ValueError:
        raise ValueError(
            'Transcription record not found or already attached')
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > MAX_AGE:
        raise ValueError('Transcription record expired')
    return record


def validate_ids(ids):
    """Validate every id (format, existence, age, no duplicates)."""
    if not isinstance(ids, list):
        raise ValueError('transcription_ids must be a JSON list of ids')
    seen = set()
    for record_id in ids:
        if not isinstance(record_id, str) or record_id in seen:
            raise ValueError('Invalid transcription id')
        seen.add(record_id)
        load_record(record_id)
    return list(ids)


def _add(row, usage, duration_s, count_key='calls'):
    for field in _TOKEN_FIELDS:
        value = usage.get(field) if isinstance(usage, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            row[field] = (row[field] or 0) + value
    if isinstance(usage, dict):
        cached = cached_tokens(usage)
        row['cached_input_tokens'] = (row.get('cached_input_tokens')
                                      or 0) + cached
    row['duration_s'] = (row['duration_s'] or 0) + duration_s
    row[count_key] += 1


def attach_records(case, ids):
    """Move validated records into the case books (voice calls first)."""
    records = [load_record(record_id) for record_id in validate_ids(ids)]
    if not records:
        return []
    total = case.setdefault(
        'usage_total', {'input_tokens': None, 'output_tokens': None,
                        'total_tokens': None, 'cached_input_tokens': None,
                        'turns': 0, 'duration_s': 0.0})
    by_model = case.setdefault('usage_by_model', {})
    calls = case.setdefault('model_calls', [])
    shift = len(records)
    for m in calls:
        if isinstance(m.get('n'), int):
            m['n'] += shift
    for pos, record in enumerate(records):
        usage = record.get('usage')
        if not isinstance(usage, dict):
            usage = None
        cached = cached_tokens(usage) \
            if isinstance(usage, dict) else None
        calls.insert(pos, {'n': pos + 1,
                           'model': record.get('model') or 'unknown',
                           'purpose': VOICE_PURPOSE, 'usage': usage,
                           'cached_input_tokens': cached,
                           'duration_s': record.get('duration_s') or 0,
                           'request_id': None,
                           'created_at': record.get('created_at'),
                           'audio_seconds': record.get('audio_seconds'),
                           'transcription_id': record.get('id'),
                           'result': 'ok'})
        row = by_model.setdefault(
            record.get('model') or 'unknown',
            {'calls': 0, 'input_tokens': None, 'output_tokens': None,
             'total_tokens': None, 'cached_input_tokens': None,
             'duration_s': 0.0})
        _add(row, usage, record.get('duration_s') or 0)
        _add(total, usage, record.get('duration_s') or 0,
             count_key='turns')
    progress.save(case)
    for record in records:
        try:
            (DIR / (record['id'] + '.json')).unlink()
        except OSError:
            pass
    return [record['id'] for record in records]


def prune_stale():
    """Delete unattached records older than 24 h; return the count."""
    if not DIR.is_dir():
        return 0
    pruned = 0
    now = datetime.now(timezone.utc)
    for path in DIR.glob('*.json'):
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            created = datetime.fromisoformat(
                (record or {}).get('created_at') or '')
        except (OSError, ValueError):
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if now - created > MAX_AGE:
            try:
                path.unlink()
            except OSError:
                continue
            pruned += 1
    return pruned
