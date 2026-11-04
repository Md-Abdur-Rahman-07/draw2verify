"""Improvements branch: evaluation-page nesting fix, honest report status,
changed-only-on-alternative marking, op comparison table. Offline only."""
import json
import re
import shutil
import subprocess
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

from agent_kit import progress
from agent_kit.tools.context import ToolContext
from tests.test_loop import graph_v1
from ui.app import app

ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which('node') is not None

FUNC_RE = re.compile(r'(async\s+)?function\s+([A-Za-z_$][\w$]*)')
REGEX_KEYWORDS = {'return', 'typeof', 'case', 'in', 'of', 'new', 'delete',
                  'void', 'do', 'else', 'instanceof'}


def top_level_functions(source):
    """Names declared with `function` at brace depth 0, plus final depth.

    Strings, comments, and regex literals are skipped so braces inside
    them never count.
    """
    names = []
    depth = 0
    i, n = 0, len(source)
    prev = ''
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ''
        if ch == '/' and nxt == '/':
            end = source.find('\n', i)
            i = n if end < 0 else end + 1
            continue
        if ch == '/' and nxt == '*':
            end = source.find('*/', i + 2)
            if end < 0:
                raise ValueError('unterminated block comment')
            i = end + 2
            continue
        if ch in ('"', "'", '`'):
            i += 1
            while i < n:
                if source[i] == '\\':
                    i += 2
                    continue
                if source[i] == ch:
                    i += 1
                    break
                i += 1
            prev = ';'
            continue
        if ch == '/':
            word = ''
            j = i - 1
            while j >= 0 and (source[j].isalnum() or source[j] in '_$'):
                word = source[j] + word
                j -= 1
            if not (prev.isalnum() or prev in '_$)]}') \
                    or word in REGEX_KEYWORDS:
                i += 1
                in_class = False
                while i < n:
                    c = source[i]
                    if c == '\\':
                        i += 2
                        continue
                    if c == '[':
                        in_class = True
                    elif c == ']':
                        in_class = False
                    elif c == '/' and not in_class:
                        i += 1
                        break
                    elif c == '\n':
                        break
                    i += 1
                prev = ';'
                continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        elif depth == 0 and (ch.isalpha() or ch in '_$'):
            match = FUNC_RE.match(source, i)
            if match:
                names.append(match.group(2))
                i = match.end()
                prev = ';'
                continue
        if not ch.isspace():
            prev = ch
        i += 1
    return names, depth


HARNESS = r'''
const fs = require('fs');
function mkEl(tag) {
  return {
    tag: tag, attrs: {}, kids: [], textContent: '',
    setAttribute(k, v) { this.attrs[k] = String(v); },
    append(...ks) { for (const k of ks) this.kids.push(k); },
    appendChild(k) { this.kids.push(k); return k; },
    replaceChildren(...ks) { this.kids = ks; },
    addEventListener() {},
  };
}
global.document = {
  createElement(t) { return mkEl(t); },
  createElementNS(ns, t) { return mkEl(t); },
};
function ser(e) {
  if (!e || typeof e !== 'object' || !e.tag) return String(e);
  const attrs = Object.assign({}, e.attrs);
  if (e.className) attrs['class'] = attrs['class']
    ? attrs['class'] + ' ' + e.className : e.className;
  return { t: e.tag, a: attrs, x: e.textContent || '',
    k: e.kids.map(ser) };
}
(0, eval)(fs.readFileSync(process.argv[2], 'utf8'));
(0, eval)(fs.readFileSync(process.argv[3], 'utf8'));
function graph(r2val) {
  return { version: 1,
    nodes: [{ id: 'S', labels: [] }, { id: 'OUT', labels: ['OUT'] },
      { id: '0', labels: [] }],
    ground_node: '0',
    components: [
      { id: 'R1', type: 'resistor', value: 10, unit: 'kOhm',
        nodes: ['S', 'OUT'], evidence_ids: [], origin: 'drawn',
        model: null, notes: '' },
      { id: 'R2', type: 'resistor', value: r2val, unit: 'kOhm',
        nodes: ['OUT', '0'], evidence_ids: [], origin: 'drawn',
        model: null, notes: '' },
    ] };
}
const boxA = mkEl('div');
globalThis.Schematic.draw(boxA, graph(10),
  { differs: { ids: ['R2'], text: 'differs in A1' } });
const boxB = mkEl('div');
globalThis.Schematic.draw(boxB, graph(5), { changed: ['R2'] });
function opSim(v) {
  return { analysis: { type: 'op' }, status: 'completed',
    measurements: { 'V(OUT)': { value: v, unit: 'V' } },
    vectors: { 'V(OUT)': { unit: 'V', values: [v] } },
    scale: { name: 'Point', values: [0] } };
}
const boxT = mkEl('div');
globalThis.Schematic.draw(boxT, graph(5),
  { tags: { R1: ['✓'], R2: ['differs'] }, emphasize: ['R2'] });
const boxOp = mkEl('div');
globalThis.Plots.draw(boxOp, opSim(4.0),
  { overlay: opSim(6.0), labelA: 'Original', labelB: 'A1' });
const boxOp1 = mkEl('div');
globalThis.Plots.draw(boxOp1, opSim(4.0), {});
function acSim() {
  return { analysis: { type: 'ac' }, status: 'completed',
    measurements: { 'V(OUT)': { mag_first: 1.0 } },
    vectors: { 'V(OUT)': { magnitude: [1, 0.9, 0.1],
      phase: [0, -10, -80] } },
    scale: { name: 'Frequency', unit: 'Hz', values: [10, 100, 1000] } };
}
const boxAc = mkEl('div');
globalThis.Plots.draw(boxAc, acSim(),
  { overlay: acSim(), labelA: 'Original', labelB: 'A1' });
console.log(JSON.stringify({ schA: ser(boxA), schB: ser(boxB),
  opCmp: ser(boxOp), opSingle: ser(boxOp1), acOvl: ser(boxAc),
  schTags: ser(boxT) }));
'''


def collect_texts(node, out):
    if isinstance(node, str):
        if node.strip():
            out.append(node)
        return
    if node.get('x'):
        out.append(node['x'])
    for kid in node.get('k', []):
        collect_texts(kid, out)


def collect_classes(node, out):
    if isinstance(node, str):
        return
    out.extend(((node.get('a') or {}).get('class') or '').split())
    for kid in node.get('k', []):
        collect_classes(kid, out)


def collect_tags(node, out):
    if isinstance(node, str):
        return
    out.append(node.get('t'))
    for kid in node.get('k', []):
        collect_tags(kid, out)


class ImprovementsCase(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text


class EvalNestingTests(ImprovementsCase):
    def test_eval_functions_defined_at_top_level(self):
        names, depth = top_level_functions(self.asset('app.js'))
        self.assertEqual(depth, 0)
        for name in ('showNewView', 'loadEval', 'renderEvalRuns',
                     'renderEvalReport', 'renderEvalCases', 'renderEvalScore',
                     'startEval', 'fmtScore', 'verdictWord', 'render'):
            self.assertIn(name, names)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_node_syntax_check(self):
        for name in ('app.js', 'schematic.js', 'plots.js'):
            proc = subprocess.run(
                ['node', '--check', str(ROOT / 'ui' / 'static' / name)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, name)


class EvalPageTests(ImprovementsCase):
    def test_evaluation_markup_loads(self):
        with self.client.get('/evaluation') as response:
            self.assertEqual(response.status_code, 200)
            page = response.text
        for marker in ('id="evaluation"', 'id="eval-runs"',
                       'id="eval-case-rows"', 'id="run-evaluation"',
                       'id="eval-score"', 'id="sidebar"',
                       '/static/app.js'):
            self.assertIn(marker, page)


class ReportStatusTests(ImprovementsCase):
    WORDS = ('Out of date',
             'Independently verified',
             'Verification failed',
             'Verification inconclusive',
             'Needs human review',
             'Draft: not yet verified')

    def test_status_words_for_every_case_state(self):
        script = self.asset('app.js')
        for word in self.WORDS:
            self.assertIn(word, script)

    def test_no_stored_label_shown_as_status(self):
        script = self.asset('app.js')
        page = self.page()
        self.assertNotIn('draft: not independently verified', script)
        self.assertNotIn('draft: not independently verified', page)
        self.assertIn('Draft: not yet verified', page)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_status_words_per_status_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function reportStatus\(c\)\{.*$', script,
                          re.M)
        self.assertIsNotNone(match)
        probe = match.group(0) + (
            '\nconst out = [reportStatus({status: %s}), '
            'reportStatus({status: %s}), reportStatus({status: %s}), '
            'reportStatus({status: %s}), reportStatus({status: %s}), '
            'reportStatus({status: %s, report: %s})];'
            '\nconsole.log(JSON.stringify(out));'
        ) % ("'draft_ready'", "'verified'", "'verification_failed'",
             "'verification_inconclusive'", "'needs_human_review'",
             "'draft_ready'", "{stale: true}")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            [{'text': 'Draft: not yet verified', 'tone': 'tone-warn'},
             {'text': 'Independently verified', 'tone': 'tone-ok'},
             {'text': 'Verification failed', 'tone': 'tone-bad'},
             {'text': 'Verification inconclusive', 'tone': 'tone-unsure'},
             {'text': 'Needs human review', 'tone': 'tone-bad'},
             {'text': 'Out of date', 'tone': 'tone-idle'}])


class ChangedMarkingTests(ImprovementsCase):
    def test_original_drawn_with_differs_note(self):
        script = self.asset('app.js')
        self.assertIn(
            "draw($('compare-sch-a'),gA,{differs:{ids:diff.changed,"
            "text:'differs in '+(chosen?chosen.id:'')}})", script)
        self.assertIn(
            "draw($('compare-sch-b'),gB,{changed:diff.changed})", script)

    def test_schematic_supports_differs_option(self):
        script = self.asset('schematic.js')
        self.assertIn('options.differs', script)
        self.assertIn('diffTags(comp, changed, differs, differsText, custom)',
                      script)


class OpCompareTests(ImprovementsCase):
    def test_op_compare_markers(self):
        script = self.asset('plots.js')
        for marker in ('drawOpCompare', "'Probe'", "'Change'",
                       "'plot-bars'", 'opbar-a', 'opbar-b'):
            self.assertIn(marker, script)
        self.assertIn('DC operating point comparison.',
                      self.asset('app.js'))

    def test_comparison_section_renamed(self):
        page = self.page()
        self.assertIn('Simulation comparison', page)
        self.assertNotIn('Simulation overlay', page)


@unittest.skipUnless(HAS_NODE, 'node is required')
class NodeDomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        harness = Path(tmp.name) / 'harness.js'
        harness.write_text(HARNESS, encoding='utf-8')
        proc = subprocess.run(
            ['node', str(harness), str(ROOT / 'ui' / 'static' / 'schematic.js'),
             str(ROOT / 'ui' / 'static' / 'plots.js')],
            capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise AssertionError('node harness failed: ' + proc.stderr)
        cls.out = json.loads(proc.stdout)

    def texts(self, key):
        out = []
        collect_texts(self.out[key], out)
        return out

    def classes(self, key):
        out = []
        collect_classes(self.out[key], out)
        return out

    def tags(self, key):
        out = []
        collect_tags(self.out[key], out)
        return out

    def test_changed_tag_only_on_alternative(self):
        texts_a = self.texts('schA')
        self.assertIn('differs in A1', texts_a)
        self.assertNotIn('changed', texts_a)
        texts_b = self.texts('schB')
        self.assertIn('changed', texts_b)
        self.assertNotIn('differs in A1', texts_b)

    def test_op_compare_renders_table_and_bars_without_lines(self):
        texts = self.texts('opCmp')
        for word in ('Probe', 'Original', 'A1', 'Change', 'V(OUT)', '4 V',
                     '6 V', '+2 V'):
            self.assertIn(word, texts)
        self.assertIn('table', self.tags('opCmp'))
        classes = self.classes('opCmp')
        self.assertIn('plot-bars', classes)
        self.assertIn('opbar-a', classes)
        self.assertIn('opbar-b', classes)
        self.assertIn('legend-item', classes)
        self.assertNotIn('plot-line', classes)

    def test_single_op_renders_plain_table(self):
        texts = self.texts('opSingle')
        self.assertIn('Probe', texts)
        self.assertIn('Value', texts)
        self.assertNotIn('Change', texts)

    def test_ac_overlay_keeps_line_chart(self):
        self.assertIn('plot-line', self.classes('acOvl'))

    def test_custom_tags_and_emphasis(self):
        texts = self.texts('schTags')
        self.assertIn('✓', texts)
        self.assertIn('differs', texts)
        self.assertIn('sch-emph', self.classes('schTags'))


class ReportWordingTests(ImprovementsCase):
    CAPTION = "Agent's summary, written before independent verification."

    def test_heading_has_inline_status_label(self):
        script = self.asset('app.js')
        page = self.page()
        self.assertIn('<h2>Report</h2>', page)
        self.assertIn('id="report-status"', page)
        self.assertNotIn('id="report-heading"', page)
        self.assertNotIn('id="report-banner"', page)
        self.assertNotIn('reportTitle', script)
        self.assertNotIn('bannerText', script)
        self.assertIn("$('report-status')", script)
        css = self.asset('style.css')
        for marker in ('.report-head', '#report-status',
                       'width: fit-content'):
            self.assertIn(marker, css)

    def test_overview_summary_caption(self):
        script = self.asset('app.js')
        self.assertIn('SUMMARY_NOTE', script)
        # Step 95: unsupported cases show a fixed scope line here.
        self.assertIn("$('step-analysis-report-note').textContent=!r?"
                      "'':(c.status==='unsupported_confirmed'?"
                      'SUPPORTED_SCOPE_LINE:SUMMARY_NOTE)', script)
        self.assertIn('id="step-analysis-report-note"', self.page())

    def test_summary_caption_and_unchanged_summary(self):
        script = self.asset('app.js')
        self.assertIn(self.CAPTION, script)
        self.assertIn("$('report-summary').textContent=r.summary||''",
                      script)
        self.assertIn('id="report-summary-note"', self.page())

    def test_goal_wording_mapping(self):
        script = self.asset('app.js')
        for marker in ("return 'goal met'", "return 'goal not met'",
                       "return 'no target to meet'",
                       "return 'undetermined'", "'Original (v'",
                       "'Proposal '", ' · Analysis '):
            self.assertIn(marker, script)
        self.assertNotIn('Goal — ', script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_report_status_tone_per_status_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function reportStatus\(c\)\{.*$', script,
                          re.M)
        self.assertIsNotNone(match)
        probe = match.group(0) + (
            '\nconst out = [reportStatus({status: %s}), '
            'reportStatus({status: %s}), reportStatus({status: %s}), '
            'reportStatus({status: %s}), reportStatus({status: %s}), '
            'reportStatus({status: %s, report: %s})];'
            '\nconsole.log(JSON.stringify(out.map(s => s.tone)));'
        ) % ("'draft_ready'", "'verified'", "'verification_failed'",
             "'verification_inconclusive'", "'needs_human_review'",
             "'draft_ready'", '{stale: true}')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['tone-warn', 'tone-ok', 'tone-bad', 'tone-unsure',
                          'tone-bad', 'tone-idle'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_goal_text_with_node(self):
        script = self.asset('app.js')
        words = re.search(r'^function goalWord\(s\)\{.*$', script, re.M)
        text = re.search(r'^function goalText\(r\)\{.*$', script, re.M)
        self.assertIsNotNone(words)
        self.assertIsNotNone(text)
        probe = (words.group(0) + '\n' + text.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "goalWord('met'),goalWord('not_met'),"
                 "goalWord('not_applicable'),goalWord('undetermined'),"
                 "goalText({original:{graph_version:1,goal_status:'not_met'},"
                 "alternatives:[{id:'A1',graph_version:2,goal_status:'met'}],"
                 "analysis_status:'complete'})]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['goal met', 'goal not met', 'no target to meet', 'undetermined',
             'Original (v1): goal not met · Proposal A1 (v2): goal met · '
             'Analysis complete'])


class EvalSidebarApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()

    def test_api_includes_evaluation_field(self):
        mine = progress.create('my analysis')
        other = progress.create('seed task')
        other['evaluation'] = {'run_id': 'heldout-20261102-064246-103d4017',
                               'case_id': 'E05', 'split': 'heldout'}
        progress.save(other)
        rows = {row['id']: row for row in self.client.get('/api/cases').json}
        self.assertIsNone(rows[mine['id']]['evaluation'])
        self.assertEqual(rows[other['id']]['evaluation'],
                         {'run_id': 'heldout-20261102-064246-103d4017',
                          'case_id': 'E05', 'split': 'heldout'})


class EvalSidebarUiTests(ImprovementsCase):
    def test_eval_filter_toggle_and_chip(self):
        script = self.asset('app.js')
        for marker in ("$('show-eval-cases').checked",
                       'if(ev&&!showEval&&!isEx)continue',
                       "'Eval · '",
                       "String(ev.run_id||'').slice(-8)",
                       "$('show-eval-cases').onchange"):
            self.assertIn(marker, script)
        page = self.page()
        self.assertIn('id="show-eval-cases"', page)
        self.assertIn('Show evaluation cases', page)

    def test_eval_table_rows_link_to_saved_case(self):
        self.assertIn("a.href='/?open='+row.live_case_id",
                      self.asset('app.js'))


class ActiveNavTests(ImprovementsCase):
    def test_aria_current_on_active_nav(self):
        script = self.asset('app.js')
        for marker in ('setActiveNav', "querySelectorAll('nav a')",
                       "setAttribute('aria-current','page')",
                       'location.pathname'):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('nav a[aria-current="page"]', 'font-weight: 700',
                       'text-decoration: underline'):
            self.assertIn(marker, css)
        page = self.page()
        self.assertIn('<nav>', page)
        self.assertIn('href="/evaluation"', page)


class BlindRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()

    def write(self, case_id, *parts, payload):
        path = ToolContext(case_id).case_dir.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding='utf-8')

    def reading(self, value=1000, unit='ohm', nodes=('n1', 'n0')):
        return {
            'components': [{'id': 'R1', 'type': 'resistor', 'value': value,
                            'unit': unit, 'nodes': list(nodes)}],
            'nodes': [{'id': 'n1', 'labels': []},
                      {'id': 'n0', 'labels': []}],
            'ground_node': 'n0',
            'uncertainties': ['R1 label partly smudged but readable.'],
        }

    def make_verified(self, reading_value=1000, with_user_answer=False,
                      image_status='pass', reused=False):
        case = progress.create('Explain the divider circuit')
        graph = graph_v1()
        if with_user_answer:
            graph['components'][0]['evidence_ids'] = ['E1']
            self.write(case['id'], 'evidence', 'E1.json', payload={
                'id': 'E1', 'kind': 'user_answer', 'answer': 'R1 is 1k.'})
        self.write(case['id'], 'graphs', 'v1.json', payload=graph)
        self.write(case['id'], 'reports', 'r1.json', payload={
            'id': 'r1', 'original': {'graph_version': 1}})
        self.write(case['id'], 'verification', 'v1.json', payload={
            'id': 'v1', 'report_id': 'r1', 'overall': 'passed',
            'checks': [{'check_id': 'image', 'status': image_status,
                        'issues': [], 'notes': [],
                        'model_call': {'model': 'muse-wonder-1.0',
                                       'request_id': 'req-9',
                                       'reused': reused}}]})
        self.write(case['id'], 'verification', 'blind_reading.json',
                   payload={'image_sha256': 'abc', 'model': 'muse-wonder-1.0',
                            'instructions_sha256': 'def',
                            'reading': self.reading(value=reading_value),
                            'usage': {}, 'request_id': 'req-9',
                            'duration_s': 1.0})
        return case

    def files_under(self, case_id):
        root = ToolContext(case_id).case_dir
        return {str(path.relative_to(root)) for path in root.rglob('*')
                if path.is_file()}

    def test_returns_reading_and_comparison(self):
        case = self.make_verified()
        with self.client.get('/api/cases/%s/blind-reading'
                             % case['id']) as response:
            self.assertEqual(response.status_code, 200)
            body = response.json
        self.assertTrue(body['available'])
        self.assertEqual(body['model'], 'muse-wonder-1.0')
        self.assertEqual(body['request_id'], 'req-9')
        self.assertFalse(body['reused'])
        self.assertEqual(body['compared_graph_version'], 1)
        self.assertEqual(body['image_check_status'], 'pass')
        self.assertEqual(body['reading']['components'][0]['id'], 'R1')
        self.assertEqual(body['reading']['ground_node'], 'n0')
        self.assertEqual(body['reading']['uncertainties'],
                         ['R1 label partly smudged but readable.'])
        self.assertTrue(body['comparison']['match'])
        self.assertEqual(body['comparison']['differences'], [])
        self.assertIsInstance(body['comparison']['notes'], list)
        blob = json.dumps(body)
        for banned in ('.json', 'runtime', 'verification/', 'reports/',
                       'graphs/', str(ToolContext(case['id']).case_dir)):
            self.assertNotIn(banned, blob)

    def test_recomputes_differences_read_only(self):
        case = self.make_verified(reading_value=2000, image_status='fail')
        before = self.files_under(case['id'])
        with self.client.get('/api/cases/%s/blind-reading'
                             % case['id']) as response:
            body = response.json
        self.assertFalse(body['comparison']['match'])
        kinds = {(item.get('location'), item.get('kind'))
                 for item in body['comparison']['differences']}
        self.assertIn(('R1', 'value_differs'), kinds)
        self.assertEqual(self.files_under(case['id']), before)

    def test_user_supplied_value_becomes_note(self):
        case = self.make_verified(reading_value=None, with_user_answer=True)
        with self.client.get('/api/cases/%s/blind-reading'
                             % case['id']) as response:
            body = response.json
        self.assertTrue(body['comparison']['match'])
        notes = body['comparison']['notes']
        self.assertTrue(any(note.startswith(
            'R1 value supplied by the user') for note in notes))

    def test_reused_flag(self):
        case = self.make_verified(reused=True)
        with self.client.get('/api/cases/%s/blind-reading'
                             % case['id']) as response:
            self.assertTrue(response.json['reused'])

    def test_missing_reading_is_404(self):
        case = progress.create('Explain the divider circuit')
        with self.client.get('/api/cases/%s/blind-reading'
                             % case['id']) as response:
            self.assertEqual(response.status_code, 404)
            self.assertFalse(response.json['available'])
        self.write(case['id'], 'verification', 'blind_reading.json',
                   payload={'reading': {'components': 'broken'}})
        with self.client.get('/api/cases/%s/blind-reading'
                             % case['id']) as response:
            self.assertEqual(response.status_code, 404)
            self.assertFalse(response.json['available'])


class BlindPanelTests(ImprovementsCase):
    def test_panel_markup(self):
        page = self.page()
        for marker in ('Independent blind reading (Muse Wonder)',
                       'never saw the task',
                       'id="blind-model"', 'id="blind-empty"',
                       'id="blind-cols"', 'id="blind-title-a"',
                       'id="blind-sch-a"', 'id="blind-sch-b"',
                       'id="blind-table-wrap"', 'id="blind-rows"',
                       'id="blind-uncertainties"', 'id="step-blind"',
                       "Muse Wonder's blind reading",
                       "Muse Spark's circuit",
                       'Agreement is evidence, not proof.'):
            self.assertIn(marker, page)

    def test_render_blind_markers(self):
        script = self.asset('app.js')
        for marker in ('renderBlind', 'blindGraph', '/blind-reading',
                       'Blind reading: not run yet.',
                       'components agree', "difference'+(differ.length>1",
                       "join(', ')", "'✓ agree'", 'differs: ',
                       "['differs']", 'emphasize', 'not compared',
                       'None recorded'):
            self.assertIn(marker, script)

    def test_schematic_emphasis_markers(self):
        script = self.asset('schematic.js')
        for marker in ('options.emphasize', 'options.tags', 'sch-emph',
                       'options.caption'):
            self.assertIn(marker, script)
        self.assertIn('.sch-emph', self.asset('style.css'))
        self.assertIn("Drawn from Muse Wonder's blind reading.",
                      self.asset('app.js'))

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_blind_graph_conversion_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function blindGraph\(reading\)\{.*$', script,
                          re.M)
        self.assertIsNotNone(match)
        sch = (ROOT / 'ui' / 'static' / 'schematic.js').read_text(
            encoding='utf-8')
        probe = (sch + '\n' + match.group(0) +
                 '\nconst g = blindGraph({components: ['
                 "{id:'R1',type:'resistor',value:10000,unit:'ohm',"
                 "nodes:['n1','n0']},"
                 "{id:'C1',type:'capacitor',value:null,unit:'',"
                 "nodes:['n1','n0']}],"
                 "nodes: [{id:'n1',labels:['OUT']},{id:'n0',labels:[]}],"
                 "ground_node: 'n0', uncertainties: []});"
                 '\nconsole.log(JSON.stringify({r1: g.components[0], '
                 'c1sub: Schematic.labelFor(g.components[1]).sub, '
                 'ground: g.ground_node}));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out['r1']['value'], 10000)
        self.assertEqual(out['r1']['nodes'], ['n1', 'n0'])
        self.assertEqual(out['ground'], 'n0')
        self.assertEqual(out['c1sub'], '?')


class EvalScoredTextTests(ImprovementsCase):
    def test_scored_text_logic(self):
        page = self.page()
        self.assertIn('Select a scored run to see its score summary.', page)
        self.assertNotIn('scoring comes next', page)
        script = self.asset('app.js')
        self.assertIn("sc.textContent=r.scores?'scored':'not scored'", script)


class StopButtonTests(ImprovementsCase):
    def test_stop_button_and_wording(self):
        page = self.page()
        self.assertIn('id="stop"', page)
        self.assertIn('>Stop</button>', page)
        script = self.asset('app.js')
        for marker in ("api('/api/cases/'+current.id+'/stop',{})",
                       "$('stop').hidden=!busy",
                       'Paused: stopped by you. Press Continue to resume.',
                       'Verification stopped: inconclusive.',
                       'stoppedVerification'):
            self.assertIn(marker, script)


class NotACircuitUiTests(ImprovementsCase):
    def test_not_a_circuit_words(self):
        script = self.asset('app.js')
        for marker in ("'✕ Not a circuit'",
                       "This image doesn't look like a circuit drawing: ",
                       'Please upload a circuit sketch or photo.',
                       "||s==='not_a_circuit'"):
            self.assertIn(marker, script)


class BusyUiTests(ImprovementsCase):
    def test_busy_buttons_and_label(self):
        script = self.asset('app.js')
        for marker in ('BUSY_LABELS', 'paintBusyButtons', 'lastAction',
                       'Analyzing…', 'Verifying…', 'Continuing…',
                       'setMicBusy', "s.className='spinner'"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('.spinner', '@keyframes spin', 'button.busy',
                       'border-radius: 999px'):
            self.assertIn(marker, css)


class DeleteButtonTests(ImprovementsCase):
    def test_delete_cross_and_inline_confirm(self):
        script = self.asset('app.js')
        for marker in ("del.className='history-x'", "del.textContent='×'",
                       "del.setAttribute('aria-label','Delete case')",
                       "Delete this case and all its files? This cannot be "
                       "undone."):
            self.assertIn(marker, script)
        self.assertIn('.history-x', self.asset('style.css'))


class ToneTests(ImprovementsCase):
    def test_tone_css_variables(self):
        css = self.asset('style.css')
        for marker in ('--tone-ok-bg', '--tone-ok-text', '--tone-warn-bg',
                       '--tone-warn-text', '--tone-bad-bg', '--tone-bad-text',
                       '--tone-idle-bg', '--tone-idle-text', '.chip.tone-ok',
                       '.chip.tone-warn', '.chip.tone-bad',
                       '.chip.tone-idle'):
            self.assertIn(marker, css)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function statusTone\(s\)\{.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify({'
                 "verified: statusTone('verified'),"
                 "running: statusTone('running'),"
                 "verifying: statusTone('verifying'),"
                 "draft: statusTone('draft_ready'),"
                 "answer: statusTone('needs_input'),"
                 "paused: statusTone('paused'),"
                 "failed: statusTone('verification_failed'),"
                 "review: statusTone('needs_human_review'),"
                 "circuit: statusTone('not_a_circuit'),"
                 "fresh: statusTone('new')}));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            {'verified': 'tone-ok', 'running': 'tone-warn',
             'verifying': 'tone-warn', 'draft': 'tone-warn',
             'answer': 'tone-warn', 'paused': 'tone-warn',
             'failed': 'tone-bad', 'review': 'tone-bad',
             'circuit': 'tone-bad', 'fresh': 'tone-idle'})


class EvalSidebarPageTests(ImprovementsCase):
    def test_evaluation_sidebar_hides_eval_cases(self):
        script = self.asset('app.js')
        for marker in ("location.pathname==='/evaluation'",
                       "closest('label').hidden=onEval",
                       'onEval?false'):
            self.assertIn(marker, script)


class Batch2GoalLabelTests(ImprovementsCase):
    def test_goal_css_classes(self):
        css = self.asset('style.css')
        for marker in ('.chip.goal-met', '.chip.goal-unmet',
                       '.chip.goal-idle', 'var(--tone-ok-bg)',
                       'var(--tone-bad-bg)', 'var(--tone-idle-bg)'):
            self.assertIn(marker, css)

    def test_goal_chips_used_at_every_site(self):
        script = self.asset('app.js')
        for marker in ("$('compare-goal-a').replaceChildren("
                       'goalChip(r.original.goal_status))',
                       "$('compare-goal-b').replaceChildren("
                       'goalChip(chosen.goal_status))',
                       "renderGoalLine($('report-outcome'),r)",
                       'cap.append(goalChip(d.goal))', 'goalChip('):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_goal_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function goalTone\(s\)\{.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "goalTone('met'),goalTone('not_met'),"
                 "goalTone('not_applicable'),goalTone('undetermined'),"
                 "goalTone('bogus')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['goal-met', 'goal-unmet', 'goal-idle', 'goal-idle',
                          'goal-idle'])


class Batch2UsageCardTests(ImprovementsCase):
    def test_usage_cards_markup_and_css(self):
        page = self.page()
        self.assertIn('id="step-usage-models" class="usage-cards"', page)
        css = self.asset('style.css')
        for marker in ('.usage-cards', '.usage-card',
                       '.usage-card.usage-total', 'flex-wrap: wrap'):
            self.assertIn(marker, css)

    def test_usage_cards_rendered_with_total_first(self):
        script = self.asset('app.js')
        for marker in ('renderUsageCards(', "usageCard('Total'",
                       "' usage-total'", 'usageByModel(c)'):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_usage_card_shape_with_node(self):
        script = self.asset('app.js')
        lines = []
        for name in ('fmtNum', 'fmtDur', 'usageCard'):
            match = re.search(r'^function %s\(.*$' % name, script, re.M)
            self.assertIsNotNone(match, name)
            lines.append(match.group(0))
        probe = ('\n'.join(lines) +
                 '\nglobal.document = {createElement: t => '
                 '({tag: t, className: "", textContent: "", kids: [], '
                 'append(...k) { this.kids.push(...k); }})};'
                 '\nconst card = usageCard("Total", {calls: 3, '
                 'total_tokens: 100, cached_input_tokens: 5, '
                 'duration_s: 65}, true);'
                 '\nconst lines = card.kids[1].kids.map(li => '
                 'li.kids[0].textContent + li.kids[1].textContent);'
                 '\nconsole.log(JSON.stringify([card.className, '
                 'card.kids[0].tag, card.kids[0].textContent, '
                 'card.kids[1].tag, card.kids[1].className, lines]));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['usage-card usage-total', 'strong', 'Total',
                          'ul', 'usage-lines',
                          ['Calls: 3', 'Tokens: 100', 'Cached: 5',
                           'Time: 1:05']])


class Batch2StepHeadTests(ImprovementsCase):
    def test_step_head_markup(self):
        page = self.page()
        for marker in ('<div class="step-head">'
                       '<h4>1 · Analysis</h4>',
                       '<span id="step-analysis-status"></span></div>',
                       '<div class="step-head">'
                       '<h4>2 · Verification</h4>',
                       '<span id="step-verification-overall"></span></div>',
                       '.step-head'):
            self.assertIn(marker, page + self.asset('style.css'))

    def test_overall_rendered_as_status_label(self):
        script = self.asset('app.js')
        self.assertIn("overallLabel($('step-verification-overall')",
                      script)
        self.assertIn("'chip '+overallTone(val)", script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_overall_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function overallTone\(s\)\{.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "overallTone('passed'),overallTone('failed'),"
                 "overallTone('inconclusive'),overallTone('other')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['tone-ok', 'tone-bad', 'tone-unsure', 'tone-warn'])


class Batch2BannerTests(ImprovementsCase):
    def test_status_chip_compact_css(self):
        css = self.asset('style.css')
        for marker in ('width: fit-content', '.report-head',
                       '#report-status'):
            self.assertIn(marker, css)
        self.assertNotIn('.banner', css)

    def test_status_chip_class_set_per_status(self):
        script = self.asset('app.js')
        self.assertIn("rstat.className='chip '+rs.tone", script)
        self.assertIn("rstat.textContent=rs.text", script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_status_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function reportStatus\(c\)\{.*$', script,
                          re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "reportStatus({status:'verified'}).tone,"
                 "reportStatus({status:'draft_ready'}).tone,"
                 "reportStatus({status:'verification_inconclusive'}).tone,"
                 "reportStatus({status:'verification_failed'}).tone,"
                 "reportStatus({status:'needs_human_review'}).tone]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['tone-ok', 'tone-warn', 'tone-unsure', 'tone-bad',
                          'tone-bad'])


class Batch2CompareLayoutTests(ImprovementsCase):
    def test_sim_wrap_markup(self):
        page = self.page()
        self.assertIn('<div id="compare-sim-wrap">'
                      '<h3>Simulation comparison</h3>', page)

    def test_sim_wrap_hidden_without_alternative(self):
        script = self.asset('app.js')
        self.assertIn("$('compare-sim-wrap').hidden=true;"
                      'placeSimResults(true)', script)
        self.assertIn("$('compare-sim-wrap').hidden=false;"
                      'placeSimResults(false)', script)

    def test_sim_results_move_to_side_column(self):
        script = self.asset('app.js')
        for marker in ('function placeSimResults(side)',
                       "getElementById('compare-col-results')",
                       "col.append($('plot-sim').parentElement,$('plot'))",
                       "art.append($('plot-sim').parentElement,$('plot'))"):
            self.assertIn(marker, script)


class Batch2TurnTextTests(ImprovementsCase):
    def test_step_turns_uses_turn_text(self):
        script = self.asset('app.js')
        self.assertIn('turnText(used,limit,c.correction_count||0)', script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_turn_text_wording_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function turnText\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 'turnText(17,15,1),turnText(17,15,0),turnText(10,30,0),'
                 "turnText(5,'?',0)]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['Model turns: 17 in total (limit 15 per round)',
             'Model turns: 17 in total (limit 15 per round)',
             'Model turns: 10 of 30',
             'Model turns: 5 of ?'])
