"""Step 78: tool cut-off UI follow-ups. Live eval status, local times,
auto-score. Offline only; node probes use stubbed globals."""
import json
import os
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None


def _function(script, name):
    match = re.search(r'^(async function|function) %s\(.*$' % name,
                      script, re.M)
    assert match is not None, name
    return match.group(0)


def _node_probe(probe, env=None):
    proc = subprocess.run(['node', '--input-type=module', '-e', probe],
                          capture_output=True, text=True, timeout=30,
                          env=env)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


class ProgressLiveCaseTests(Step75Page):
    def run_payload(self, runs, active, cases):
        with patch('evaluation.runner.list_runs', return_value=runs), \
             patch('evaluation.runner.active_run', return_value=active), \
             patch('ui.app.list_cases', return_value=cases):
            with self.client.get('/api/evaluation') as response:
                return response.json

    def test_progress_carries_current_live_case(self):
        run = {'run_id': 'run-1', 'cases': ['D09'], 'case_rows': [],
               'progress': {'index': 1, 'total': 1, 'case_id': 'D09',
                            'phase': 'analyzing',
                            'message': 'case 1 of 1: D09 analyzing'}}
        live = {'id': 'live-9', 'evaluation': {'run_id': 'run-1',
                                               'case_id': 'D09'}}
        body = self.run_payload([run], 'run-1', [live])
        self.assertEqual(body['runs'][0]['progress']['live_case_id'],
                         'live-9')

    def test_missing_live_case_fails_open(self):
        run = {'run_id': 'run-1', 'cases': ['D09'], 'case_rows': [],
               'progress': {'index': 1, 'total': 1, 'case_id': 'D09',
                            'phase': 'analyzing',
                            'message': 'case 1 of 1: D09 analyzing'}}
        body = self.run_payload([run], 'run-1', [])
        self.assertNotIn('live_case_id', body['runs'][0]['progress'])
        idle = dict(run, run_id='run-2', progress={})
        body = self.run_payload([idle], None, [])
        self.assertEqual(body['runs'][0]['progress'], {})


class LiveStatusTests(Step75Page):
    def test_status_line_markers(self):
        script = self.asset('app.js')
        for marker in ('setEvalRunning', 'renderEvalLive', 'evalLiveText',
                       'setLabelWithDot', "'spinner'",
                       "'/api/cases/'+", 'live_case_id',
                       "'Case '", "' of '", 'workingText(live)',
                       'setTimeout(()=>guard(loadEval),2000)'):
            self.assertIn(marker, script)
        page = self.page('/evaluation')
        self.assertIn('id="eval-progress" class="statusline"', page)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_live_text_with_node(self):
        script = self.asset('app.js')
        parts = [_function(script, name) for name in
                 ('friendlyModel', 'fmtNum', 'workingText', 'evalLiveText')]
        probe = ('\n'.join(parts) +
                 '\nconst prog={index:1,total:1,case_id:"D09",'
                 'message:"case 1 of 1: D09 analyzing"};'
                 '\nconst busy={activity:{phase:"investigating",turn:3,'
                 'model:"muse-spark-1.3"},job_active:true,status:"running",'
                 'budget:{limit:30},turns:[{usage:{total_tokens:7100},'
                 'duration_s:6.2}]};'
                 '\nconst checking={activity:{phase:"verifying",'
                 'model:"muse-wonder-1.0",step:"blind image reading"},'
                 'job_active:true,status:"running"};'
                 '\nconsole.log(JSON.stringify(['
                 'evalLiveText(prog,busy),evalLiveText(prog,checking),'
                 'evalLiveText(prog,null)]));')
        self.assertEqual(
            json.loads(_node_probe(probe).splitlines()[0]),
            ['Case 1 of 1 · D09 · Muse Spark analyzing · turn 3 of 30 in this round · '
             'last turn 7,100 tokens in 6.2 s',
             'Case 1 of 1 · D09 · Muse Wonder verifying · '
             'blind image reading',
             'case 1 of 1: D09 analyzing'])


class LocalDateTests(Step75Page):
    def test_local_date_markers(self):
        script = self.asset('app.js')
        for marker in ('function runDate(r)', 'Date.parse',
                       'getHours', 'getMinutes', ':00Z'):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_offset_converts_to_local(self):
        script = self.asset('app.js')
        probe = (_function(script, 'fmtDate') + '\n' +
                 _function(script, 'runDate') + '\n' +
                 _function(script, 'runDateWords') +
                 '\nconsole.log(runDateWords('
                 "{started_at:'2026-11-03T22:51:00+06:00',"
                 "run_id:'dev-20261103-165105-455f0c86'}));")
        out = _node_probe(probe, env={**os.environ, 'TZ': 'UTC'})
        self.assertEqual(out.strip(), '3 Nov 2026, 16:51')


class AutoScoreTests(Step75Page):
    def test_auto_score_markers(self):
        script = self.asset('app.js')
        for marker in ('needsAutoScore', 'maybeAutoScore', 'markScoring',
                       'autoScoreSweep', 'evalAutoScored',
                       "'Scoring…'", "'run-scoring chip'",
                       'Score now (compare with answer keys)',
                       'data-run', 'guard(autoScoreSweep)'):
            self.assertIn(marker, script)
        self.assertNotIn('Score this run', script)
        css = self.asset('style.css')
        self.assertIn('.run-scoring', css)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_exactly_one_score_request(self):
        script = self.asset('app.js')
        probe = ('global.evalAutoScored={};global.evalScoresCache={};'
                 'global.markScoring=()=>{};let calls=0;'
                 'global.api=async()=>{calls++};\n' +
                 _function(script, 'needsAutoScore') + '\n' +
                 _function(script, 'maybeAutoScore') +
                 '\n(async()=>{const run={run_id:"r1",status:"finished"};'
                 '\nconst first=await maybeAutoScore(run);'
                 '\nconst second=await maybeAutoScore(run);'
                 '\nconst scored=await maybeAutoScore('
                 '{run_id:"r2",status:"finished",scores:{}});'
                 '\nconst running=await maybeAutoScore('
                 '{run_id:"r3",status:"running"});'
                 '\nconsole.log(JSON.stringify('
                 '[first,second,scored,running,calls]))})();')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         [True, False, False, False, 1])


if __name__ == '__main__':
    unittest.main()
