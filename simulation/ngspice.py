"""Run generated netlists with the configured ngspice console binary.

Execution is subprocess argv with shell=False, a 30 s timeout, stdin closed,
and captured output capped at 1 MB. Success needs return code 0, an output.raw
file, no error lines in the log, and finite parsed values; anything else is
failed/timeout/not_configured, never completed. The executable path is never
included in messages or logs (basename at most).
"""
import math
import os
import re
import subprocess
from pathlib import Path

from agent_kit import settings
from agent_kit.errors import ConfigError

TIMEOUT_S = 30
LOG_CAP_BYTES = 1024 * 1024
EXCERPT_CHARS = 1500

_ERROR_RE = re.compile(r'\b(error|fatal|singular matrix|timestep too small)\b',
                       re.IGNORECASE)


class RawParseError(ValueError):
    """The ASCII raw file is missing or unreadable."""


def probe_version():
    """Best-effort ngspice version string, or 'unknown'."""
    try:
        exe = settings.ngspice_path()
    except ConfigError:
        return 'unknown'
    try:
        proc = subprocess.run(
            [exe, '--version'], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return 'unknown'
    if proc.returncode != 0:
        return 'unknown'
    text = (proc.stdout or b'').decode('utf-8', 'replace')
    for line in text.splitlines():
        if 'ngspice' in line.lower():
            return line.strip()[:200] or 'unknown'
    return 'unknown'


def _log_excerpt(log):
    lines = [line for line in log.splitlines() if line.strip()]
    hits = [line for line in lines if _ERROR_RE.search(line)][:10]
    picked = hits if hits else lines[-15:]
    return '\n'.join(picked)[:EXCERPT_CHARS]


def parse_raw_file(path):
    """Parse an ASCII ngspice raw file into scale + named vectors.

    Returns {'scale': {'name', 'values'}, 'vectors': {name: [...]},
    'points': n}. Complex vectors become complex values. Raises
    RawParseError on any structural problem.
    """
    try:
        text = Path(path).read_text(encoding='ascii')
    except (OSError, UnicodeError) as exc:
        raise RawParseError(f'cannot read raw file: {exc}')
    header, separator, body = text.partition('\nValues:')
    if not separator:
        header, separator, body = text.partition('Values:')
        if not separator:
            raise RawParseError('raw file has no Values section')
    nvars = npoints = None
    complex_mode = False
    names = []
    in_variables = False
    for line in header.splitlines():
        stripped = line.strip()
        low = stripped.lower()
        if low.startswith('flags:'):
            complex_mode = 'complex' in low
        elif low.startswith('no. variables:'):
            nvars = _parse_int(stripped.split(':', 1)[1])
        elif low.startswith('no. points:'):
            npoints = _parse_int(stripped.split(':', 1)[1])
        elif low.startswith('variables:'):
            in_variables = True
        elif in_variables and stripped:
            bits = stripped.split()
            if len(bits) >= 2 and bits[0].isdigit():
                names.append(bits[1])
    if nvars is None or npoints is None or len(names) < nvars:
        raise RawParseError('raw file header is incomplete')
    names = names[:nvars]
    expected = 2 * nvars * npoints if complex_mode else nvars * npoints
    values = []
    expected_point = 0
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        tokens = stripped.split()
        if tokens[0].isdigit():
            # Index lines may start with whitespace; ngspice always prints
            # values in %e float form, so a bare-integer token is an index.
            if int(tokens[0]) != expected_point:
                raise RawParseError('raw file point indices out of order')
            expected_point += 1
            tokens = tokens[1:]
        for token in tokens:
            # Complex pairs print comma-separated without spaces.
            for part in token.split(','):
                try:
                    values.append(float(part))
                except ValueError:
                    raise RawParseError(
                        f'raw file value is not numeric: {token!r}')
    if expected_point != npoints or len(values) != expected:
        raise RawParseError('raw file values do not match the header counts')
    if complex_mode:
        grouped = [complex(values[i], values[i + 1])
                   for i in range(0, len(values), 2)]
    else:
        grouped = list(values)
    columns = []
    for var in range(nvars):
        columns.append([grouped[point * nvars + var] for point in range(npoints)])
    return {'scale': {'name': names[0], 'values': columns[0]},
            'vectors': dict(zip(names[1:], columns[1:])),
            'points': npoints}


def _parse_int(text):
    try:
        return int(text.strip().split()[0])
    except (ValueError, IndexError):
        return None


def _finite(values):
    for value in values:
        if isinstance(value, complex):
            if not (math.isfinite(value.real) and math.isfinite(value.imag)):
                return False
        elif not isinstance(value, float) or not math.isfinite(value):
            return False
    return True


def find_vector(vectors, *candidates):
    """Case-insensitive vector lookup; returns (name, values) or (None, None)."""
    lowered = {name.lower(): (name, values) for name, values in vectors.items()}
    for candidate in candidates:
        hit = lowered.get(candidate.lower())
        if hit is not None:
            return hit
    return None, None


def run(netlist_text, workdir):
    """Write netlist.cir, run ngspice, save log/raw, return the parsed result."""
    folder = Path(workdir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'netlist.cir').write_text(netlist_text, encoding='ascii')
    try:
        exe = settings.ngspice_path()
    except ConfigError:
        return {'status': 'not_configured',
                'reason': 'ngspice is not configured',
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': ''}
    child_env = dict(os.environ)
    child_env['TMP'] = child_env['TEMP'] = child_env['TMPDIR'] = str(folder)
    try:
        proc = subprocess.run(
            [exe, '-b', 'netlist.cir'], cwd=folder, shell=False,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT_S,
            env=child_env)
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        proc = exc
        timed_out = True
    except OSError:
        log = f'ngspice executable failed to start: {os.path.basename(exe)}'
        (folder / 'ngspice.log').write_text(log + '\n', encoding='utf-8')
        return {'status': 'failed', 'reason': log,
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': log}
    stdout = proc.stdout or b''
    stderr = proc.stderr or b''
    log = (stdout + b'\n' + stderr).decode('utf-8', 'replace')[:LOG_CAP_BYTES]
    (folder / 'ngspice.log').write_text(log, encoding='utf-8')
    excerpt = _log_excerpt(log)
    if timed_out:
        return {'status': 'timeout', 'reason': 'ngspice run timed out',
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': excerpt}
    if proc.returncode != 0:
        return {'status': 'failed',
                'reason': f'ngspice exited with code {proc.returncode}',
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': excerpt}
    if _ERROR_RE.search(log):
        return {'status': 'failed', 'reason': 'ngspice log reports an error',
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': excerpt}
    raw_path = folder / 'output.raw'
    if not raw_path.is_file():
        return {'status': 'failed', 'reason': 'ngspice produced no output.raw',
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': excerpt}
    try:
        parsed = parse_raw_file(raw_path)
    except RawParseError as exc:
        return {'status': 'failed', 'reason': str(exc),
                'vectors': {}, 'scale': {'name': None, 'values': []},
                'points': 0, 'log_excerpt': excerpt}
    for values in list(parsed['vectors'].values()) + [parsed['scale']['values']]:
        if not _finite(values):
            return {'status': 'failed', 'reason': 'non-finite values in output',
                    'vectors': {}, 'scale': {'name': None, 'values': []},
                    'points': 0, 'log_excerpt': excerpt}
    return {'status': 'completed', 'reason': None,
            'vectors': parsed['vectors'], 'scale': parsed['scale'],
            'points': parsed['points'], 'log_excerpt': excerpt}
