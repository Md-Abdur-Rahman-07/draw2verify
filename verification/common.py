"""Shared helpers for deterministic verification checks."""
import hashlib
import json


class Issues:
    """Collect check issues with stable per-check numbering."""

    def __init__(self, check_id):
        self.check_id = check_id
        self.items = []

    def add(self, severity, location, message, evidence=(),
            requested_action=''):
        self.items.append({
            'issue_id': f'{self.check_id}-{len(self.items) + 1:03d}',
            'check_id': self.check_id,
            'severity': severity,
            'location': location,
            'message': message,
            'evidence': list(evidence),
            'requested_action': requested_action,
        })

    def has_errors(self):
        return any(item['severity'] == 'error' for item in self.items)


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path):
    """Return (data, None), or (None, message) without raising."""
    try:
        return json.loads(path.read_text(encoding='utf-8')), None
    except OSError as exc:
        return None, f'{path.name}: cannot read ({exc.strerror or exc})'
    except ValueError as exc:
        return None, f'{path.name}: invalid JSON ({exc})'
