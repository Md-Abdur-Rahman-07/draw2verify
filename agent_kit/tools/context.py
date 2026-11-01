"""Case-scoped tool context, model-facing errors, and the audit event log.

ToolContext resolves paths only inside runtime/runs/<case_id>/; anything
escaping the case folder is rejected, so reference answers and scoring data
outside the case can never be reached through it. Tool calls are recorded in an append-only
events.jsonl (past lines are never rewritten).
"""
import copy
import hashlib
import json
import os
from pathlib import Path

from agent_kit import progress

_SUMMARY_LIMIT = 1000


class ToolError(Exception):
    """An expected, model-facing tool failure (bad arguments, invalid graph).

    Not a crash and never a verdict: the agent loop reports code/message back
    to the model so it can fix its next call.
    """

    def __init__(self, code, message):
        super().__init__(f'{code}: {message}')
        self.code = code
        self.message = message


def _summarize(value):
    if value is None:
        return None
    try:
        text = json.dumps(value, sort_keys=True, default=str)
    except (TypeError, ValueError):
        text = repr(value)
    if len(text) > _SUMMARY_LIMIT:
        return text[:_SUMMARY_LIMIT] + '...[truncated]'
    return text


def _evidence_index(evidence_dir):
    best = 0
    if not evidence_dir.is_dir():
        return 1
    for path in evidence_dir.glob('E*.json'):
        try:
            number = int(path.stem[1:])
        except ValueError:
            continue
        best = max(best, number)
    return best + 1


def write_evidence(case_dir, *, kind, source_image, region, observation,
                   confidence, uncertainty, extra=None):
    """Save one immutable evidence/E<n>.json; return (evidence_id, sha256).

    The hash covers the exact bytes written. Existing files are never
    overwritten: an occupied number is skipped.
    """
    evidence_dir = Path(case_dir) / 'evidence'
    evidence_dir.mkdir(parents=True, exist_ok=True)
    number = _evidence_index(evidence_dir)
    while True:
        record = {
            'id': f'E{number}',
            'kind': kind,
            'source_image': source_image,
            'region': copy.deepcopy(region),
            'observation': observation,
            'confidence': confidence,
            'uncertainty': uncertainty,
            'created_at': progress.now(),
        }
        if extra:
            record.update(copy.deepcopy(extra))
        blob = (json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False)
                + '\n').encode('utf-8')
        try:
            with open(evidence_dir / f'E{number}.json', 'xb') as handle:
                handle.write(blob)
        except FileExistsError:
            number += 1
            continue
        return f'E{number}', hashlib.sha256(blob).hexdigest()


class ToolContext:
    """Case-scoped paths and persistence for one tool call."""

    def __init__(self, case_id):
        self.case_id = case_id
        self.case_dir = Path(os.path.abspath(progress.directory(case_id)))

    def resolve(self, *parts):
        """Resolve parts under the case folder; reject escapes and bad types."""
        for part in parts:
            if not isinstance(part, str):
                raise ToolError('invalid_path', 'Path parts must be text')
        base = os.path.normcase(str(self.case_dir))
        raw = os.path.abspath(os.path.join(str(self.case_dir), *parts))
        candidate = os.path.normcase(raw)
        if candidate != base and not candidate.startswith(base + os.sep):
            raise ToolError('path_escape', 'Path escapes the case folder')
        return Path(raw)

    def load_case(self):
        return progress.load(self.case_id)

    def save_case(self, case):
        return progress.save(case)

    def evidence_ids(self):
        """IDs of stored evidence files (E1, E2, ...) in numeric order."""
        evidence_dir = self.case_dir / 'evidence'
        if not evidence_dir.is_dir():
            return []
        numbered = []
        for path in evidence_dir.glob('E*.json'):
            try:
                numbered.append(int(path.stem[1:]))
            except ValueError:
                continue
        return [f'E{number}' for number in sorted(numbered)]

    def log_event(self, *, tool, call_id, arguments, result, ok=True):
        """Append one line to events.jsonl. Past lines are never rewritten."""
        entry = {
            'timestamp': progress.now(),
            'tool': tool,
            'call_id': call_id,
            'arguments': _summarize(arguments),
            'result': _summarize(result),
            'ok': bool(ok),
        }
        path = self.resolve('events.jsonl')
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(entry, sort_keys=True) + '\n')
        return entry
