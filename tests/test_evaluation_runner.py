"""Milestone 8 step 3: evaluation runner. Fake agent/verifier, no network."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from agent_kit import progress
from evaluation import runner

ROOT = Path(__file__).resolve().parents[1]


def write_seed(tmp, cases):
    """Tmp seed tree; returns (manifest path, image base dir)."""
    seeddir = Path(tmp) / 'seeds'
    (seeddir / 'images').mkdir(parents=True)
    entries = []
    for cid, split, task in cases:
        rel = 'images/%s.png' % cid
        buf = io.BytesIO()
        Image.new('RGB', (24, 20), 'white').save(buf, format='PNG')
        raw = buf.getvalue()
        (seeddir / rel).write_bytes(raw)
        entries.append({'id': cid, 'split': split, 'image': rel,
                        'image_sha256': hashlib.sha256(raw).hexdigest(),
                        'task': task})
    manifest = {'schema_version': 'draw2verify.seed-manifest.v1',
                'dataset_version': 'test-v1', 'path_base': 'seeds',
                'cases': entries}
    manifest_path = seeddir / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    return manifest_path, seeddir


CASES = [('T01', 'dev', 'Find OUT with an ideal 12 V supply.'),
         ('T02', 'dev', 'Plot OUT/VIN from 10 Hz to 100 kHz.'),
         ('H01', 'heldout', 'Check OUT against 4.5 V.')]


class RunnerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.manifest, _ = write_seed(self.tmp.name, CASES)
        self.results = Path(self.tmp.name) / 'results'
        for target, value in (
                (runner, {'MANIFEST': self.manifest,
                          'RESULTS': self.results}),
                (progress, {'RUNS': Path(self.tmp.name) / 'runs'})):
            for name, val in value.items():
                patcher = patch.object(target, name, val)
                patcher.start()
                self.addCleanup(patcher.stop)
        self.calls = []

    def fake_agent(self, script):
        """Patch run_agent/resume_run/verify_case with scripted fakes.

        script: dict with 'analyze' (list of per-call outcomes),
        'verify' (list of overall results), each consumed in order.
        Outcomes: 'draft' (draft_ready rN), 'question' (needs_input),
        'paused', 'raise:<message>'.
        """
        state = {'reports': 0, 'verifies': 0}

        def analyze(live_id):
            self.calls.append(('analyze', live_id))
            return self._apply(live_id, script['analyze'].pop(0), state)

        def resume(live_id, feedback):
            self.calls.append(('resume', live_id, feedback))
            return self._apply(live_id, script['analyze'].pop(0), state)

        def verify(live_id):
            self.calls.append(('verify', live_id))
            overall = script['verify'].pop(0)
            case = progress.load(live_id)
            report_id = (case.get('report') or {}).get('id')
            case['verification'] = {'id': 'v%d' % (state['verifies'] + 1),
                                    'report_id': report_id,
                                    'overall': overall}
            state['verifies'] += 1
            if overall == 'unsupported':
                overall = 'passed'
                case['verification']['overall'] = overall
                case['status'] = 'unsupported_confirmed'
            else:
                case['status'] = {
                    'passed': 'verified',
                    'failed': 'verification_failed',
                    'inconclusive':
                    'verification_inconclusive'}[overall]
            return progress.save(case)

        def feedback(live_id):
            self.calls.append(('feedback', live_id))
            return 'fake verification feedback'

        patches = [
            patch('agent.loop.run_agent', side_effect=analyze),
            patch('agent.loop.resume_run', side_effect=resume),
            patch('verification.service.verify_case', side_effect=verify),
            patch('agent.loop.verification_feedback',
                  side_effect=feedback),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        return state

    def _apply(self, live_id, outcome, state):
        case = progress.load(live_id)
        if outcome.startswith('raise:'):
            raise RuntimeError(outcome[len('raise:'):])
        if outcome == 'question':
            case['status'] = 'needs_input'
            case['pending_question'] = {'id': 'q1',
                                        'question': 'Which node is OUT?'}
        elif outcome == 'paused':
            case['status'] = 'paused'
            case['pause_reason'] = 'api_error'
        else:
            state['reports'] += 1
            case['status'] = 'draft_ready'
            case['report'] = {'id': 'r%d' % state['reports'],
                              'graph_version': 1}
            case['versions'] = [1]
            case['current_version'] = 1
            graphs = progress.directory(live_id) / 'graphs'
            graphs.mkdir(parents=True, exist_ok=True)
            (graphs / 'v1.json').write_text(
                json.dumps({'version': 1, 'components': []}),
                encoding='utf-8')
        total = case.get('usage_total') or {}
        total['total_tokens'] = total.get('total_tokens', 0) + 100
        total['input_tokens'] = total.get('input_tokens', 0) + 80
        total['output_tokens'] = total.get('output_tokens', 0) + 20
        total['turns'] = total.get('turns', 0) + 1
        total['duration_s'] = total.get('duration_s', 0.0) + 0.5
        case['usage_total'] = total
        return progress.save(case)

    def run_json(self, run_id):
        return json.loads(
            (self.results / run_id / 'run.json').read_text(
                encoding='utf-8'))

    def case_record(self, run_id, case_id):
        return json.loads(
            (self.results / run_id / 'cases' / ('%s.json' % case_id))
            .read_text(encoding='utf-8'))


class IsolationTests(unittest.TestCase):
    def test_no_forbidden_tokens_in_runner_closure(self):
        paths = [ROOT / 'evaluation' / 'runner.py']
        for folder in ('agent', 'agent_kit', 'verification', 'simulation'):
            paths.extend(sorted((ROOT / folder).rglob('*.py')))
        self.assertTrue(len(paths) > 10)
        for path in paths:
            source = path.read_text(encoding='utf-8')
            self.assertNotIn('ground_truth', source, str(path))
            self.assertNotIn('scorer', source, str(path))

    def test_fresh_import_loads_no_scorer(self):
        script = ('import sys; import evaluation.runner; '
                  'assert "evaluation.scorer" not in sys.modules; '
                  'print("isolated-ok")')
        proc = subprocess.run(
            [sys.executable, '-c', script], cwd=str(ROOT),
            capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('isolated-ok', proc.stdout)


class SelectionTests(RunnerBase):
    def test_select_split_in_manifest_order(self):
        _version, entries, base = runner.load_manifest(self.manifest)
        picked = runner.select_cases(entries, 'dev')
        self.assertEqual([e['id'] for e in picked], ['T01', 'T02'])
        self.assertEqual(base, Path(self.tmp.name) / 'seeds')
        self.assertEqual(
            [e['id'] for e in runner.select_cases(entries, 'heldout')],
            ['H01'])

    def test_select_filters_and_caps(self):
        _version, entries, _base = runner.load_manifest(self.manifest)
        picked = runner.select_cases(entries, 'dev', ['T02'])
        self.assertEqual([e['id'] for e in picked], ['T02'])
        picked = runner.select_cases(entries, 'dev', max_cases=1)
        self.assertEqual([e['id'] for e in picked], ['T01'])

    def test_unknown_ids_and_splits_refuse(self):
        _version, entries, _base = runner.load_manifest(self.manifest)
        with self.assertRaises(runner.RunRefused):
            runner.select_cases(entries, 'dev', ['T01', 'ZZ'])
        with self.assertRaises(runner.RunRefused):
            runner.select_cases(entries, 'other')
        with self.assertRaises(runner.RunRefused):
            runner.select_cases(entries, 'dev', max_cases=0)

    def test_bad_limit_and_missing_split_refuse(self):
        with self.assertRaises(runner.RunRefused):
            runner.prepare_run(split='dev', max_tokens=0,
                               manifest_path=self.manifest,
                               results_dir=self.results)
        with self.assertRaises(runner.RunRefused):
            runner.prepare_run(manifest_path=self.manifest,
                               results_dir=self.results)


class PipelineTests(RunnerBase):
    def prepare(self, **kwargs):
        kwargs.setdefault('split', 'dev')
        kwargs.setdefault('manifest_path', self.manifest)
        kwargs.setdefault('results_dir', self.results)
        run, _selected, _base = runner.prepare_run(**kwargs)
        return run

    def test_verify_pass_records_completed_case(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        events = []
        run = self.prepare(case_ids=['T01'])
        out = runner.run_prepared(run['run_id'], self.results,
                                  self.manifest, emit=events.append)
        self.assertEqual(out['status'], 'finished')
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'completed')
        self.assertEqual(record['final_status'], 'verified')
        self.assertEqual(record['initial_report_id'], 'r1')
        self.assertEqual(record['first_verification'], 'passed')
        self.assertEqual(record['final_report_id'], 'r1')
        self.assertEqual(record['final_verification'], 'passed')
        self.assertEqual(record['correction_rounds'], 0)
        self.assertEqual(record['graph_versions'], [1])
        self.assertEqual(record['usage_total']['total_tokens'], 100)
        self.assertTrue(record['finished'])
        live = progress.load(record['live_case_id'])
        self.assertEqual(live['image_name'], 'T01.png')
        self.assertEqual(live['evaluation']['case_id'], 'T01')
        self.assertTrue((progress.directory(live['id'])
                         / 'original.png').is_file())
        frozen = (self.results / run['run_id'] / 'cases'
                    / 'T01_files' / 'graphs' / 'v1.json')
        self.assertTrue(frozen.is_file())
        self.assertEqual(json.loads(frozen.read_text(encoding='utf-8'))
                         ['version'], 1)
        phases = [event['phase'] for event in events]
        self.assertIn('analyzing', phases)
        self.assertIn('verifying', phases)
        self.assertTrue(events[0]['message'].startswith('case 1 of 1: T01'))
        self.assertEqual(
            [kind for kind, *_ in self.calls], ['analyze', 'verify'])
        self.assertEqual(self.run_json(run['run_id'])['tokens_used'], 100)

    def test_unsupported_confirmed_completes_case(self):
        self.fake_agent({'analyze': ['draft'],
                         'verify': ['unsupported']})
        run = self.prepare(case_ids=['T01'])
        out = runner.run_prepared(run['run_id'], self.results,
                                  self.manifest)
        self.assertEqual(out['status'], 'finished')
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'completed')
        self.assertEqual(record['final_status'],
                         'unsupported_confirmed')
        self.assertEqual(record['first_verification'], 'passed')
        self.assertEqual(record['final_verification'], 'passed')
        self.assertEqual(record['correction_rounds'], 0)
        self.assertEqual(
            [kind for kind, *_ in self.calls], ['analyze', 'verify'])


    def test_fail_then_recover_order_and_rounds(self):
        self.fake_agent({'analyze': ['draft', 'draft'],
                         'verify': ['failed', 'passed']})
        run = self.prepare(case_ids=['T01'])
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        kinds = [kind for kind, *_ in self.calls]
        self.assertEqual(kinds, ['analyze', 'verify', 'feedback',
                                 'resume', 'verify'])
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'completed')
        self.assertEqual(record['final_status'], 'verified')
        self.assertEqual(record['first_verification'], 'failed')
        self.assertEqual(record['final_verification'], 'passed')
        self.assertEqual(record['correction_rounds'], 1)
        live = progress.load(record['live_case_id'])
        self.assertEqual(live['correction_count'], 1)

    def test_correction_round_limit(self):
        self.fake_agent({'analyze': ['draft', 'draft', 'draft'],
                         'verify': ['failed', 'failed', 'failed']})
        with patch.dict(os.environ,
                        {'MAX_CORRECTION_RESUBMISSIONS': '1'}):
            run = self.prepare(case_ids=['T01'])
            runner.run_prepared(run['run_id'], self.results,
                                self.manifest)
        kinds = [kind for kind, *_ in self.calls]
        self.assertEqual(kinds.count('verify'), 2)
        self.assertEqual(kinds.count('resume'), 1)
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'completed')
        self.assertEqual(record['final_status'], 'verification_failed')
        self.assertEqual(record['correction_rounds'], 1)

    def test_clarification_stops_case_cleanly(self):
        self.fake_agent({'analyze': ['question'], 'verify': []})
        run = self.prepare(case_ids=['T01'])
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'clarification_requested')
        self.assertEqual(record['final_status'], 'needs_input')
        self.assertEqual(record['clarification']['question_id'], 'q1')
        self.assertIn('OUT', record['clarification']['question'])
        self.assertEqual(
            [kind for kind, *_ in self.calls], ['analyze'])

    def test_api_error_is_operational_failure(self):
        self.fake_agent({'analyze': ['paused'], 'verify': []})
        run = self.prepare(case_ids=['T01'])
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'operational_failure')
        self.assertEqual(record['final_status'], 'paused')
        self.assertIn('paused', record['errors'][0]['error'])

    def test_exception_is_operational_failure(self):
        self.fake_agent({'analyze': ['raise:boom'], 'verify': []})
        run = self.prepare(case_ids=['T01'])
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'operational_failure')
        self.assertIn('boom', record['errors'][0]['error'])

    def test_sha_mismatch_refuses_case(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        (Path(self.tmp.name) / 'seeds' / 'images' / 'T01.png').write_bytes(
            b'not the seeded image')
        run = self.prepare(case_ids=['T01'])
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        record = self.case_record(run['run_id'], 'T01')
        self.assertEqual(record['outcome'], 'refused_integrity')
        self.assertIsNone(record['live_case_id'])
        self.assertIn('sha256 mismatch', record['errors'][0]['error'])
        self.assertEqual(self.calls, [])


class ManifestTests(RunnerBase):
    def prepare(self, **kwargs):
        kwargs.setdefault('manifest_path', self.manifest)
        kwargs.setdefault('results_dir', self.results)
        run, _selected, _base = runner.prepare_run(**kwargs)
        return run

    def test_run_json_carries_hashes_models_and_limits(self):
        env = {'AGENT_MODEL': 'fake-spark', 'READER_MODEL': 'fake-reader',
               'VERIFIER_MODEL': 'fake-wonder',
               'TRANSCRIBE_MODEL': 'fake-voice',
               'MAX_AGENT_TURNS': '7'}
        with patch.dict(os.environ, env):
            with patch('evaluation.runner.git_state',
                       return_value=('abc123', True)):
                run = self.prepare(split='dev', case_ids=['T01'])
        stored = self.run_json(run['run_id'])
        self.assertEqual(stored['split'], 'dev')
        self.assertEqual(stored['cases'], ['T01'])
        self.assertEqual(stored['dataset_version'], 'test-v1')
        self.assertEqual(stored['git_commit'], 'abc123')
        self.assertTrue(stored['tree_clean'])
        self.assertTrue(stored['frozen'])
        hashes = stored['prompt_hashes']
        for key in ('agent_instruction', 'verifier_instruction',
                    'blind_reader_instructions',
                    'claims_judge_instructions'):
            self.assertEqual(len(hashes[key]), 64, key)
        self.assertEqual(stored['model_ids']['agent'], 'fake-spark')
        self.assertEqual(stored['limits']['MAX_AGENT_TURNS'], 7)

    def test_run_json_holds_no_secrets(self):
        with patch.dict(os.environ,
                        {'MODEL_API_KEY': 'sk-test-secret-xyz'}):
            run = self.prepare(split='dev', case_ids=['T01'])
        text = (self.results / run['run_id'] / 'run.json').read_text(
            encoding='utf-8')
        self.assertNotIn('sk-test-secret-xyz', text)
        self.assertNotIn('MODEL_API_KEY', text)
        self.assertNotIn('api_key', text.lower())

    def test_heldout_refused_on_dirty_tree(self):
        with patch('evaluation.runner.git_state',
                   return_value=('abc123', False)):
            with self.assertRaises(runner.RunRefused):
                self.prepare(split='heldout', case_ids=['H01'])
            run = self.prepare(split='heldout', case_ids=['H01'],
                               allow_dirty=True)
        self.assertFalse(self.run_json(run['run_id'])['frozen'])

    def test_heldout_clean_tree_is_frozen(self):
        with patch('evaluation.runner.git_state',
                   return_value=('abc123', True)):
            run = self.prepare(split='heldout', case_ids=['H01'])
        self.assertTrue(self.run_json(run['run_id'])['frozen'])

    def test_dev_runs_on_dirty_tree(self):
        with patch('evaluation.runner.git_state',
                   return_value=('abc123', False)):
            run = self.prepare(split='dev', case_ids=['T01'])
        self.assertTrue(self.run_json(run['run_id'])['frozen'])


class LimitResumeTests(RunnerBase):
    def prepare(self, **kwargs):
        kwargs.setdefault('split', 'dev')
        kwargs.setdefault('manifest_path', self.manifest)
        kwargs.setdefault('results_dir', self.results)
        run, _selected, _base = runner.prepare_run(**kwargs)
        return run

    def test_limit_stops_before_next_case(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        run = self.prepare(max_tokens=100)
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        first = self.case_record(run['run_id'], 'T01')
        second = self.case_record(run['run_id'], 'T02')
        self.assertEqual(first['outcome'], 'completed')
        self.assertEqual(second['outcome'], 'not_run_budget')
        self.assertIsNone(second['live_case_id'])
        self.assertEqual(
            [kind for kind, *_ in self.calls], ['analyze', 'verify'])
        self.assertEqual(self.run_json(run['run_id'])['tokens_used'], 100)

    def test_resume_skips_finished_cases(self):
        self.fake_agent({'analyze': ['draft', 'draft'],
                         'verify': ['passed', 'passed']})
        run = self.prepare()
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        first_live = self.case_record(run['run_id'], 'T01')['live_case_id']
        (self.results / run['run_id'] / 'cases' / 'T02.json').unlink()
        self.calls.clear()
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        resumed, selected, _base = runner.prepare_run(
            resume_id=run['run_id'], manifest_path=self.manifest,
            results_dir=self.results)
        self.assertEqual(resumed['run_id'], run['run_id'])
        self.assertEqual([e['id'] for e in selected], ['T01', 'T02'])
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        self.assertEqual(
            [kind for kind, *_ in self.calls], ['analyze', 'verify'])
        self.assertEqual(
            self.case_record(run['run_id'], 'T01')['live_case_id'],
            first_live)
        self.assertEqual(
            self.case_record(run['run_id'], 'T02')['outcome'], 'completed')
        self.assertEqual(self.run_json(run['run_id'])['tokens_used'], 200)

    def test_resume_unknown_run_refused(self):
        with self.assertRaises(runner.RunRefused):
            runner.prepare_run(resume_id='nope',
                               manifest_path=self.manifest,
                               results_dir=self.results)


class TokenLimitTests(RunnerBase):
    def prepare(self, **kwargs):
        kwargs.setdefault('split', 'dev')
        kwargs.setdefault('manifest_path', self.manifest)
        kwargs.setdefault('results_dir', self.results)
        run, _selected, _base = runner.prepare_run(**kwargs)
        return run

    def test_run_records_token_limit(self):
        run = self.prepare(max_tokens=100)
        self.assertEqual(self.run_json(run['run_id'])['token_limit'], 100)

    def test_not_run_label_names_token_limit(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        run = self.prepare(max_tokens=100)
        events = []
        runner.run_prepared(run['run_id'], self.results, self.manifest,
                            emit=events.append)
        messages = [event['message'] for event in events]
        self.assertTrue(any('not run (token limit reached)' in message
                            for message in messages))

    def test_cli_max_tokens(self):
        self.fake_agent({'analyze': ['draft', 'draft'],
                         'verify': ['passed', 'passed']})
        code = runner.main(['--split', 'dev', '--max-tokens', '100'])
        self.assertEqual(code, 0)
        stored = runner.list_runs(self.results)[0]
        self.assertEqual(stored['token_limit'], 100)
        outcomes = [row['outcome'] for row in stored['case_rows']]
        self.assertEqual(outcomes, ['completed', 'not_run_budget'])


class GraphCopyTests(RunnerBase):
    def test_finish_record_copies_cited_original_and_alternative(self):
        case = progress.create('Estimate the LED current.')
        folder = progress.directory(case['id'])
        (folder / 'graphs').mkdir(parents=True)
        (folder / 'reports').mkdir(parents=True)
        for version in (1, 2, 3):
            (folder / 'graphs' / ('v%d.json' % version)).write_text(
                json.dumps({'version': version, 'components': []}),
                encoding='utf-8')
        initial = {'id': 'r1',
                   'original': {'graph_version': 1,
                                'goal_status': 'not_applicable',
                                'sim_ids': []},
                   'alternatives': []}
        final = {'id': 'r2',
                 'original': {'graph_version': 2,
                              'goal_status': 'not_applicable',
                              'sim_ids': []},
                 'alternatives': [{'id': 'A1', 'graph_version': 3,
                                   'description': 'drop a part',
                                   'goal_status': 'not_applicable',
                                   'sim_ids': []}]}
        (folder / 'reports' / 'r1.json').write_text(json.dumps(initial),
                                                   encoding='utf-8')
        (folder / 'reports' / 'r2.json').write_text(json.dumps(final),
                                                   encoding='utf-8')
        case['status'] = 'verified'
        case['report'] = {'id': 'r2', 'graph_version': 2}
        case['versions'] = [1, 2, 3]
        case['current_version'] = 3
        case = progress.save(case)
        record = {'case_id': 'T01', 'split': 'dev',
                  'live_case_id': case['id'], 'outcome': 'completed',
                  'final_status': None, 'initial_report_id': 'r1',
                  'first_verification': 'failed', 'final_report_id': None,
                  'final_verification': None, 'clarification': None,
                  'correction_rounds': 1, 'graph_versions': [],
                  'sim_ids': [], 'usage_total': {}, 'usage_by_model': {},
                  'duration_s': 0.0, 'errors': [], 'finished': False}
        run_dir = self.results / 'runx'
        out = runner._finish_record(record, run_dir, 0.0, case)
        frozen = run_dir / 'cases' / 'T01_files' / 'graphs'
        self.assertEqual(sorted(path.name for path in frozen.iterdir()),
                         ['v1.json', 'v2.json', 'v3.json'])
        self.assertEqual(out['report_graphs']['initial']['original'], 1)
        self.assertEqual(out['report_graphs']['final']['original'], 2)
        self.assertEqual(out['report_graphs']['final']['alternatives'],
                         {'A1': 3})
        self.assertEqual(out['report_graphs']['copied_versions'], [1, 2, 3])
        self.assertEqual(out['original_graph_version'], 2)
        self.assertEqual(out['alternative_graph_versions'], {'A1': 3})


class CliTests(RunnerBase):
    def test_main_runs_and_reports(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        code = runner.main(['--split', 'dev', '--cases', 'T01'])
        self.assertEqual(code, 0)
        runs = runner.list_runs(self.results)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['status'], 'finished')
        self.assertEqual(runs[0]['case_rows'][0]['outcome'], 'completed')

    def test_main_refuses_unknown_case(self):
        code = runner.main(['--split', 'dev', '--cases', 'ZZ'])
        self.assertEqual(code, 1)
        self.assertEqual(runner.list_runs(self.results), [])

    def test_main_resume(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        self.assertEqual(
            runner.main(['--split', 'dev', '--cases', 'T01']), 0)
        run_id = runner.list_runs(self.results)[0]['run_id']
        self.calls.clear()
        self.fake_agent({'analyze': [], 'verify': []})
        self.assertEqual(runner.main(['--resume', run_id]), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(
            runner.list_runs(self.results)[0]['status'], 'finished')


class EvalUiTests(RunnerBase):
    def setUp(self):
        super().setUp()
        from ui import jobs
        from ui.app import app
        self.jobs = jobs
        self.client = app.test_client()
        self.headers = {'X-Draw2Verify': 'local-ui'}
        env = patch.dict(os.environ, {'MODEL_API_KEY': 'test-key-123'})
        env.start()
        self.addCleanup(env.stop)
        previous = jobs.set_executor(jobs.SynchronousExecutor())
        self.addCleanup(jobs.set_executor, previous)

    def test_get_reports_runs_and_no_scores(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        run, _, _ = runner.prepare_run(
            split='dev', case_ids=['T01'], manifest_path=self.manifest,
            results_dir=self.results)
        runner.run_prepared(run['run_id'], self.results, self.manifest)
        body = self.client.get('/api/evaluation').json
        self.assertIsNone(body['scores'])
        self.assertEqual(body['note'], 'Not scored yet')
        self.assertIsNone(body['active'])
        self.assertEqual(len(body['runs']), 1)
        stored = body['runs'][0]
        self.assertTrue(stored['frozen'])
        self.assertEqual(len(stored['case_rows']), 1)
        row = stored['case_rows'][0]
        self.assertEqual(row['case_id'], 'T01')
        self.assertEqual(row['outcome'], 'completed')
        self.assertEqual(row['final_status'], 'verified')
        self.assertEqual(row['tokens'], 100)
        self.assertTrue(row['live_case_id'])

    def test_post_starts_run_in_worker(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        response = self.client.post(
            '/api/evaluation/run', headers=self.headers,
            json={'split': 'dev', 'case_ids': ['T01']})
        self.assertEqual(response.status_code, 202)
        run_id = response.json['run_id']
        self.assertEqual(self.run_json(run_id)['status'], 'finished')
        record = self.case_record(run_id, 'T01')
        self.assertEqual(record['outcome'], 'completed')

    def test_post_refuses_while_busy(self):
        with patch('evaluation.runner.active_run',
                   return_value='other-run'):
            response = self.client.post(
                '/api/evaluation/run', headers=self.headers,
                json={'split': 'dev'})
        self.assertEqual(response.status_code, 409)
        with patch('ui.app.any_active', return_value=True):
            response = self.client.post(
                '/api/evaluation/run', headers=self.headers,
                json={'split': 'dev'})
        self.assertEqual(response.status_code, 409)

    def test_post_validates_options(self):
        response = self.client.post(
            '/api/evaluation/run', headers=self.headers, json={})
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            '/api/evaluation/run', headers=self.headers,
            json={'split': 'dev', 'case_ids': 'T01'})
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            '/api/evaluation/run', headers=self.headers,
            json={'split': 'dev', 'case_ids': ['ZZ']})
        self.assertEqual(response.status_code, 400)

    def test_post_heldout_dirty_tree_refused(self):
        with patch('evaluation.runner.git_state',
                   return_value=('abc123', False)):
            response = self.client.post(
                '/api/evaluation/run', headers=self.headers,
                json={'split': 'heldout', 'case_ids': ['H01']})
        self.assertEqual(response.status_code, 400)
        self.assertIn('clean', response.json['error'])

    def test_eval_page_has_run_form_and_tables(self):
        with self.client.get('/evaluation') as response:
            page = response.text
        for marker in ('name="split"', 'id="eval-cases"',
                       'id="eval-max-tokens"', 'id="run-evaluation"',
                       'id="eval-progress"', 'id="eval-runs"',
                       'id="eval-case-rows"',
                       'Select a scored run to see its score summary'):
            self.assertIn(marker, page)
        with self.client.get('/static/app.js') as response:
            script = response.text
        for marker in ('loadEval', 'renderEvalCases', 'startEval',
                       '/api/evaluation/run'):
            self.assertIn(marker, script)
        self.assertNotIn('innerHTML', script)


class RunnerStopTests(RunnerBase):
    def prepare(self, **kwargs):
        kwargs.setdefault('split', 'dev')
        kwargs.setdefault('manifest_path', self.manifest)
        kwargs.setdefault('results_dir', self.results)
        run, _selected, _base = runner.prepare_run(**kwargs)
        return run

    def test_stop_between_cases(self):
        self.fake_agent({'analyze': ['draft'], 'verify': ['passed']})
        run = self.prepare(case_ids=['T01', 'T02'])
        run_id = run['run_id']
        events = []

        def emit(event):
            events.append(event)
            if event['phase'] == 'done (completed)':
                path = self.results / run_id / 'run.json'
                data = json.loads(path.read_text(encoding='utf-8'))
                data['stop_requested'] = True
                path.write_text(json.dumps(data), encoding='utf-8')

        out = runner.run_prepared(run_id, self.results, self.manifest,
                                  emit=emit)
        self.assertEqual(out['status'], 'stopped')
        self.assertFalse(out['stop_requested'])
        first = self.case_record(run_id, 'T01')
        self.assertEqual(first['outcome'], 'completed')
        second = self.case_record(run_id, 'T02')
        self.assertEqual(second['outcome'], 'not_run_stopped')
        self.assertTrue(second['finished'])
        phases = [event['phase'] for event in events]
        self.assertIn('not run (stopped)', phases)
        self.assertEqual([kind for kind, *_ in self.calls],
                         ['analyze', 'verify'])

    def _circuit_probe(self, env_value):
        seen = {}
        state = {'reports': 0, 'verifies': 0}

        def analyze(live_id):
            seen['check'] = os.environ.get('AGENT_CIRCUIT_CHECK')
            return self._apply(live_id, 'draft', state)

        run = self.prepare(case_ids=['T01'])
        _version, entries, base = runner.load_manifest(self.manifest)
        entry = [item for item in entries if item['id'] == 'T01'][0]
        with patch.dict(os.environ):
            if env_value is None:
                os.environ.pop('AGENT_CIRCUIT_CHECK', None)
            else:
                os.environ['AGENT_CIRCUIT_CHECK'] = env_value
            with patch('agent.loop.run_agent', side_effect=analyze):
                with patch('verification.service.verify_case',
                           side_effect=RuntimeError('no verify here')):
                    runner.run_case(entry, base,
                                    self.results / run['run_id'],
                                    run['run_id'], 'dev')
            after = os.environ.get('AGENT_CIRCUIT_CHECK')
        return seen.get('check'), after

    def test_runner_disables_circuit_check(self):
        during, after = self._circuit_probe(None)
        self.assertEqual(during, 'false')
        self.assertIsNone(after)

    def test_runner_disables_circuit_check_when_set(self):
        during, after = self._circuit_probe('true')
        self.assertEqual(during, 'false')
        self.assertEqual(after, 'true')


if __name__ == '__main__':
    unittest.main()
