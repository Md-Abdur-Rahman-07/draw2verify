"""Blind second image reading compared with the reported original graph.

The model receives only the case image and fixed neutral instructions: never
the task, report, graphs, evidence, checklist or feedback.
"""
import hashlib
import json
import re

from agent_kit import client, settings
from agent_kit.errors import (
    ConfigError,
    ModelResponseError,
    ModelServiceError,
)
from agent_kit.tools.context import ToolError
from verification import graph_compare
from verification.common import Issues, load_json, sha256_of

CHECK_ID = 'image'

_UNSUPPORTED_TYPE_WORDS = ('transistor', 'mosfet', 'jfet', 'fet',
                           'bjt', 'npn', 'pnp', 'opamp',
                           'comparator', 'microcontroller', 'mcu',
                           'transformer', 'relay', 'logicgate',
                           'gate', 'ic', 'chip', 'timer', '555')


def _unsupported_parts(reading):
    """Labels of blind-reading entries naming an unsupported part."""
    found = []
    for entry in reading.get('components') or []:
        if not isinstance(entry, dict):
            continue
        text = re.sub(r'[^a-z0-9]', '',
                      str(entry.get('type') or '').lower())
        if not text:
            continue
        if any(word in text for word in _UNSUPPORTED_TYPE_WORDS):
            label = entry.get('id')
            if not isinstance(label, str):
                label = entry.get('type')
            found.append('%s (%s)' % (label, entry.get('type')))
    return found


def _unsupported_image_result(issues, notes, model_call, reading):
    """Image verdict for a report that declines as unsupported."""
    seen = _unsupported_parts(reading)
    if seen:
        notes = list(notes) + [
            'unsupported part seen: ' + ', '.join(sorted(seen)),
            'Blind reading agrees the circuit is out of scope '
            '(agreement, not proof).']
        return {'check_id': CHECK_ID, 'status': 'pass',
                'issues': issues.items, 'notes': notes,
                'model_call': model_call}
    issues.add('error', CHECK_ID,
               'Blind reading shows no unsupported part; the '
               '"unsupported" claim may be wrong.', (),
               'Inspect the image: if a supported circuit is drawn, '
               'analyse it; if an unsupported part is drawn, record '
               'evidence of it.')
    return {'check_id': CHECK_ID, 'status': 'fail',
            'issues': issues.items, 'notes': list(notes),
            'model_call': model_call}

BLIND_READER_INSTRUCTIONS = (
    'Read the drawn circuit in this image. Report every drawn component, '
    'its label, value and unit, and which terminals are joined by wire. A '
    'junction dot joins wires; a crossing without a dot does not. Do not '
    'add a power source unless a source symbol is drawn; record supply '
    'labels such as "+12 V" as node labels instead. Use null for unreadable '
    'values or unclear connections and explain each in uncertainties. Do '
    'not calculate or judge the circuit. For diode/led, nodes[0] is the '
    'anode and nodes[1] is the cathode. Return ONLY one JSON object: '
    '{"components": [{"id", "type", "value", "unit", "nodes": [a, b]}], '
    '"nodes": [{"id", "labels": [...]}], "ground_node": id or null, '
    '"uncertainties": [text]}.'
)


def _parse_reading(text):
    body = text.strip() if isinstance(text, str) else ''
    if body.startswith('```'):
        if not body.startswith('```json') or not body.endswith('```'):
            return None
        body = body[len('```json'):-len('```')]
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get('components'), list):
        return None
    if not isinstance(data.get('nodes'), list):
        return None
    return data


def _cache_path(ctx):
    return ctx.resolve('verification', 'blind_reading.json')


def _read_cache(ctx, image_sha, model, instructions_sha):
    path = _cache_path(ctx)
    if not path.is_file():
        return None
    data, error = load_json(path)
    if error is not None or not isinstance(data, dict):
        return None
    if data.get('image_sha256') != image_sha:
        return None
    if data.get('model') != model:
        return None
    if data.get('instructions_sha256') != instructions_sha:
        return None
    reading = data.get('reading')
    if not isinstance(reading, dict) or not isinstance(
            reading.get('components'), list):
        return None
    return data


def _write_cache(ctx, image_sha, model, instructions_sha, reading, response):
    path = _cache_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps({
        'image_sha256': image_sha,
        'model': model,
        'instructions_sha256': instructions_sha,
        'reading': reading,
        'usage': response.usage,
        'request_id': response.request_id,
        'duration_s': response.duration_s,
    }, indent=2, sort_keys=True)
    path.write_text(blob, encoding='utf-8')


def _user_answered(ctx, graph):
    found = set()
    graph_ids = {entry.get('id')
                 for entry in graph.get('components') or []
                 if isinstance(entry, dict)}
    for entry in graph.get('components') or []:
        if not isinstance(entry, dict):
            continue
        cid = entry.get('id')
        for eid in entry.get('evidence_ids') or []:
            if not isinstance(eid, str):
                continue
            try:
                data, error = load_json(
                    ctx.resolve('evidence', f'{eid}.json'))
            except ToolError:
                continue
            if (error is None and isinstance(data, dict)
                    and data.get('kind') == 'user_answer'):
                found.add(cid)
    evidence_dir = ctx.case_dir / 'evidence'
    if evidence_dir.is_dir():
        for path in sorted(evidence_dir.glob('*.json')):
            data, error = load_json(path)
            if error is not None or not isinstance(data, dict):
                continue
            if data.get('kind') != 'user_answer':
                continue
            for cid in data.get('component_ids') or []:
                if isinstance(cid, str) and cid in graph_ids:
                    found.add(cid)
    return found


def _inconclusive(issues, message, model_call=None):
    issues.add('warning', CHECK_ID, message, (),
               'Re-run verification; the blind reading could not be used.')
    return {'check_id': CHECK_ID, 'status': 'inconclusive',
            'issues': issues.items, 'notes': [], 'model_call': model_call}


def run(ctx, report, case):
    issues = Issues(CHECK_ID)
    original = report.get('original')
    original = original if isinstance(original, dict) else {}
    version = original.get('graph_version')
    graph = None
    if isinstance(version, int):
        try:
            path = ctx.resolve('graphs', f'v{version}.json')
        except ToolError:
            path = None
        if path is not None and path.is_file():
            graph, _ = load_json(path)
    if not isinstance(graph, dict):
        return _inconclusive(
            issues, 'Blind reading cannot be compared: the reported '
                    'original graph is unavailable.')
    try:
        image_path = ctx.resolve('original.png')
    except ToolError:
        image_path = None
    if image_path is None or not image_path.is_file():
        return _inconclusive(
            issues, 'Blind reading cannot run: the case has no original.png.')
    image_sha = sha256_of(image_path)
    instructions_sha = hashlib.sha256(
        BLIND_READER_INSTRUCTIONS.encode('utf-8')).hexdigest()
    try:
        expected_model = settings.model('verifier')
    except ConfigError:
        return _inconclusive(
            issues, 'Blind reading skipped: the verifier model is not '
                    'configured.')
    cached = _read_cache(ctx, image_sha, expected_model, instructions_sha)
    if cached is not None:
        reading = cached['reading']
        model_call = {'model': cached.get('model'),
                      'usage': cached.get('usage'),
                      'request_id': cached.get('request_id'),
                      'duration_s': cached.get('duration_s'),
                      'reused': True}
        notes = ['Blind reading reused from verification/blind_reading.json.']
    else:
        try:
            try:
                response = client.respond(
                    role='verifier',
                    instructions=BLIND_READER_INSTRUCTIONS,
                    messages=[{'role': 'user', 'content': [
                        client.image_part(image_path)]}],
                    reasoning_effort='medium', max_output_tokens=4096)
            except ModelResponseError as exc:
                if 'max_output_tokens' not in str(exc):
                    raise
                response = client.respond(
                    role='verifier',
                    instructions=BLIND_READER_INSTRUCTIONS,
                    messages=[{'role': 'user', 'content': [
                        client.image_part(image_path)]}],
                    reasoning_effort='medium', max_output_tokens=8192)
        except (ConfigError, ModelServiceError, ModelResponseError,
                ValueError) as exc:
            return _inconclusive(
                issues, f'Blind reading failed ({type(exc).__name__}); '
                        'treated as inconclusive.')
        model_call = {'model': response.model, 'usage': response.usage,
                      'request_id': response.request_id,
                      'duration_s': response.duration_s, 'reused': False}
        reading = _parse_reading(response.text)
        if reading is None:
            return _inconclusive(
                issues, 'Blind reader reply was not valid JSON; treated as '
                        'inconclusive.', model_call)
        _write_cache(ctx, image_sha, response.model, instructions_sha,
                     reading, response)
        notes = []
    if report.get('analysis_status') == 'unsupported':
        return _unsupported_image_result(issues, notes, model_call,
                                         reading)
    result = graph_compare.compare(graph, reading, _user_answered(ctx, graph))
    if result['search_exceeded']:
        return _inconclusive(
            issues, 'Node mapping search exceeded its cap; treated as '
                    'inconclusive.', model_call)
    notes.extend(result['notes'])
    for diff in result['differences']:
        issues.add('error', diff['location'], diff['message'], (),
                   diff['requested_action'])
    if issues.has_errors():
        return {'check_id': CHECK_ID, 'status': 'fail',
                'issues': issues.items, 'notes': notes,
                'model_call': model_call}
    notes.append('Blind reading agrees with the reported original graph '
                 '(agreement, not proof).')
    return {'check_id': CHECK_ID, 'status': 'pass', 'issues': issues.items,
            'notes': notes, 'model_call': model_call}
