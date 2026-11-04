"""Background worker for live agent runs.

One worker thread per app process runs agent.loop.run_agent / resume_run so
Flask requests only start a job and return at once. The worker never touches
non-live cases. The executor is injectable so tests can run jobs synchronously.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from agent import loop as agent_loop
from agent_kit import progress
from agent_kit.errors import ConfigError
from verification import service as verification_service

log = logging.getLogger(__name__)


class JobConflict(Exception):
    """A job is already running for this case (HTTP 409)."""


class _DoneFuture:
    def __init__(self, func, args, kwargs):
        try:
            self._result = func(*args, **kwargs)
            self._error = None
        except Exception as exc:  # pragma: no cover - _run_job never raises
            self._result = None
            self._error = exc

    def result(self, timeout=None):
        if self._error is not None:
            raise self._error
        return self._result


class SynchronousExecutor:
    """Runs submitted jobs inline in the calling thread. Tests only."""

    def submit(self, func, *args, **kwargs):
        return _DoneFuture(func, args, kwargs)


_EXECUTOR = ThreadPoolExecutor(max_workers=1,
                              thread_name_prefix='draw2verify-agent')
_STATE_LOCK = threading.Lock()
_IN_FLIGHT = set()


def get_executor():
    return _EXECUTOR


def set_executor(executor):
    """Swap the job executor (tests); returns the previous one."""
    global _EXECUTOR
    old = _EXECUTOR
    _EXECUTOR = executor
    return old


def is_active(case_id):
    """True while a job for this case is submitted but unfinished."""
    with _STATE_LOCK:
        return case_id in _IN_FLIGHT


def any_active():
    """True while any agent job is submitted but unfinished."""
    with _STATE_LOCK:
        return bool(_IN_FLIGHT)


def _run_job(case_id, func, *args):
    """Execute one agent run; never raises, never touches non-live cases."""
    try:
        case = progress.load(case_id)
    except Exception as exc:
        log.error('agent job for %s: cannot load case (%s: %s)',
                  case_id, type(exc).__name__, exc)
        return None
    if case.get('mode') != 'live':
        log.error('agent job refused: case %s is not live', case_id)
        return None
    try:
        return func(*args)
    except ConfigError as exc:
        log.error('agent job paused for case %s: settings problem (%s)',
                  case_id, exc)
        try:
            case = progress.load(case_id)
        except Exception as load_exc:
            log.error('agent job for %s: cannot reload case (%s: %s)',
                      case_id, type(load_exc).__name__, load_exc)
            return None
        case['status'] = 'paused'
        case['pause_reason'] = 'config'
        progress.save(case)
        return None
    except Exception as exc:
        # Type + message only; error paths never carry keys or request bodies.
        log.error('agent job failed for case %s: %s: %s',
                  case_id, type(exc).__name__, exc)
        try:
            case = progress.load(case_id)
        except Exception as load_exc:
            log.error('agent job for %s: cannot reload case (%s: %s)',
                      case_id, type(load_exc).__name__, load_exc)
            return None
        if case.get('status') == 'running':
            # Pre-conversation failures (missing task/image) never reach the
            # loop's own execution_failed save; close them here.
            case['status'] = 'execution_failed'
            progress.save(case)
        return None
    finally:
        with _STATE_LOCK:
            _IN_FLIGHT.discard(case_id)


def _submit(case_id, func, *args):
    try:
        case = progress.load(case_id)
    except FileNotFoundError:
        raise
    if case.get('mode') != 'live':
        raise ValueError('agent jobs run live cases only')
    with _STATE_LOCK:
        if case_id in _IN_FLIGHT or case.get('status') == 'running':
            raise JobConflict('an agent job is already running for this case')
        _IN_FLIGHT.add(case_id)
    try:
        return _EXECUTOR.submit(_run_job, case_id, func, *args)
    except Exception:
        with _STATE_LOCK:
            _IN_FLIGHT.discard(case_id)
        raise


def start_investigate(case_id):
    """Start a run_agent job for a live case."""
    return _submit(case_id, agent_loop.run_agent, case_id)


def start_resume(case_id, feedback=''):
    """Start a resume_run job for a live case."""
    return _submit(case_id, agent_loop.resume_run, case_id, feedback)


def start_verify(case_id):
    """Start a verify_case job for a live case."""
    return _submit(case_id, verification_service.verify_case, case_id)


def recover_interrupted():
    """Pause live cases stuck in 'running' (the process stopped mid-run).

    Called once at app start; resume works from there. Non-live cases are
    never touched. Returns the recovered case IDs.
    """
    recovered = []
    for row in progress.list_cases():
        if row.get('mode') != 'live' or row.get('status') != 'running':
            continue
        try:
            case = progress.load(row['id'])
        except (ValueError, KeyError, OSError):
            continue
        if case.get('mode') != 'live' or case.get('status') != 'running':
            continue
        case['status'] = 'paused'
        case['pause_reason'] = 'interrupted'
        progress.save(case)
        recovered.append(case['id'])
    return recovered
