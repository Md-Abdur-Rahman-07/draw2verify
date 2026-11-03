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


def _bool_env(name, default):
    raw = os.getenv(name, 'true' if default else 'false')
    text = raw.strip().lower()
    if text in ('1', 'true', 'yes', 'on'):
        return True
    if text in ('0', 'false', 'no', 'off'):
        return False
    raise ConfigError(f'{name} must be true or false')


def trim_context_enabled():
    """False re-sends the full conversation (disables trimming).

    Default false: it keeps the conversation prefix stable so the
    API's input caching works. Keep the option for uncached setups.
    """
    return _bool_env('AGENT_TRIM_CONTEXT', False)


def keep_full_turns():
    """Recent turns whose tool outputs are re-sent in full (>= 0).

    0 trims everything older than the current turn.
    """
    raw = os.getenv('AGENT_KEEP_FULL_TURNS', '6')
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError('AGENT_KEEP_FULL_TURNS must be an integer')
    if value < 0:
        raise ConfigError('AGENT_KEEP_FULL_TURNS must be zero or positive')
    return value


def trim_output_chars():
    """Summary length for trimmed tool outputs (>= 0 chars)."""
    raw = os.getenv('AGENT_TRIM_OUTPUT_CHARS', '300')
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError('AGENT_TRIM_OUTPUT_CHARS must be an integer')
    if value < 0:
        raise ConfigError('AGENT_TRIM_OUTPUT_CHARS must be zero or positive')
    return value


def use_previous_response():
    """Server-side conversation state. Only after a successful probe."""
    return _bool_env('AGENT_USE_PREVIOUS_RESPONSE', False)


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


def agent_max_output_tokens():
    """Per-turn output cap for agent model calls."""
    return limit('AGENT_MAX_OUTPUT_TOKENS', 16000)


def reader_max_output_tokens():
    """Output cap for reader-model calls (inspect_image)."""
    return limit('READER_MAX_OUTPUT_TOKENS', 8000)


def circuit_check_enabled():
    """Run the pre-analysis not-a-circuit image check (default on)."""
    return _bool_env('AGENT_CIRCUIT_CHECK', True)
