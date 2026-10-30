import os
from pathlib import Path
from dotenv import load_dotenv
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
MODEL_KEYS = ('AGENT_MODEL', 'READER_MODEL', 'VERIFIER_MODEL', 'TRANSCRIBE_MODEL')
def model(role):
    key = role.upper() + '_MODEL'
    if key not in MODEL_KEYS:
        raise ValueError('Unknown model role')
    value = os.getenv(key, '').strip()
    if not value:
        raise ValueError(f'Set {key} in .env')
    return value

def limit(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f'{name} must be positive')
    return value
