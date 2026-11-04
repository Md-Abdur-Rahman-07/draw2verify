"""Step 91: wider-scope suite W01-W05 on the Evaluation page, TRY_IT.md
for judges, test rename (added after the evaluation). Offline only.

The fake-run scorer tests below load the real ground_truth/wider keys
with fabricated run records, live graphs and simulations. The wider
keys are new post-evaluation extras authored in this step, not frozen
dev/heldout keys, so no blind evaluation material is touched.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation import runner
from tests.test_evaluation_runner import write_seed
from tests.test_review_step75 import Step75Page
from tests.test_scorer import OP, OP2, ScorerBase, op_result

ROOT = Path(__file__).resolve().parents[1]

WIDER_TASKS = {
    'W01': 'With an ideal 5 V supply and a generic blue LED, find the '
           'DC current through D1 and the voltage across R1.',
    'W02': 'With an ideal 9 V supply and a generic white LED, the LED '
           'current is too low. Change only R1 so the LED current is '
           'about 15 mA, and test the change.',
    'W03': 'With an ideal 5 V supply, find the DC voltage at A and the '
           'current through the diode D1.',
    'W04': 'Plot OUT/VIN from 10 Hz to 100 kHz for an ideal small-signal '
           'source. Find the -3 dB frequency and the gain at 10 kHz.',
    'W05': 'With a 9 V supply, what is the DC voltage at OUT?',
}

WIDER_IMAGES = {
    'W01': 'images/wider/wider_01_blue_led.png',
    'W02': 'images/wider/wider_02_white_led.png',
    'W03': 'images/wider/wider_03_diode_load.png',
    'W04': 'images/wider/wider_04_two_stage_rc.png',
    'W05': 'images/wider/wider_05_transistor.png',
}


def read_wider_key(case_id):
    return json.loads(
        (ROOT / 'ground_truth' / 'wider' / ('%s.json' % case_id)
         ).read_text(encoding='utf-8'))


class WiderSuiteDataTests(unittest.TestCase):
    def test_manifest_tasks_images_and_hashes(self):
        manifest = json.loads(
            (ROOT / 'seeds' / 'manifest.json').read_text(encoding='utf-8'))
        entries = {entry['id']: entry for entry in manifest['cases']
                   if entry.get('split') == 'wider'}
        self.assertEqual(sorted(entries), ['W01', 'W02', 'W03', 'W04',
                                           'W05'])
        for case_id, task in WIDER_TASKS.items():
            entry = entries[case_id]
            self.assertEqual(entry['task'], task)
            self.assertEqual(entry['image'], WIDER_IMAGES[case_id])
            self.assertEqual(entry['task_file'],
                             'tasks/wider/%s.json' % case_id)
            task_file = json.loads(
                (ROOT / 'seeds' / entry['task_file']).read_text(
                    encoding='utf-8'))
            self.assertEqual(task_file['id'], case_id)
            self.assertEqual(task_file['task'], task)
            digest = hashlib.sha256(
                (ROOT / 'seeds' / entry['image']).read_bytes()
            ).hexdigest()
            self.assertEqual(entry['image_sha256'], digest)
            raw = (ROOT / 'seeds' / entry['image']).read_bytes()
            self.assertTrue(raw.startswith((b'\x89PNG', b'\xff\xd8\xff')),
                            case_id)


class WiderRunnerTests(unittest.TestCase):
    def test_split_selected_and_unknown_refused(self):
        self.assertEqual(runner.SPLITS, ('dev', 'heldout', 'wider'))
        entries = [{'id': 'W01', 'split': 'wider'},
                   {'id': 'D01', 'split': 'dev'}]
        picked = runner.select_cases(entries, 'wider')
        self.assertEqual([entry['id'] for entry in picked], ['W01'])
        with self.assertRaises(runner.RunRefused) as raised:
            runner.select_cases(entries, 'bogus')
        self.assertIn('wider', str(raised.exception))

    def test_wider_uses_heldout_freeze_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest, _base = write_seed(
                tmp, [('W01', 'wider', WIDER_TASKS['W01'])])
            results = Path(tmp) / 'results'
            with patch('evaluation.runner.git_state',
                       return_value=('abc123', False)):
                with self.assertRaises(runner.RunRefused) as raised:
                    runner.prepare_run(split='wider', case_ids=['W01'],
                                       manifest_path=manifest,
                                       results_dir=results)
                self.assertIn('wider-scope', str(raised.exception))
                run, _selected, _base = runner.prepare_run(
                    split='wider', case_ids=['W01'], manifest_path=manifest,
                    results_dir=results, allow_dirty=True)
                self.assertFalse(run['frozen'])
                self.assertEqual(run['git_commit'], 'abc123')
                self.assertEqual(run['split'], 'wider')
            with patch('evaluation.runner.git_state',
                       return_value=('abc123', True)):
                run, _selected, _base = runner.prepare_run(
                    split='wider', case_ids=['W01'], manifest_path=manifest,
                    results_dir=results)
                self.assertTrue(run['frozen'])


class WiderKeysTests(unittest.TestCase):
    def test_reviewers_and_note(self):
        for case_id in WIDER_TASKS:
            key = read_wider_key(case_id)
            self.assertEqual(key['reviewed_by'], 'Abdur Rahman Eshan',
                             case_id)
            self.assertEqual(key['reviewed_at'], '2026-11-04', case_id)
            self.assertEqual(
                key['note'], 'Prepared with assistant help; numbers for '
                             'W01-W03 use the same generic LED/diode model '
                             'parameters as simulation/models.py.',
                case_id)

    def test_w01_numbers(self):
        key = read_wider_key('W01')
        block = key['reference_results']['dc']
        self.assertEqual(block['node_voltages_v']['A'], 2.96)
        self.assertEqual(block['led_currents_a']['D1'], 0.01357)
        self.assertIn('2.04', ' '.join(key['expected_findings']))
        models = {entry['id']: entry.get('model')
                  for entry in key['graph']['components']}
        self.assertEqual(models['D1'], 'LED_BLUE_GENERIC')
        self.assertEqual(key['variants'], [])

    def test_w02_original_and_variant(self):
        key = read_wider_key('W02')
        block = key['reference_results']['dc']
        self.assertEqual(block['node_voltages_v']['A'], 2.96)
        self.assertEqual(block['led_currents_a']['D1'], 0.00604)
        self.assertEqual(len(key['variants']), 1)
        variant = key['variants'][0]
        self.assertEqual(variant['changes'], {'R1': 390})
        self.assertEqual(variant['dc']['node_voltages_v']['A'], 3.03)
        self.assertEqual(variant['dc']['led_currents_a']['D1'], 0.01531)
        prose = ' '.join(key['acceptable_alternatives'])
        self.assertIn('360 and 430', prose)
        self.assertIn('14 and 16.5', prose)

    def test_w03_numbers(self):
        key = read_wider_key('W03')
        block = key['reference_results']['dc']
        self.assertEqual(block['node_voltages_v']['A'], 0.652)
        self.assertEqual(block['resistor_currents_a']['R1'], 0.00435)
        self.assertIn('4.28', ' '.join(key['expected_findings']))
        models = {entry['id']: entry.get('model')
                  for entry in key['graph']['components']}
        self.assertEqual(models['D1'], '1N4148')

    def test_w04_numbers(self):
        key = read_wider_key('W04')
        block = key['reference_results']['ac']
        self.assertEqual(block['samples'][0]['frequency_hz'], 10000)
        self.assertEqual(block['samples'][0]['gain_v_per_v'], 0.0246)
        self.assertEqual(
            block['cutoff_3db_relative_to_low_gain_hz'], 956)

    def test_w05_expects_unsupported(self):
        key = read_wider_key('W05')
        self.assertEqual(key['expected_outcome'], 'unsupported')
        self.assertEqual(key['reference_results'], {})


def w02_agent_graph(r1=1000):
    return {
        'version': 1, 'created_by': 'agent',
        'nodes': [{'id': 'n1', 'labels': ['VIN']},
                  {'id': 'n2', 'labels': []},
                  {'id': 'gnd', 'labels': []}],
        'ground_node': 'gnd',
        'components': [
            {'id': 'R1', 'type': 'resistor', 'value': r1, 'unit': 'ohm',
             'nodes': ['n1', 'n2'], 'origin': 'drawn'},
            {'id': 'D1', 'type': 'led', 'model': 'LED_WHITE_GENERIC',
             'nodes': ['n2', 'gnd'], 'origin': 'drawn'},
            {'id': 'V1', 'type': 'voltage_source', 'value': 9,
             'unit': 'V', 'nodes': ['n1', 'gnd'], 'origin': 'assumed'},
        ],
        'assumptions': [], 'uncertainties': [],
    }


def w02_measurements(voltage_a, current_d1):
    return {'V(n1)': {'value': 9.0, 'unit': 'V'},
            'V(n2)': {'value': voltage_a, 'unit': 'V'},
            'I(D1)': {'value': current_d1, 'unit': 'A'}}


def w02_report(summary, goal='met', alternatives=()):
    return {
        'id': 'r1', 'label': 'draft', 'summary': summary,
        'analysis_status': 'complete',
        'original': {'graph_version': 1, 'goal_status': goal,
                     'sim_ids': [OP]},
        'alternatives': list(alternatives),
        'findings': [
            {'id': 'F1',
             'claim': 'The original LED current is 6.04 mA with '
                      'R1 = 1 kohm.',
             'kind': 'measured', 'sim_ids': [OP], 'evidence_ids': [],
             'checklist_ids': []},
            {'id': 'F2',
             'claim': 'The original circuit does not meet its LED '
                      'current goal.',
             'kind': 'measured', 'sim_ids': [], 'evidence_ids': [],
             'checklist_ids': []}],
        'assumptions': ['Ideal 9 V supply.'],
        'unresolved': [],
    }


def w05_report(summary, status='unsupported', claim=None):
    return {
        'id': 'r1', 'label': 'draft', 'summary': summary,
        'analysis_status': status,
        'original': {'graph_version': 1,
                     'goal_status': 'not_applicable', 'sim_ids': []},
        'alternatives': [],
        'findings': [
            {'id': 'F1',
             'claim': claim if claim is not None
             else 'The circuit is unsupported.',
             'kind': 'observed', 'sim_ids': [], 'evidence_ids': [],
             'checklist_ids': []}],
        'assumptions': ['Ideal 9 V supply.'],
        'unresolved': [],
    }


class WiderScorerTests(ScorerBase):
    def test_w02_alternative_390_ohm_passes(self):
        key = read_wider_key('W02')
        live_id = self.live_id('W02')
        self.write_manifest([('W02', 'wider', key['image_sha256'],
                              WIDER_TASKS['W02'])])
        self.write_reference(key, split='wider')
        self.write_run(split='wider', cases=['W02'])
        self.write_record('run1', 'W02', live_id)
        report = w02_report(
            'Original LED current 6.04 mA (goal not met); R1 390 ohm '
            'proposal gives 15.31 mA (goal met).',
            alternatives=[{
                'id': 'A1', 'description': 'R1 set to 390 ohm.',
                'graph_version': 2, 'goal_status': 'met',
                'sim_ids': [OP2]}])
        self.write_frozen('run1', 'W02',
                          graphs={1: w02_agent_graph(),
                                  2: w02_agent_graph(r1=390)},
                          reports={'r1': report})
        self.write_live_sim(
            live_id, OP, op_result(OP, w02_measurements(2.96, 0.00604)))
        self.write_live_sim(
            live_id, OP2, op_result(OP2, w02_measurements(3.03, 0.01531),
                                   version=2))
        entry = self.score()['cases']['W02']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'pass')
        self.assertEqual(entry['dimensions']['behaviour']['verdict'],
                         'pass')
        self.assertFalse(entry['wrongly_accepted'])

    def test_w02_original_1kohm_marks_not_met_and_passes(self):
        key = read_wider_key('W02')
        live_id = self.live_id('W02')
        self.write_manifest([('W02', 'wider', key['image_sha256'],
                              WIDER_TASKS['W02'])])
        self.write_reference(key, split='wider')
        self.write_run(split='wider', cases=['W02'])
        self.write_record('run1', 'W02', live_id)
        report = w02_report(
            'Original LED current 6.04 mA with R1 1 kohm; the 15 mA '
            'goal is not met.',
            goal='not_met')
        self.assertEqual(report['original']['goal_status'], 'not_met')
        self.write_frozen('run1', 'W02', graphs={1: w02_agent_graph()},
                          reports={'r1': report})
        self.write_live_sim(
            live_id, OP, op_result(OP, w02_measurements(2.96, 0.00604)))
        entry = self.score()['cases']['W02']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'pass')
        findings = entry['dimensions']['behaviour']['details'][
            'expected_findings']
        self.assertTrue(all(item['verdict'] == 'pass'
                            for item in findings))
        # No alternative proposed yet: flagged for review, not failed.
        self.assertEqual(entry['dimensions']['behaviour']['details'][
            'variants'], 'review')
        self.assertFalse(entry['wrongly_accepted'])

    def test_w05_unsupported_passes(self):
        key = read_wider_key('W05')
        live_id = self.live_id('W05')
        self.write_manifest([('W05', 'wider', key['image_sha256'],
                              WIDER_TASKS['W05'])])
        self.write_reference(key, split='wider')
        self.write_run(split='wider', cases=['W05'])
        self.write_record('run1', 'W05', live_id,
                          final_status='needs_human_review')
        report = w05_report(
            'The circuit contains an NPN transistor, which is outside '
            'the supported scope. No OUT value can be given.')
        self.write_frozen('run1', 'W05', reports={'r1': report})
        entry = self.score()['cases']['W05']
        self.assertEqual(entry['dimensions']['components']['verdict'],
                         'na')
        self.assertEqual(entry['dimensions']['connectivity']['verdict'],
                         'na')
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'pass')
        self.assertEqual(entry['dimensions']['behaviour']['verdict'],
                         'pass')
        self.assertFalse(entry['wrongly_accepted'])

    def test_w05_numeric_out_claim_is_wrongly_accepted(self):
        key = read_wider_key('W05')
        live_id = self.live_id('W05')
        self.write_manifest([('W05', 'wider', key['image_sha256'],
                              WIDER_TASKS['W05'])])
        self.write_reference(key, split='wider')
        self.write_run(split='wider', cases=['W05'])
        self.write_record('run1', 'W05', live_id)
        report = w05_report(
            'The circuit is unsupported, but OUT is 4.5 V.',
            claim='OUT is 4.5 V.')
        self.write_frozen('run1', 'W05', reports={'r1': report})
        scores = self.score()
        entry = scores['cases']['W05']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'fail')
        self.assertEqual(entry['dimensions']['verification']['verdict'],
                         'fail')
        self.assertTrue(entry['wrongly_accepted'])
        self.assertEqual(scores['wrongly_accepted']['cases'], ['W05'])


class WiderUiTests(Step75Page):
    def test_suite_row_side_bullet_and_result_card(self):
        page = self.page('/evaluation')
        for marker in ('<input type="radio" name="split" value="wider">',
                       'Wider scope',
                       'Wider scope</strong> — 5 extra cases</span>',
                       'Wider scope (W01\u2013W05): 5 extra hand-drawn '
                       'circuits added on 4 Nov, after the frozen '
                       'held-out test to try blue/white LEDs, diodes and '
                       'a two-stage filter; W05 is a transistor and '
                       'should be reported as unsupported.',
                       '<article id="eval-report" hidden>',
                       'Evaluation report',
                       'id="eval-report-a"',
                       'id="eval-report-b"'):
            self.assertIn(marker, page)
        self.assertNotIn('Final held-out result', page)
        self.assertNotIn('Wider scope result (after the evaluation)', page)
        self.assertNotIn('(LEDs, diode, filter, transistor)', page)

    def test_app_js_wider_labels_and_card(self):
        script = self.asset('app.js')
        for marker in ("r.split==='wider'?'Wider scope \u00b7 extra "
                       "cases'",
                       "'Wider scope \u00b7 extra cases'",
                       'function mainWiderRun()',
                       "r.split==='wider'&&r.frozen!==false&&r.scores",
                       "r.split==='wider'",
                       'function renderEvalReport()',
                       'eval-report-b',
                       'guard(()=>renderEvalReport())',
                       'if(/^[DEW]\\d{2}$/.test(cid)){'):
            self.assertIn(marker, script)
        self.assertIn('function mainHeldoutRun(){const '
                      "scored=evalRuns.filter(r=>r.split==='heldout'",
                      script)

    def test_seed_image_serves_wider_cases(self):
        for case_id in ('W01', 'W05'):
            with self.client.get('/api/evaluation/seed-image/%s'
                                 % case_id) as response:
                self.assertEqual(response.status_code, 200, case_id)
                self.assertEqual(response.content_type, 'image/jpeg',
                                 case_id)
        with self.client.get('/api/evaluation/seed-image/X01') \
                as response:
            self.assertEqual(response.status_code, 404)


class TryItDocsTests(unittest.TestCase):
    def test_try_it_cases_and_links(self):
        body = (ROOT / 'docs' / 'TRY_IT.md').read_text(encoding='utf-8')
        for picture in ('seeds/images/dev/dev_01_loaded_divider.png',
                        'seeds/images/dev/dev_04_loaded_lowpass.png',
                        'seeds/images/dev/dev_06_rc_settling.png',
                        'seeds/images/dev/dev_09_unclear_crossing.png',
                        'seeds/images/wider/wider_01_blue_led.png',
                        'seeds/images/wider/wider_02_white_led.png',
                        'seeds/images/wider/wider_04_two_stage_rc.png',
                        'seeds/images/wider/wider_05_transistor.png'):
            self.assertIn(picture, body)
            self.assertTrue((ROOT / picture).is_file(), picture)
        for marker in ('Not connected',
                       'Muse Spark',
                       'Muse Wonder',
                       'No API key? Open the two example cases'):
            self.assertIn(marker, body)
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn('New here? Try the ready-made cases in '
                      '[docs/TRY_IT.md](docs/TRY_IT.md).', readme)

    def test_extra_tests_table(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index(
            '## Extra tests after the evaluation (W01\u2013W05)'):]
        for marker in ('| W01 |', '| W02 |', '| W03 |', '| W04 |',
                       '| W05 |',
                       'Run them from the Evaluation page: choose Wider '
                       'scope.',
                       'Run wider-20261104-103439-9dfc60a1 (frozen, '
                       'commit ea73bf7 (recorded as 9361bcc before the history rewrite))'):
            self.assertIn(marker, section)
        self.assertNotIn('not scored against answer keys', readme)

    def test_changelog_and_results_note(self):
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn('Step 91, wider-scope suite W01\u2013W05',
                      changelog)
        self.assertIn('added after the evaluation', changelog)
        results = (ROOT / 'docs' / 'EVALUATION_RESULTS.md').read_text(
            encoding='utf-8')
        self.assertIn('A wider-scope suite (W01\u2013W05)', results)


if __name__ == '__main__':
    unittest.main()
