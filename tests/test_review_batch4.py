"""Owner review batch 4: checklist blocks, PDF badges, selection fix,
Downloads choice, verification boxes, history gating. Offline only."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from agent_kit.tools.context import ToolContext
from ui.app import app

ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which('node') is not None


class Batch4Page(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text


def write_report_fixture(case_id):
    """Minimal report (original v1 + A1 v2) so select/export paths work."""
    ctx = ToolContext(case_id)
    graph = {'version': 1, 'nodes': [{'id': 'n1', 'labels': []},
                                    {'id': 'n0', 'labels': []}],
             'ground_node': 'n0', 'components': [], 'assumptions': [],
             'uncertainties': []}
    for version in (1, 2):
        path = ctx.case_dir / 'graphs' / ('v%d.json' % version)
        path.parent.mkdir(parents=True, exist_ok=True)
        blob = dict(graph, version=version)
        path.write_text(json.dumps(blob), encoding='utf-8')
    record = {
        'id': 'r1', 'summary': 'Fixture report.',
        'analysis_status': 'complete',
        'original': {'graph_version': 1, 'goal_status': 'not_met',
                     'sim_ids': []},
        'alternatives': [{'id': 'A1', 'graph_version': 2,
                          'description': 'Change R1.',
                          'goal_status': 'met', 'sim_ids': []}],
        'findings': [{'id': 'F1', 'claim': 'Fixture claim.',
                      'kind': 'observed', 'evidence_ids': [],
                      'sim_ids': [], 'checklist_ids': []}],
        'assumptions': [], 'unresolved': [],
    }
    reports = ctx.case_dir / 'reports'
    reports.mkdir(parents=True, exist_ok=True)
    (reports / 'r1.json').write_text(json.dumps(record), encoding='utf-8')
    case = progress.load(case_id)
    case['report'] = {'id': 'r1', 'graph_version': 1}
    case['status'] = 'draft_ready'
    case['versions'] = [1, 2]
    case['current_version'] = 2
    return progress.save(case)


class SelectRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()
        self.headers = {'X-Draw2Verify': 'local-ui'}

    def test_select_returns_public_case_with_report_summary(self):
        case = progress.create('Explain the divider')
        write_report_fixture(case['id'])
        with self.client.post('/api/cases/%s/select' % case['id'],
                              headers=self.headers,
                              json={'selected': 'A1'}) as response:
            self.assertEqual(response.status_code, 200)
            body = response.json
        self.assertEqual(body['selected']['alternative_id'], 'A1')
        # render() needs the public shape: summary, job flag, history.
        self.assertIn('report_summary', body)
        self.assertEqual(body['report_summary']['id'], 'r1')
        self.assertIn('job_active', body)
        self.assertIn('verification_history', body)
        self.assertNotIn('conversation', body)

    def test_select_original_returns_public_case(self):
        case = progress.create('Explain the divider')
        write_report_fixture(case['id'])
        with self.client.post('/api/cases/%s/select' % case['id'],
                              headers=self.headers,
                              json={'selected': 'original'}) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['selected']['kind'], 'original')
            self.assertIn('report_summary', response.json)

    def test_select_without_report_is_400(self):
        case = progress.create('No report yet')
        with self.client.post('/api/cases/%s/select' % case['id'],
                              headers=self.headers,
                              json={'selected': 'original'}) as response:
            self.assertEqual(response.status_code, 400)


class ChecklistFindingsTests(Batch4Page):
    def test_checklist_is_div_blocks_findings_removed(self):
        page = self.page()
        self.assertIn('<div id="checklist">', page)
        self.assertNotIn('<ul id="checklist"', page)
        self.assertNotIn('Draft findings', page)
        self.assertNotIn('id="findings"', page)

    def test_checklist_renderer_markers(self):
        script = self.asset('app.js')
        for marker in ('renderChecklist', 'checklistStatusTone',
                       'check-item', 'renderChecklist(c)',
                       "box=$('checklist')"):
            self.assertIn(marker, script)
        self.assertNotIn('checklistText', script)
        self.assertIn('.check-item', self.asset('style.css'))

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_status_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function checklistStatusTone\(.*$', script,
                          re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "checklistStatusTone('supported'),"
                 "checklistStatusTone('open'),"
                 "checklistStatusTone('unresolved'),"
                 "checklistStatusTone('needs_user')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['tone-ok', 'tone-idle', 'tone-warn', 'tone-warn'])


class ExportWordingTests(unittest.TestCase):
    def test_verification_words(self):
        from exports import package as package_lib
        self.assertEqual(package_lib.verification_word('passed'), 'Passed')
        self.assertEqual(package_lib.verification_word('failed'), 'Failed')
        self.assertEqual(package_lib.verification_word('inconclusive'),
                         'Inconclusive')
        self.assertEqual(package_lib.verification_word('not verified'),
                         'Not verified')
        self.assertEqual(package_lib.verification_word(None), 'Not verified')
        self.assertEqual(package_lib.verification_badge('passed'),
                         'Verification: Passed')

    def test_goal_words(self):
        from exports import package as package_lib
        self.assertEqual(package_lib.goal_word('met'), 'MET')
        self.assertEqual(package_lib.goal_word('not_met'), 'NOT MET')
        self.assertEqual(package_lib.goal_word('not_applicable'),
                         'No target to meet')
        self.assertEqual(package_lib.goal_word('undetermined'),
                         'Undetermined')
        self.assertEqual(package_lib.goal_word('bogus'), 'Undetermined')
        self.assertEqual(package_lib.goal_badge('met'), 'Goal: MET')
        self.assertEqual(package_lib.goal_badge('not_met'),
                         'Goal: NOT MET')
        self.assertEqual(package_lib.goal_badge('not_applicable'),
                         'No target to meet')
        self.assertEqual(package_lib.goal_badge('undetermined'),
                         'Undetermined')

    def test_design_names(self):
        from exports import package as package_lib
        self.assertEqual(
            package_lib.design_name({'is_original': True,
                                     'graph_version': 1}),
            'Original (graph v1)')
        self.assertEqual(
            package_lib.design_name({'is_original': False, 'design': 'A1',
                                     'graph_version': 2}),
            'Proposal A1 (graph v2)')

    def test_badge_fills(self):
        from exports import schematic_pdf
        self.assertEqual(schematic_pdf._verification_fill('passed'),
                         schematic_pdf._BADGE_GREEN)
        self.assertEqual(schematic_pdf._verification_fill('failed'),
                         schematic_pdf._BADGE_RED)
        self.assertEqual(schematic_pdf._verification_fill('inconclusive'),
                         schematic_pdf._BADGE_AMBER)
        self.assertEqual(schematic_pdf._verification_fill('not verified'),
                         schematic_pdf._BADGE_AMBER)
        self.assertEqual(schematic_pdf._goal_fill('met'),
                         schematic_pdf._BADGE_GREEN)
        self.assertEqual(schematic_pdf._goal_fill('not_met'),
                         schematic_pdf._BADGE_RED)
        self.assertEqual(schematic_pdf._goal_fill('not_applicable'),
                         schematic_pdf._BADGE_GREY)
        self.assertEqual(schematic_pdf._goal_fill('undetermined'),
                         schematic_pdf._BADGE_GREY)


class PdfBadgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        from tests.test_exports import ExportCase
        self.helper = ExportCase()
        self.helper.client = app.test_client()

    def test_failed_and_inconclusive_badges(self):
        failed = self.helper.make_case(verification='failed')
        _s, data, _d, _c = self.helper.get_export(failed['id'],
                                                  'schematic.pdf')
        self.assertIn(b'Verification: Failed', data)
        self.assertNotIn(b'not_met', data)
        inconclusive = self.helper.make_case(verification='inconclusive')
        _s, data, _d, _c = self.helper.get_export(inconclusive['id'],
                                                  'schematic.pdf')
        self.assertIn(b'Verification: Inconclusive', data)

    def test_grey_goal_badges_have_no_raw_values(self):
        for raw, badge in (('not_applicable', b'No target to meet'),
                           ('undetermined', b'Undetermined')):
            case = self.helper.make_case()
            path = ToolContext(case['id']).resolve('reports', 'r1.json')
            record = json.loads(path.read_text(encoding='utf-8'))
            record['original']['goal_status'] = raw
            path.write_text(json.dumps(record), encoding='utf-8')
            _s, data, _d, _c = self.helper.get_export(case['id'],
                                                      'schematic.pdf')
            self.assertIn(badge, data)
            self.assertNotIn(raw.encode('utf-8'), data)

    def test_traceability_and_framed_note(self):
        case = self.helper.make_case()
        _s, data, _d, _c = self.helper.get_export(case['id'],
                                                  'schematic.pdf')
        for marker in (b'Traceability', b'Generated by Draw2Verify',
                       b'Prototype aid only: not a PCB layout '
                       b'and not a hardware test.'):
            self.assertIn(marker, data)


class SelectionUiTests(Batch4Page):
    def test_choice_in_downloads_not_in_compare(self):
        page = self.page()
        self.assertIn('id="step-design-choice"', page)
        self.assertIn('role="radiogroup"', page)
        self.assertIn('id="compare-with"', page)
        self.assertIn('Compare with', page)
        self.assertNotIn('Choose your design', page)
        self.assertNotIn('id="selection"', page)

    def test_choice_render_markers(self):
        script = self.asset('app.js')
        for marker in ('designChoiceOptions', 'renderDesignChoice',
                       'renderDesignChoice(c)', 'design-opt',
                       "radio.name='design-choice'",
                       "name:'Original'", "className='tested'",
                       "lab.classList.add('selected')",
                       'goalChip(o.goal)',
                       '/select', 'compareWith',
                       'valid(compareWith)', 'alts.length>1',
                       "$('compare-with').onchange"):
            self.assertIn(marker, script)
        self.assertNotIn('selectionOptions', script)
        self.assertNotIn("$('selection')", script)
        css = self.asset('style.css')
        for marker in ('#step-design-choice', '.design-opt',
                       '#compare-with-wrap'):
            self.assertIn(marker, css)

    def test_no_construction_ready_sentence(self):
        page = self.page()
        script = self.asset('app.js')
        self.assertNotIn('construction-ready', page)
        self.assertNotIn('construction-ready', script)
        self.assertNotIn('Demo outcomes are never', page)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_selection_value_formats_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function selectionValue\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "selectionValue({selected:'A1'}),"
                 "selectionValue({selected:{kind:'alternative',"
                 "alternative_id:'A2'}}),"
                 "selectionValue({selected:{kind:'original'}}),"
                 'selectionValue({}),'
                 'selectionValue({selected:null}),'
                 "selectionValue({selected:{kind:'alternative'}})"
                 ']));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['A1', 'A2', 'original', 'original', 'original',
                          'original'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_choice_options_with_node(self):
        script = self.asset('app.js')
        opts = re.search(r'^function designChoiceOptions\(.*$', script,
                         re.M)
        self.assertIsNotNone(opts)
        probe = (opts.group(0) +
                 '\nconst r={report_summary:{original:{goal_status:'
                 "'not_met',sim_ids:[]},alternatives:[{id:'A1',"
                 "goal_status:'met',sim_ids:['x']},{id:'A2',goal_status:"
                 "'undetermined',sim_ids:[]}]}};"
                 '\nconsole.log(JSON.stringify([designChoiceOptions(r),'
                 'designChoiceOptions({}),'
                 'designChoiceOptions({report_summary:null})]));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        options, empty, null = json.loads(proc.stdout)
        self.assertEqual(
            options,
            [{'value': 'original', 'name': 'Original',
              'goal': 'not_met', 'tested': False},
             {'value': 'A1', 'name': 'A1', 'goal': 'met',
              'tested': True},
             {'value': 'A2', 'name': 'A2', 'goal': 'undetermined',
              'tested': False}])
        self.assertEqual(empty, [])
        self.assertEqual(null, [])


class DownloadDisabledTests(Batch4Page):
    def test_buttons_disabled_without_report(self):
        script = self.asset('app.js')
        self.assertIn("$(did).disabled=!hasReport", script)
        css = self.asset('style.css')
        self.assertIn('button.primary:disabled', css)


class CheckBoxTests(Batch4Page):
    def test_boxes_not_bullets(self):
        page = self.page()
        self.assertIn('<div id="checks">', page)
        self.assertNotIn('<ul id="checks"', page)
        self.assertNotIn('id="issues"', page)
        script = self.asset('app.js')
        for marker in ('check-box', 'checkStatusTone', 'checkCategory',
                       "'Deterministic'", "'AI judge · Muse Wonder'",
                       'check-cat', 'No issues recorded'):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        self.assertIn('.check-box', css)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_category_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function checkCategory\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "checkCategory('structure'),checkCategory('simulation'),"
                 "checkCategory('checklist'),checkCategory('image'),"
                 "checkCategory('claims')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            ['Deterministic', 'Deterministic', 'Deterministic',
             'AI judge · Muse Wonder', 'AI judge · Muse Wonder'])

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_status_tone_mapping_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function checkStatusTone\(.*$', script, re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "checkStatusTone('pass'),checkStatusTone('fail'),"
                 "checkStatusTone('not run')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['tone-ok', 'tone-bad', 'tone-warn'])


class HistoryGatingTests(Batch4Page):
    def test_heading_markup_and_gating(self):
        page = self.page()
        self.assertIn('id="verify-history-heading"', page)
        self.assertIn('id="verify-history"', page)
        script = self.asset('app.js')
        for marker in ('h.length>=2',
                       "$('verify-history-heading').hidden",
                       "$('verify-history').hidden"):
            self.assertIn(marker, script)


if __name__ == '__main__':
    unittest.main()
