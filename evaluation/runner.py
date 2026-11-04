"""Evaluation runner: seed cases through the live workflow. No scoring here.

Reads ONLY seeds/manifest.json plus the seed images and tasks. This module
never imports the scoring module and never reads the reference answers:
it freezes each run's artifacts under evaluation/results/<run_id>/
for later judging.

CLI: python -m evaluation.runner --split dev|heldout|wider [--cases D01,D04]
    [--max-cases N] [--max-tokens N] [--resume RUN_ID] [--allow-dirty]
"""
import argparse
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from agent import loop as agent_loop
from agent_kit import images, progress, settings
from agent_kit.errors import ConfigError
from agent_kit.tools.context import ToolContext, ToolError
from verification import service as verification_service

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'seeds' / 'manifest.json'
RESULTS = ROOT / 'evaluation' / 'results'
SPLITS = ('dev', 'heldout', 'wider')

FINAL_OUTCOMES = ('completed', 'clarification_requested',
                  'operational_failure', 'refused_integrity',
                  'not_run_budget')


class RunRefused(ValueError):
    """The run cannot start (frozen tree, bad selection, bad manifest)."""


class EvalConflict(Exception):
    """An evaluation run is already active (HTTP 409)."""


_ACTIVE_LOCK = threading.Lock()
_ACTIVE_RUN = None


def active_run():
    """Id of the evaluation run currently executing, or None."""
    with _ACTIVE_LOCK:
        return _ACTIVE_RUN


def _utcnow():
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path=None):
    """(dataset_version, entries) from the seed manifest. Keys never load."""
    path = Path(path) if path is not None else MANIFEST
    try:
        manifest = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise RunRefused('cannot read seed manifest: %s' % exc)
    if not isinstance(manifest, dict) \
            or not isinstance(manifest.get('cases'), list):
        raise RunRefused('seed manifest has no case list')
    entries = []
    for entry in manifest['cases']:
        if not isinstance(entry, dict) or not entry.get('id') \
                or not entry.get('task') or not entry.get('image'):
            raise RunRefused('seed manifest has a malformed case entry')
        entries.append(entry)
    base = path.parent.parent / str(
        manifest.get('path_base') or 'seeds')
    return (manifest.get('dataset_version'), entries, base)


def select_cases(entries, split, case_ids=None, max_cases=None):
    """Manifest-order entries for a split; unknown ids refuse the run."""
    if split not in SPLITS:
        raise RunRefused("split must be 'dev', 'heldout' or 'wider'")
    if max_cases is not None and (not isinstance(max_cases, int)
                                  or max_cases < 1):
        raise RunRefused('--max-cases must be a positive integer')
    wanted = None
    if case_ids is not None:
        wanted = list(case_ids)
        known = {entry['id'] for entry in entries
                 if entry.get('split') == split}
        unknown = [cid for cid in wanted if cid not in known]
        if unknown:
            raise RunRefused('unknown %s case ids: %s'
                             % (split, ', '.join(unknown)))
    picked = [entry for entry in entries
              if entry.get('split') == split
              and (wanted is None or entry['id'] in wanted)]
    if max_cases is not None:
        picked = picked[:max_cases]
    return picked


def git_state(repo=None):
    """(commit hash, tree clean) of the working tree; (None, None) if unknown."""
    repo = Path(repo) if repo is not None else ROOT
    try:
        commit = subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=str(repo), capture_output=True,
            text=True, timeout=30, check=True).stdout.strip() or None
        status = subprocess.run(
            ['git', 'status', '--porcelain'], cwd=str(repo),
            capture_output=True, text=True, timeout=30,
            check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, None
    return commit, not bool(status)


def prompt_hashes():
    """sha256 of the prompts/instructions a run is frozen against."""
    from verification import verify_claims, verify_image
    files = {
        'agent_instruction': ROOT / 'agent' / 'system_instruction.md',
        'device_models': ROOT / 'simulation' / 'models.py',
        'verifier_instruction':
            ROOT / 'verification' / 'system_instruction.md',
    }
    hashed = {}
    for name, path in files.items():
        try:
            hashed[name] = _sha256_file(path)
        except OSError:
            hashed[name] = None
    hashed['blind_reader_instructions'] = hashlib.sha256(
        verify_image.BLIND_READER_INSTRUCTIONS.encode('utf-8')).hexdigest()
    hashed['claims_judge_instructions'] = hashlib.sha256(
        verify_claims.CLAIMS_JUDGE_INSTRUCTIONS.encode('utf-8')).hexdigest()
    return hashed


def model_ids():
    """Configured model ids (None when a role is unconfigured). No secrets."""
    ids = {}
    for role in ('agent', 'reader', 'verifier', 'transcribe'):
        try:
            ids[role] = settings.model(role)
        except ConfigError:
            ids[role] = None
    return ids


def limits_snapshot():
    """Turn limits and trim settings for the run record. No secrets."""
    snapshot = {}
    for name, default in (('MAX_AGENT_TURNS', 30),
                          ('MAX_RESUME_TURNS', 15),
                          ('MAX_CORRECTION_RESUBMISSIONS', 3),
                          ('AGENT_KEEP_FULL_TURNS', 6),
                          ('AGENT_TRIM_OUTPUT_CHARS', 300)):
        try:
            snapshot[name] = settings.limit(name, default)
        except ConfigError:
            snapshot[name] = None
    try:
        snapshot['AGENT_TRIM_CONTEXT'] = settings.trim_context_enabled()
    except ConfigError:
        snapshot['AGENT_TRIM_CONTEXT'] = None
    return snapshot


def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True),
                   encoding='utf-8')
    os.replace(tmp, path)


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _new_run_id(split):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    return '%s-%s-%s' % (split, stamp, uuid.uuid4().hex[:8])


def _check_freeze(split, allow_dirty):
    """(frozen, commit, clean) or raise RunRefused for a dirty tree.

    Held-out and wider-scope runs need a clean, committable tree;
    development runs may be dirty.
    """
    commit, clean = git_state()
    if split not in ('heldout', 'wider'):
        return True, commit, clean
    if clean is False or clean is None:
        if not allow_dirty:
            raise RunRefused(
                '%s runs need a clean, committable tree; '
                'commit first or pass --allow-dirty (then the run is '
                'labelled not frozen)' % (
                    'held-out' if split == 'heldout'
                    else 'wider-scope'))
        return False, commit, clean
    return True, commit, clean


def prepare_run(split=None, case_ids=None, max_cases=None, max_tokens=None,
                allow_dirty=False, resume_id=None, manifest_path=None,
                results_dir=None):
    """Validate and open a run; writes run.json with status 'running'.

    Returns (run record dict, selected manifest entries, image base dir).
    With resume_id the stored split, case list and token limit win and the
    selection arguments are ignored.
    """
    results_dir = Path(results_dir) if results_dir is not None else RESULTS
    if max_tokens is not None and (not isinstance(max_tokens, int)
                                  or isinstance(max_tokens, bool)
                                  or max_tokens < 1):
        raise RunRefused('--max-tokens must be a positive integer')
    dataset_version, entries, base = load_manifest(manifest_path)
    if resume_id is not None:
        run_dir = results_dir / resume_id
        run = _read_json(run_dir / 'run.json')
        if run is None or not isinstance(run.get('cases'), list):
            raise RunRefused('unknown or corrupt run %r' % (resume_id,))
        selected = [entry for entry in entries
                    if entry.get('id') in set(run['cases'])]
        selected.sort(key=lambda entry: run['cases'].index(entry['id']))
        run['status'] = 'running'
        run['resumed_at'] = _utcnow()
        _atomic_write_json(run_dir / 'run.json', run)
        return run, selected, base
    if split is None:
        raise RunRefused("--split is required ('dev', 'heldout' or 'wider')")
    selected = select_cases(entries, split, case_ids, max_cases)
    frozen, commit, clean = _check_freeze(split, allow_dirty)
    run_id = _new_run_id(split)
    run = {
        'run_id': run_id, 'split': split,
        'dataset_version': dataset_version,
        'cases': [entry['id'] for entry in selected],
        'started_at': _utcnow(), 'finished_at': None,
        'resumed_at': None, 'status': 'running', 'error': None,
        'git_commit': commit, 'tree_clean': clean, 'frozen': frozen,
        'prompt_hashes': prompt_hashes(), 'model_ids': model_ids(),
        'limits': limits_snapshot(), 'token_limit': max_tokens,
        'tokens_used': 0, 'progress': {},
    }
    _atomic_write_json(results_dir / run_id / 'run.json', run)
    return run, selected, base


def _sim_ids(live_id):
    try:
        folder = ToolContext(live_id).resolve('simulations')
    except (ValueError, ToolError):
        return []
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.iterdir()):
        if path.is_dir() and (path / 'result.json').is_file():
            found.append(path.name)
    return found


def _questions_asked(live_id, case):
    """Every clarification the agent asked, oldest first (read-only)."""
    questions, seen = [], set()
    try:
        ctx = ToolContext(live_id)
    except (ValueError, ToolError):
        ctx = None
    for turn in case.get('turns') or []:
        if not isinstance(turn, dict) \
                or turn.get('tool') != 'request_clarification' \
                or not turn.get('ok') or ctx is None:
            continue
        call_id = turn.get('call_id')
        if not isinstance(call_id, str) or not call_id:
            continue
        try:
            output = json.loads(ctx.resolve(
                'calls', call_id + '.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, ToolError):
            continue
        result = output.get('result') if isinstance(output, dict) else None
        qid = result.get('question_id') if isinstance(result, dict) else None
        if isinstance(qid, str) and qid and qid not in seen:
            seen.add(qid)
            questions.append({
                'question_id': qid,
                'question': result.get('question'),
                'turn': turn.get('turn')})
    pending = case.get('pending_question')
    if isinstance(pending, dict) and isinstance(pending.get('id'), str) \
            and pending['id'] not in seen:
        questions.append({'question_id': pending['id'],
                          'question': pending.get('question'),
                          'turn': None})
    return questions


def _cited_graph_versions(live_id, report_id):
    """(original version, {alt id: version}) cited by a saved report."""
    info = {'original': None, 'alternatives': {}}
    if not isinstance(report_id, str) or not report_id:
        return info
    try:
        ctx = ToolContext(live_id)
        report = json.loads(ctx.resolve('reports', report_id + '.json')
                            .read_text(encoding='utf-8'))
    except (ValueError, ToolError, OSError):
        return info
    if not isinstance(report, dict):
        return info
    original = report.get('original')
    if isinstance(original, dict) \
            and isinstance(original.get('graph_version'), int):
        info['original'] = original['graph_version']
    for alt in report.get('alternatives') or []:
        if isinstance(alt, dict) and isinstance(alt.get('id'), str) \
                and isinstance(alt.get('graph_version'), int):
            info['alternatives'][alt['id']] = alt['graph_version']
    return info


def _copy_artifacts(live_id, case, target, versions):
    """Freeze cited graphs, reports and verification records.

    Returns the sorted graph versions actually copied.
    """
    target = Path(target)
    copied = []
    try:
        ctx = ToolContext(live_id)
    except (ValueError, ToolError):
        return copied
    for version in sorted(set(versions)):
        if not isinstance(version, int):
            continue
        try:
            raw = ctx.resolve('graphs', 'v%d.json' % version) \
                .read_bytes()
        except (OSError, ValueError, ToolError):
            continue
        folder = target / 'graphs'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ('v%d.json' % version)).write_bytes(raw)
        copied.append(version)
    for name in ('reports', 'verification'):
        try:
            folder = ctx.resolve(name)
        except (ValueError, ToolError):
            continue
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob('*.json')):
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            dest = target / name
            dest.mkdir(parents=True, exist_ok=True)
            (dest / path.name).write_bytes(raw)
    return copied


def _case_tokens(case):
    total = case.get('usage_total')
    if not isinstance(total, dict):
        return 0
    value = total.get('total_tokens')
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def _open_live_case(entry, base, run_id, split):
    """Create the live case for a seed entry (upload-identical image)."""
    image_path = Path(base) / str(entry['image'])
    try:
        raw = image_path.read_bytes()
    except OSError as exc:
        raise RunRefused('cannot read seed image %s: %s'
                         % (entry['image'], exc))
    expected = entry.get('image_sha256')
    if not isinstance(expected, str) or not expected:
        raise RunRefused('seed case %s has no image_sha256 in the manifest'
                         % entry['id'])
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected:
        raise RunRefused('seed image %s sha256 mismatch: manifest %s, '
                         'file %s' % (entry['image'], expected, actual))
    try:
        normalized = images.normalize_image(raw)
    except ValueError as exc:
        raise RunRefused('seed image %s fails upload validation: %s'
                         % (entry['image'], exc))
    case = progress.create(str(entry['task']))
    name = images.image_name(Path(str(entry['image'])).name)
    if name:
        case['image_name'] = name
    case['evaluation'] = {'run_id': run_id, 'case_id': entry['id'],
                          'split': split}
    progress.save(case)
    normalized.save(progress.directory(case['id']) / 'original.png')
    return case


def run_case(entry, base, run_dir, run_id, split, emit=None):
    """Run one seed case through the live workflow; return its record.

    The record is written to cases/<id>.json with outcome 'completed',
    'clarification_requested', 'operational_failure' or
    'refused_integrity'. Frozen artifacts land in cases/<id>_files/.
    """
    started = time.monotonic()
    record = {'case_id': entry['id'], 'split': split,
              'live_case_id': None, 'outcome': None, 'final_status': None,
              'initial_report_id': None, 'first_verification': None,
              'final_report_id': None, 'final_verification': None,
              'clarification': None, 'correction_rounds': 0,
              'graph_versions': [], 'sim_ids': [],
              'original_graph_version': None,
              'alternative_graph_versions': {},
              'usage_total': {}, 'usage_by_model': {},
              'duration_s': 0.0, 'errors': [], 'finished': False}

    def fail(stage, exc):
        record['errors'].append(
            {'stage': stage,
             'error': '%s: %s' % (type(exc).__name__, exc)})

    try:
        case = _open_live_case(entry, base, run_id, split)
    except RunRefused as exc:
        record['outcome'] = 'refused_integrity'
        fail('integrity', exc)
        return _finish_record(record, run_dir, started)
    except Exception as exc:  # noqa: BLE001 - recorded, never a pass
        fail('open_case', exc)
        record['outcome'] = 'operational_failure'
        return _finish_record(record, run_dir, started)
    live_id = case['id']
    record['live_case_id'] = live_id
    if emit is not None:
        emit('analyzing')
    # Evaluated behaviour predates the circuit check: keep it off here.
    previous_check = os.environ.get('AGENT_CIRCUIT_CHECK')
    os.environ['AGENT_CIRCUIT_CHECK'] = 'false'
    try:
        try:
            case = agent_loop.run_agent(live_id)
        except Exception as exc:  # noqa: BLE001 - recorded, never a pass
            fail('analyze', exc)
            case = _reload(live_id, case)
            record['outcome'] = 'operational_failure'
            return _finish_record(record, run_dir, started, case)
    finally:
        if previous_check is None:
            os.environ.pop('AGENT_CIRCUIT_CHECK', None)
        else:
            os.environ['AGENT_CIRCUIT_CHECK'] = previous_check
    record['initial_report_id'] = _report_id(case)
    outcome = _pipeline(live_id, case, record, fail, emit)
    case = _reload(live_id, case)
    record['outcome'] = outcome
    return _finish_record(record, run_dir, started, case)


def _reload(live_id, fallback):
    try:
        return progress.load(live_id)
    except (ValueError, KeyError, OSError):
        return fallback


def _report_id(case):
    ref = case.get('report')
    if isinstance(ref, dict) and isinstance(ref.get('id'), str):
        return ref['id']
    return None


def _verification_overall(case):
    ref = case.get('verification')
    if isinstance(ref, dict):
        return ref.get('overall')
    return None


def _pipeline(live_id, case, record, fail, emit):
    """Verify / feedback / re-verify; returns the case outcome."""
    try:
        limit = settings.limit('MAX_CORRECTION_RESUBMISSIONS', 3)
    except ConfigError:
        limit = 3
    while True:
        status = case.get('status')
        if status == 'draft_ready':
            if emit is not None:
                emit('verifying')
            try:
                case = verification_service.verify_case(live_id)
            except Exception as exc:  # noqa: BLE001 - recorded
                fail('verify', exc)
                return 'operational_failure'
            if record['first_verification'] is None:
                record['first_verification'] = _verification_overall(case)
            status = case.get('status')
            if status in ('verified', 'unsupported_confirmed'):
                return 'completed'
            if status not in ('verification_failed',
                              'verification_inconclusive'):
                fail('verify', ValueError(
                    'unexpected status after verify: %r' % (status,)))
                return 'operational_failure'
            if record['correction_rounds'] >= limit:
                return 'completed'
            if emit is not None:
                emit('feedback %d of %d'
                     % (record['correction_rounds'] + 1, limit))
            try:
                feedback = agent_loop.verification_feedback(live_id)
            except Exception as exc:  # noqa: BLE001 - recorded
                fail('feedback', exc)
                return 'operational_failure'
            case['correction_count'] = \
                (case.get('correction_count') or 0) + 1
            progress.save(case)
            record['correction_rounds'] += 1
            try:
                case = agent_loop.resume_run(live_id, feedback)
            except Exception as exc:  # noqa: BLE001 - recorded
                fail('resume', exc)
                return 'operational_failure'
            continue
        if status == 'needs_input':
            pending = case.get('pending_question')
            record['clarification'] = {
                'question_id': pending.get('id')
                if isinstance(pending, dict) else None,
                'question': pending.get('question')
                if isinstance(pending, dict) else None}
            return 'clarification_requested'
        if status in ('paused', 'execution_failed'):
            fail(status, ValueError(
                'live run stopped: %s (%s)'
                % (status, case.get('pause_reason'))))
            return 'operational_failure'
        fail('analyze', ValueError(
            'unexpected status after analyze: %r' % (status,)))
        return 'operational_failure'


def _finish_record(record, run_dir, started, case=None):
    record['duration_s'] = time.monotonic() - started
    if case is not None:
        record['final_status'] = case.get('status')
        record['final_report_id'] = _report_id(case)
        record['final_verification'] = _verification_overall(case)
        record['graph_versions'] = list(case.get('versions') or [])
        record['sim_ids'] = _sim_ids(case['id'])
        record['questions_asked'] = _questions_asked(case['id'], case)
        total = case.get('usage_total')
        record['usage_total'] = copy.deepcopy(total) \
            if isinstance(total, dict) else {}
        by_model = case.get('usage_by_model')
        record['usage_by_model'] = copy.deepcopy(by_model) \
            if isinstance(by_model, dict) else {}
        cited = {'initial': _cited_graph_versions(
                    case['id'], record.get('initial_report_id')),
                 'final': _cited_graph_versions(
                    case['id'], record.get('final_report_id'))}
        wanted = set()
        for info in cited.values():
            if isinstance(info['original'], int):
                wanted.add(info['original'])
            for version in info['alternatives'].values():
                if isinstance(version, int):
                    wanted.add(version)
        current = case.get('current_version')
        if isinstance(current, int):
            wanted.add(current)
        try:
            copied = _copy_artifacts(case['id'], case,
                                     Path(run_dir) / 'cases'
                                     / ('%s_files' % record['case_id']),
                                     sorted(wanted))
        except OSError:
            copied = []
        record['report_graphs'] = {
            'initial_report_id': record.get('initial_report_id'),
            'final_report_id': record.get('final_report_id'),
            'initial': cited['initial'], 'final': cited['final'],
            'copied_versions': copied}
        record['original_graph_version'] = cited['final']['original']
        record['alternative_graph_versions'] = dict(
            cited['final']['alternatives'])
    record['finished'] = True
    _atomic_write_json(Path(run_dir) / 'cases'
                       / ('%s.json' % record['case_id']), record)
    return record


def _finished_record(run_dir, case_id):
    record = _read_json(Path(run_dir) / 'cases' / ('%s.json' % case_id))
    if isinstance(record, dict) and record.get('finished') is True \
            and record.get('outcome') in FINAL_OUTCOMES:
        return record
    return None


def _run_stop_requested(run_dir):
    """True when run.json asks to stop before the next case (fresh read)."""
    current = _read_json(run_dir / 'run.json')
    return isinstance(current, dict) \
        and current.get('stop_requested') is True


def run_prepared(run_id, results_dir=None, manifest_path=None, emit=None):
    """Execute a prepared run (resume-aware); returns the run record.

    The token limit is enforced before each new case; finished records are
    skipped. Progress events go to emit() and into run.json.
    """
    results_dir = Path(results_dir) if results_dir is not None else RESULTS
    run_dir = results_dir / run_id
    run = _read_json(run_dir / 'run.json')
    if run is None or not isinstance(run.get('cases'), list):
        raise RunRefused('unknown or corrupt run %r' % (run_id,))
    _, entries, base = load_manifest(manifest_path)
    by_id = {entry['id']: entry for entry in entries}
    ordered = [cid for cid in run['cases'] if cid in by_id]
    missing = [cid for cid in run['cases'] if cid not in by_id]
    total = len(ordered)
    used = 0
    pending = []
    for cid in ordered:
        record = _finished_record(run_dir, cid)
        if record is not None:
            used += _record_tokens(record)
        else:
            pending.append(cid)
    for cid in missing:
        pending.append(cid)
    run['tokens_used'] = used
    limit = run.get('token_limit')

    def say(index, cid, phase):
        message = 'case %d of %d: %s %s' % (index, total, cid, phase)
        run['progress'] = {'index': index, 'total': total,
                           'case_id': cid, 'phase': phase,
                           'message': message}
        _atomic_write_json(run_dir / 'run.json', run)
        if emit is not None:
            emit({'run_id': run_id, 'index': index, 'total': total,
                  'case_id': cid, 'phase': phase, 'message': message})

    try:
        for cid in list(pending):
            index = ordered.index(cid) + 1 if cid in ordered else total
            if _run_stop_requested(run_dir):
                record = {'case_id': cid, 'split': run.get('split'),
                          'live_case_id': None, 'outcome': 'not_run_stopped',
                          'final_status': None, 'errors': [],
                          'usage_total': {}, 'usage_by_model': {},
                          'duration_s': 0.0, 'finished': True}
                _atomic_write_json(run_dir / 'cases' / ('%s.json' % cid),
                                   record)
                say(index, cid, 'not run (stopped)')
                run['stopped'] = True
                continue
            if limit is not None and used >= limit:
                record = {'case_id': cid, 'split': run.get('split'),
                          'live_case_id': None, 'outcome': 'not_run_budget',
                          'final_status': None, 'errors': [],
                          'usage_total': {}, 'usage_by_model': {},
                          'duration_s': 0.0, 'finished': True}
                _atomic_write_json(run_dir / 'cases' / ('%s.json' % cid),
                                   record)
                say(index, cid, 'not run (token limit reached)')
                continue
            if cid not in by_id:
                record = {'case_id': cid, 'split': run.get('split'),
                          'live_case_id': None,
                          'outcome': 'operational_failure',
                          'final_status': None,
                          'errors': [{'stage': 'manifest',
                                      'error': 'case id is no longer in '
                                               'the seed manifest'}],
                          'usage_total': {}, 'usage_by_model': {},
                          'duration_s': 0.0, 'finished': True}
                _atomic_write_json(run_dir / 'cases' / ('%s.json' % cid),
                                   record)
                say(index, cid, 'done (operational_failure)')
                continue
            say(index, cid, 'starting')
            record = run_case(
                by_id[cid], base, run_dir, run_id, run.get('split'),
                emit=(lambda phase, _i=index, _c=cid: say(_i, _c, phase)))
            used += _record_tokens(record)
            run['tokens_used'] = used
            say(index, cid, 'done (%s)' % record.get('outcome'))
    except Exception as exc:  # noqa: BLE001 - run marked, never half-hidden
        run['status'] = 'interrupted'
        run['error'] = '%s: %s' % (type(exc).__name__, exc)
        run['finished_at'] = _utcnow()
        _atomic_write_json(run_dir / 'run.json', run)
        raise
    run['status'] = 'stopped' if run.pop('stopped', False) else 'finished'
    run['stop_requested'] = False
    run['finished_at'] = _utcnow()
    run['progress'] = {}
    _atomic_write_json(run_dir / 'run.json', run)
    return run


def _record_tokens(record):
    total = record.get('usage_total')
    if not isinstance(total, dict):
        return 0
    value = total.get('total_tokens')
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def execute_run(run_id, results_dir=None, manifest_path=None, emit=None):
    """Run prepared work under the active-run guard (UI worker entry)."""
    global _ACTIVE_RUN
    with _ACTIVE_LOCK:
        if _ACTIVE_RUN is not None:
            raise EvalConflict('evaluation run %s is already active'
                               % _ACTIVE_RUN)
        _ACTIVE_RUN = run_id
    try:
        return run_prepared(run_id, results_dir, manifest_path, emit)
    finally:
        with _ACTIVE_LOCK:
            if _ACTIVE_RUN == run_id:
                _ACTIVE_RUN = None


def list_runs(results_dir=None):
    """Stored runs, newest first, each with its per-case rows."""
    results_dir = Path(results_dir) if results_dir is not None else RESULTS
    runs = []
    if not results_dir.is_dir():
        return runs
    for path in sorted(results_dir.iterdir()):
        run = _read_json(path / 'run.json')
        if run is None or not run.get('run_id'):
            continue
        rows = []
        for cid in run.get('cases') or []:
            record = _read_json(path / 'cases' / ('%s.json' % cid))
            if not isinstance(record, dict):
                continue
            rows.append(_case_row(record))
        run = dict(run)
        run['case_rows'] = rows
        runs.append(run)
    runs.sort(key=lambda item: item.get('started_at') or '', reverse=True)
    return runs


def _case_row(record):
    questions = record.get('questions_asked')
    return {
        'case_id': record.get('case_id'),
        'live_case_id': record.get('live_case_id'),
        'outcome': record.get('outcome'),
        'final_status': record.get('final_status'),
        'first_verification': record.get('first_verification'),
        'final_verification': record.get('final_verification'),
        'clarification_asked': bool(record.get('clarification'))
        or bool(questions),
        'correction_rounds': record.get('correction_rounds') or 0,
        'tokens': _record_tokens(record),
        'duration_s': record.get('duration_s') or 0.0,
        'errors': record.get('errors') or [],
    }


def _parse_cases(text):
    return [part.strip() for part in str(text).split(',') if part.strip()]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Run seed cases through the live Draw2Verify workflow.')
    parser.add_argument('--split', choices=SPLITS)
    parser.add_argument('--cases', default=None,
                        help='comma-separated seed case ids')
    parser.add_argument('--max-cases', type=int, default=None)
    parser.add_argument('--max-tokens', type=int, default=None)
    parser.add_argument('--resume', default=None, metavar='RUN_ID')
    parser.add_argument('--allow-dirty', action='store_true')
    args = parser.parse_args(argv)
    try:
        run, _, _ = prepare_run(
            split=args.split,
            case_ids=_parse_cases(args.cases) if args.cases else None,
            max_cases=args.max_cases, max_tokens=args.max_tokens,
            allow_dirty=args.allow_dirty, resume_id=args.resume)
    except RunRefused as exc:
        print('refused: %s' % exc, file=sys.stderr)
        return 1
    print('run %s (%s): %d case(s)%s' % (
        run['run_id'], run['split'], len(run['cases']),
        '' if run.get('frozen', True) else ' [NOT FROZEN]'))
    try:
        execute_run(run['run_id'],
                    emit=lambda event: print(event['message'], flush=True))
    except EvalConflict as exc:
        print('refused: %s' % exc, file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - already recorded in run.json
        print('interrupted: %s: %s' % (type(exc).__name__, exc),
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
