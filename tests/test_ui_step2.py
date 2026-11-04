"""Milestone 7 step 2: graph-version + simulation-data routes, new JS, page.

Crafted graphs and simulation files only; no network, no ngspice.
"""
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext
from tests.test_loop import graph_v1
from ui.app import app

SIM_KEYS = {'sim_id', 'graph_version', 'analysis', 'status', 'measurements',
            'independent_check', 'assumptions', 'scale', 'vectors'}


def graph_with_sources():
    graph = graph_v1(note='with sources')
    graph['components'] = list(graph['components']) + [
        {'id': 'V1', 'type': 'voltage_source', 'value': 12, 'unit': 'V',
         'nodes': ['n1', 'n0'], 'evidence_ids': [], 'origin': 'drawn',
         'model': None, 'notes': ''},
        {'id': 'I1', 'type': 'current_source', 'value': 0.001, 'unit': 'A',
         'nodes': ['n1', 'n0'], 'evidence_ids': [], 'origin': 'drawn',
         'model': None, 'notes': ''},
    ]
    return graph


class Step2Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()
        self.h = {'X-Draw2Verify': 'local-ui'}

    def make_case(self, graph=None):
        case = progress.create('Explain the divider circuit')
        ctx = ToolContext(case['id'])
        registry.dispatch('update_graph', ctx,
                          {'graph': graph or graph_v1()})
        return case, ctx

    def write_sim(self, case_id, sim_id, record, samples):
        sim_dir = ToolContext(case_id).resolve('simulations', sim_id)
        sim_dir.mkdir(parents=True, exist_ok=True)
        (sim_dir / 'result.json').write_text(json.dumps(record),
                                             encoding='utf-8')
        (sim_dir / 'samples.json').write_text(json.dumps(samples),
                                              encoding='utf-8')

    def record(self, sim_id, analysis, status='completed'):
        return {'sim_id': sim_id, 'graph_version': 1,
                'analysis': analysis, 'status': status,
                'measurements': {'V(n1)': {'value': 12.0, 'unit': 'V'}},
                'independent_check': {'status': 'compared'},
                'assumptions': []}


class GraphRouteTests(Step2Case):
    def test_graph_version_ok(self):
        case, _ctx = self.make_case()
        response = self.client.get('/api/cases/%s/graphs/1' % case['id'])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['version'], 1)
        self.assertEqual(response.json['components'][0]['id'], 'R1')

    def test_graph_version_404_when_missing(self):
        case, _ctx = self.make_case()
        root = '/api/cases/%s/graphs' % case['id']
        self.assertEqual(self.client.get(root + '/99').status_code, 404)
        missing = '0' * 32
        self.assertEqual(
            self.client.get('/api/cases/%s/graphs/1' % missing).status_code,
            404)

    def test_graph_version_bad_version(self):
        case, _ctx = self.make_case()
        root = '/api/cases/%s/graphs' % case['id']
        for bad in ('nope', '0', '-1', '1x', 'v1'):
            with self.subTest(bad=bad):
                self.assertEqual(self.client.get(root + '/' + bad).status_code,
                                 404)


class SimRouteTests(Step2Case):
    def test_sim_ok_tran(self):
        case, _ctx = self.make_case()
        sim_id = 'a' * 16
        analysis = {'type': 'tran', 'step': 1e-06, 'stop': 4e-06,
                    'probes': ['n1']}
        self.write_sim(case['id'], sim_id, self.record(sim_id, analysis),
                       {'analysis': 'tran',
                        'scale': {'name': 'time',
                                  'values': [0.0, 1e-06, 2e-06, 3e-06, 4e-06]},
                        'data': {'V(n1)': {'unit': 'V', 'values': [0.0, 3.0,
                                                                  6.0, 9.0,
                                                                  12.0]}}})
        response = self.client.get('/api/cases/%s/simulations/%s'
                                   % (case['id'], sim_id))
        self.assertEqual(response.status_code, 200)
        body = response.json
        self.assertEqual(set(body), SIM_KEYS)
        self.assertEqual(body['sim_id'], sim_id)
        self.assertEqual(body['graph_version'], 1)
        self.assertEqual(body['status'], 'completed')
        self.assertEqual(body['scale']['name'], 'time')
        self.assertEqual(body['scale']['unit'], 's')
        self.assertEqual(body['scale']['values'],
                         [0.0, 1e-06, 2e-06, 3e-06, 4e-06])
        self.assertEqual(body['vectors']['V(n1)']['unit'], 'V')
        self.assertEqual(body['vectors']['V(n1)']['values'],
                         [0.0, 3.0, 6.0, 9.0, 12.0])

    def test_sim_404_when_missing(self):
        case, _ctx = self.make_case()
        self.assertEqual(self.client.get(
            '/api/cases/%s/simulations/%s' % (case['id'], 'b' * 16)
        ).status_code, 404)
        missing = '0' * 32
        self.assertEqual(self.client.get(
            '/api/cases/%s/simulations/%s' % (missing, 'b' * 16)
        ).status_code, 404)

    def test_sim_invalid_id_rejected(self):
        case, _ctx = self.make_case()
        root = '/api/cases/%s/simulations' % case['id']
        for bad in ('xyz', 'a' * 15, 'a' * 17, 'A' * 16, 'g' * 16,
                    'a' * 8 + '-' + 'b' * 7):
            with self.subTest(bad=bad):
                self.assertEqual(self.client.get(root + '/' + bad).status_code,
                                 400)
        # Path traversal never reaches the handler (Flask normalizes it).
        self.assertEqual(
            self.client.get(root + '/../escape').status_code, 404)

    def test_downsampling_cap_keeps_first_last_min_max(self):
        case, _ctx = self.make_case()
        sim_id = 'c' * 16
        n = 5000
        scale = [i * 1e-06 for i in range(n)]
        first = [2.0 * t for t in scale]
        first[1000] = -500.0
        first[3000] = 999.0
        second = [1.0 - t for t in scale]
        analysis = {'type': 'tran', 'step': 1e-06, 'stop': scale[-1],
                    'probes': ['n1', 'n0']}
        self.write_sim(case['id'], sim_id, self.record(sim_id, analysis),
                       {'analysis': 'tran',
                        'scale': {'name': 'time', 'values': scale},
                        'data': {'V(n1)': {'unit': 'V', 'values': first},
                                 'V(n0)': {'unit': 'V', 'values': second}}})
        body = self.client.get('/api/cases/%s/simulations/%s'
                               % (case['id'], sim_id)).json
        got_scale = body['scale']['values']
        got_first = body['vectors']['V(n1)']['values']
        got_second = body['vectors']['V(n0)']['values']
        self.assertLessEqual(len(got_scale), 2000)
        self.assertLessEqual(len(got_first), 2000)
        self.assertEqual(len(got_scale), len(got_first))
        self.assertEqual(len(got_scale), len(got_second))
        self.assertEqual(got_scale[0], scale[0])
        self.assertEqual(got_scale[-1], scale[-1])
        self.assertEqual(min(got_first), -500.0)
        self.assertEqual(max(got_first), 999.0)
        for pos, (time, value) in enumerate(zip(got_scale, got_second)):
            with self.subTest(pos=pos):
                self.assertEqual(value, 1.0 - time)

    def test_ac_magnitude_and_phase(self):
        case, _ctx = self.make_case()
        sim_id = 'd' * 16
        analysis = {'type': 'ac', 'source': 'V1', 'start_hz': 1.0,
                    'stop_hz': 10.0, 'points_per_decade': 1,
                    'probes': ['n1']}
        self.write_sim(case['id'], sim_id, self.record(sim_id, analysis),
                       {'analysis': 'ac',
                        'scale': {'name': 'frequency', 'values': [1.0, 10.0]},
                        'data': {'V(n1)': {'unit': 'V', 'values': [[3.0, 4.0],
                                                                  [0.0, -2.0]]}}})
        body = self.client.get('/api/cases/%s/simulations/%s'
                               % (case['id'], sim_id)).json
        self.assertEqual(body['scale']['name'], 'frequency')
        self.assertEqual(body['scale']['unit'], 'Hz')
        entry = body['vectors']['V(n1)']
        self.assertEqual(set(entry), {'unit', 'magnitude', 'phase'})
        self.assertEqual(entry['magnitude'], [5.0, 2.0])
        self.assertAlmostEqual(entry['phase'][0],
                               math.degrees(math.atan2(4.0, 3.0)))
        self.assertAlmostEqual(entry['phase'][1], -90.0)

    def test_never_returns_file_paths(self):
        case, _ctx = self.make_case()
        sim_id = 'e' * 16
        record = self.record(sim_id, {'type': 'op'})
        record.update({'graph_sha256': 'f' * 64, 'ngspice_version': '47',
                       'reason': None, 'created_at': '2026-11-01T00:00:00',
                       'artifacts': {'netlist': 'netlist.cir',
                                     'log': 'ngspice.log',
                                     'raw': 'output.raw',
                                     'samples': 'samples.json'},
                       'log_excerpt': 'note'})
        self.write_sim(case['id'], sim_id, record,
                       {'analysis': 'op',
                        'scale': {'name': 'temp-sweep', 'values': [27.0]},
                        'data': {'V(n1)': {'unit': 'V', 'values': [12.0]}}})
        body = self.client.get('/api/cases/%s/simulations/%s'
                               % (case['id'], sim_id)).json
        self.assertEqual(set(body), SIM_KEYS)
        blob = json.dumps(body)
        for banned in ('netlist.cir', 'ngspice.log', 'output.raw',
                       'samples.json', 'runtime', 'sha256', '.cir', '.raw',
                       str(ToolContext(case['id']).case_dir)):
            self.assertNotIn(banned, blob)

    def test_dc_scale_unit_from_source_type(self):
        case, _ctx = self.make_case(graph_with_sources())
        root = '/api/cases/%s/simulations' % case['id']
        for sim_id, source, unit in (('f0' * 8, 'V1', 'V'),
                                     ('0f' * 8, 'I1', 'A')):
            analysis = {'type': 'dc', 'source': source, 'start': 0.0,
                        'stop': 1.0, 'step': 1.0, 'probes': ['n1']}
            self.write_sim(case['id'], sim_id, self.record(sim_id, analysis),
                           {'analysis': 'dc',
                            'scale': {'name': 'v-sweep', 'values': [0.0, 1.0]},
                            'data': {'V(n1)': {'unit': 'V',
                                               'values': [0.0, 1.0]}}})
            with self.subTest(source=source):
                body = self.client.get(root + '/' + sim_id).json
                self.assertEqual(body['scale']['name'], source)
                self.assertEqual(body['scale']['unit'], unit)

    def test_op_scale_and_failed_sim_empty(self):
        case, _ctx = self.make_case()
        root = '/api/cases/%s/simulations' % case['id']
        op_id = '1' * 16
        self.write_sim(case['id'], op_id, self.record(op_id, {'type': 'op'}),
                       {'analysis': 'op',
                        'scale': {'name': 'temp-sweep', 'values': [27.0]},
                        'data': {'V(n1)': {'unit': 'V', 'values': [12.0]}}})
        op = self.client.get(root + '/' + op_id).json
        self.assertEqual(op['scale']['name'], 'point')
        self.assertEqual(op['scale']['unit'], '')
        failed_id = '2' * 16
        self.write_sim(case['id'], failed_id,
                       self.record(failed_id, {'type': 'tran'}, status='failed'),
                       {'analysis': 'tran',
                        'scale': {'name': None, 'values': []}, 'data': {}})
        failed = self.client.get(root + '/' + failed_id).json
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['scale']['values'], [])
        self.assertEqual(failed['vectors'], {})


class Step2PageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_page_loads(self):
        for path in ('/', '/evaluation', '/static/app.js',
                     '/static/schematic.js', '/static/plots.js',
                     '/static/style.css'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)

    def test_new_scripts_have_no_inner_html(self):
        for path in ('/static/schematic.js', '/static/plots.js'):
            with self.client.get(path) as response:
                self.assertNotIn('innerHTML', response.text)

    def test_step2_structure_present(self):
        with self.client.get('/') as response:
            page = response.text
        for marker in ('Compare designs', 'id="compare-cols"',
                       'id="compare-sch-a"', 'id="compare-sch-b"',
                       'id="compare-diff"', 'id="compare-plot"',
                       'id="plot-sim"', 'id="plot"',
                       '/static/schematic.js', '/static/plots.js',
                       'No alternative was proposed.'):
            self.assertIn(marker, page)
        self.assertNotIn('Plots come in Milestone 7', page)


class HistoryClickTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def script(self):
        with self.client.get('/static/app.js') as response:
            return response.text

    def test_no_deferred_handler_wrapper(self):
        # Regression: loadHistory() once assigned a click handler that only
        # returned a function, so saved investigations never opened.
        self.assertNotIn('(()=>id=>', self.script())

    def test_sidebar_click_calls_render(self):
        self.assertIn(
            "b.onclick=()=>guard(async()=>render(await "
            "api('/api/cases/'+c.id)));",
            self.script())


if __name__ == '__main__':
    unittest.main()
