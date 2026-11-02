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
  opCmp: ser(boxOp), opSingle: ser(boxOp1), acOvl: ser(boxAc) }));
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
                     'renderEvalTotals', 'renderEvalCases', 'renderEvalScore',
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
    WORDS = ('Out of date: the circuit changed after this report',
             'Independently verified',
             'Verification failed: see issues',
             'Verification inconclusive',
             'Needs human review: correction limit reached',
             'Draft: not yet independently verified')

    def test_status_words_for_every_case_state(self):
        script = self.asset('app.js')
        for word in self.WORDS:
            self.assertIn(word, script)

    def test_no_stored_label_shown_as_status(self):
        script = self.asset('app.js')
        page = self.page()
        self.assertNotIn('draft: not independently verified', script)
        self.assertNotIn('draft: not independently verified', page)
        self.assertIn('Draft: not yet independently verified', page)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_banner_words_per_status_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function bannerText\(c\)\{[^}]*\}', script, re.M)
        self.assertIsNotNone(match)
        probe = match.group(0) + (
            '\nconst out = [bannerText({status: %s}), '
            'bannerText({status: %s}), bannerText({status: %s}), '
            'bannerText({status: %s}), bannerText({status: %s}), '
            'bannerText({status: %s, report: %s})];'
            '\nconsole.log(JSON.stringify(out));'
        ) % ("'draft_ready'", "'verified'", "'verification_failed'",
             "'verification_inconclusive'", "'needs_human_review'",
             "'draft_ready'", "{stale: true}")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['Draft: not yet independently verified',
             'Independently verified',
             'Verification failed: see issues',
             'Verification inconclusive',
             'Needs human review: correction limit reached',
             'Out of date: the circuit changed after this report'])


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
        self.assertIn('diffTags(comp, changed, differs, differsText)',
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


class ReportWordingTests(ImprovementsCase):
    HEADINGS = ('Draft report (not yet verified)',
                'Report (independently verified)',
                'Report (verification failed)',
                'Report (verification inconclusive)',
                'Report (needs human review)',
                'Report (out of date)')
    CAPTION = "Agent's summary, written before independent verification."

    def test_heading_per_status(self):
        script = self.asset('app.js')
        for word in self.HEADINGS:
            self.assertIn(word, script)
        self.assertIn("$('report-heading')", script)
        self.assertIn('id="report-heading"', self.page())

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
    def test_report_title_per_status_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function reportTitle\(c\)\{.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = match.group(0) + (
            '\nconst out = [reportTitle({status: %s}), '
            'reportTitle({status: %s}), reportTitle({status: %s}), '
            'reportTitle({status: %s}), reportTitle({status: %s}), '
            'reportTitle({status: %s, report: %s})];'
            '\nconsole.log(JSON.stringify(out));'
        ) % ("'draft_ready'", "'verified'", "'verification_failed'",
             "'verification_inconclusive'", "'needs_human_review'",
             "'draft_ready'", '{stale: true}')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), list(self.HEADINGS))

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
                       'if(ev&&!showEval)continue',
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
