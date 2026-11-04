"""Offline configuration check. Makes no network requests."""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agent_kit import settings
from agent_kit.errors import ConfigError


def _show(label, func, secret=False):
    try:
        value = func()
    except ConfigError as exc:
        print(f'{label}: not configured ({exc})')
        return
    if secret:
        print(f'{label}: configured')
    else:
        print(f'{label}: configured ({value})')


def _present(func):
    try:
        func()
    except ConfigError:
        return False
    return True


def main():
    print('Project:', settings.ROOT)
    _show('MODEL_API_KEY', settings.api_key, secret=True)
    _show('META_API_BASE_URL', settings.base_url)
    for key in settings.MODEL_KEYS:
        role = key[:-len('_MODEL')].lower()
        _show(key, lambda role=role: settings.model(role))
    _show('API_CONNECT_TIMEOUT', settings.connect_timeout)
    _show('API_READ_TIMEOUT', settings.read_timeout)
    _show('MAX_API_RETRIES', settings.max_retries)
    for name, default in (('MAX_AGENT_TURNS', 30), ('MAX_RESUME_TURNS', 15),
                          ('MAX_CORRECTION_RESUBMISSIONS', 3)):
        _show(name, lambda name=name, default=default: settings.limit(name, default))
    path = os.getenv('NGSPICE_PATH', '')
    print('ngspice:', 'found' if shutil.which(path or 'ngspice') else 'not found')
    print('No request was sent. If every line above says '
          'configured/found, start the app with: python app.py')
    missing = []
    if not _present(settings.api_key):
        missing.append('MODEL_API_KEY')
    if not _present(settings.base_url):
        missing.append('META_API_BASE_URL')
    for key in settings.MODEL_KEYS:
        role = key[:-len('_MODEL')].lower()
        if not _present(lambda role=role: settings.model(role)):
            missing.append(key)
    if not shutil.which(path or 'ngspice'):
        missing.append('ngspice')
    if missing:
        print('Not ready yet: missing ' + ', '.join(missing))
    else:
        print('Ready for live analysis')


if __name__ == '__main__':
    main()
