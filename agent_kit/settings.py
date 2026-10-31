"""Environment-backed configuration. Model IDs live only here and in .env."""
import os
from pathlib import Path
from dotenv import load_dotenv
from agent_kit.errors import ConfigError

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
MODEL_KEYS = ('AGENT_MODEL', 'READER_MODEL', 'VERIFIER_MODEL', 'TRANSCRIBE_MODEL')
API_KEY_VAR = 'MODEL_API_KEY'
BASE_URL_VAR = 'META_API_BASE_URL'
DEFAULT_BASE_URL = 'https://api.meta.ai/v1'
CONNECT_TIMEOUT_VAR = 'API_CONNECT_TIMEOUT'
READ_TIMEOUT_VAR = 'API_READ_TIMEOUT'
MAX_RETRIES_VAR = 'MAX_API_RETRIES'
NGSPICE_PATH_VAR = 'NGSPICE_PATH'


def model(role):
    """Return the model ID for a role. Read live so tests can override via env."""
    if not isinstance(role, str):
        raise ConfigError('Model role must be text')
    key = role.upper() + '_MODEL'
    if key not in MODEL_KEYS:
        raise ConfigError(
            f"Unknown model role '{role}' (expected agent, reader, verifier, or transcribe)")
    value = os.getenv(key, '').strip()
    if not value:
        raise ConfigError(f'Set {key} in .env')
    return value


def api_key():
    value = os.getenv(API_KEY_VAR, '').strip()
    if not value:
        raise ConfigError(f'Set {API_KEY_VAR} in .env')
    return value


def base_url():
    value = os.getenv(BASE_URL_VAR, DEFAULT_BASE_URL).strip()
    if not value:
        raise ConfigError(f'Set {BASE_URL_VAR} in .env')
    return value.rstrip('/')


def limit(name, default):
    """Positive integer setting (loop/turn limits)."""
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError(f'{name} must be an integer')
    if value < 1:
        raise ConfigError(f'{name} must be positive')
    return value


def timeout_seconds(name, default):
    """Positive timeout in seconds."""
    raw = os.getenv(name, str(default))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ConfigError(f'{name} must be a number of seconds')
    if value <= 0:
        raise ConfigError(f'{name} must be positive')
    return value


def connect_timeout():
    return timeout_seconds(CONNECT_TIMEOUT_VAR, 10)


def read_timeout():
    return timeout_seconds(READ_TIMEOUT_VAR, 180)


def ngspice_path():
    """Console ngspice binary path. Never log the returned value."""
    value = os.getenv(NGSPICE_PATH_VAR, '').strip()
    if not value:
        raise ConfigError(f'Set {NGSPICE_PATH_VAR} in .env')
    return value


def max_retries():
    """Extra attempts after the first one (0 disables retries)."""
    raw = os.getenv(MAX_RETRIES_VAR, '3')
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError(f'{MAX_RETRIES_VAR} must be an integer')
    if value < 0:
        raise ConfigError(f'{MAX_RETRIES_VAR} must be zero or positive')
    return value
