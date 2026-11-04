"""Offline simulation tests. ngspice is never spawned here."""
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import graph as graphlib
from agent_kit import progress
from agent_kit import settings
from agent_kit.errors import ConfigError
from agent_kit.tools import registry
from agent_kit.tools import run_simulation as runsimlib
from agent_kit.tools.context import ToolContext, ToolError
from simulation import netlist as netlistlib
from simulation import ngspice as ngspicelib
from simulation import physics as physicslib


def comp(cid, ctype, value, unit, n0, n1, origin='drawn', model=None):
    return {'id': cid, 'type': ctype, 'value': value, 'unit': unit,
            'nodes': [n0, n1], 'evidence_ids': [], 'origin': origin,
            'model': model, 'notes': ''}


def make_graph(components, created_by='agent', note='t', nodes=None,
               ground='n0', assumptions=None, uncertainties=None):
    if nodes is None:
        nodes = [{'id': 'n1', 'labels': []}, {'id': 'out', 'labels': []},
                 {'id': 'n0', 'labels': []}]
    return {'created_by': created_by, 'note': note, 'nodes': nodes,
            'ground_node': ground, 'components': components,
            'assumptions': assumptions or [], 'uncertainties': uncertainties or []}


def divider_graph():
    return make_graph([
        comp('V1', 'voltage_source', 12, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 1, 'kohm', 'n1', 'out'),
        comp('R2', 'resistor', 2, 'kohm', 'out', 'n0'),
    ])


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.case = progress.create('Simulate this')
        self.ctx = ToolContext(self.case['id'])

    def save_graph(self, graph):
        return registry.dispatch('update_graph', self.ctx, {'graph': graph})

    def simulate(self, version, analysis):
        return registry.dispatch('run_simulation', self.ctx,
                                 {'graph_version': version, 'analysis': analysis})


class NetlistTests(unittest.TestCase):
    def test_deterministic(self):
        graph = divider_graph()
        analysis = {'type': 'dc', 'source': 'V1', 'start': 0, 'stop': 12,
                    'step': 0.1}
        first = netlistlib.build_netlist(graph, analysis)
        clone = json.loads(json.dumps(graph))
        reordered = {'step': 0.1, 'stop': 12, 'start': 0, 'source': 'V1',
                     'type': 'dc'}
        self.assertEqual(first, netlistlib.build_netlist(clone, reordered))

    def test_plain_float_units(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 4.7, 'kohm', 'n1', 'out'),
            comp('L1', 'inductor', 10, 'mH', 'out', 'n0'),
            comp('R2', 'resistor', 2.2, 'Mohm', 'n1', 'n0'),
            comp('C1', 'capacitor', 100, 'µF', 'out', 'n0'),
        ])
        text = netlistlib.build_netlist(graph, {'type': 'op'})
        for token in ('4700.0', '0.01', '2200000.0'):
            self.assertIn(token, text)
        cap_line = next(line for line in text.splitlines()
                        if line.startswith('C1 '))
        self.assertAlmostEqual(float(cap_line.split()[-1]), 1e-4)
        for unit in ('kohm', 'mH', 'Mohm', 'µF'):
            self.assertNotIn(unit, text)

    def test_ground_mapping_and_polarity(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'diode', None, '', 'n1', 'out', model='1N4148'),
            comp('R1', 'resistor', 100, 'ohm', 'out', 'n0'),
        ])
        text = netlistlib.build_netlist(graph, {'type': 'op'})
        self.assertIn('V1 n1 0 DC 5.0', text)
        self.assertIn('D1 n1 out D_1N4148', text)
        self.assertIn('.model D_1N4148 D(', text)

    def test_sanitizer_collision_rejected(self):
        graph = make_graph(
            [comp('V1', 'voltage_source', 5, 'V', 'a b', 'n0')],
            nodes=[{'id': 'a b', 'labels': []}, {'id': 'a_b', 'labels': []},
                   {'id': 'n0', 'labels': []}])
        with self.assertRaises(ToolError) as raised:
            netlistlib.build_netlist(graph, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'invalid_name')
        ok_graph = make_graph(
            [comp('R-1', 'resistor', 10, 'ohm', 'a b', 'n0'),
             comp('V1', 'voltage_source', 5, 'V', 'a b', 'n0')],
            nodes=[{'id': 'a b', 'labels': []}, {'id': 'n0', 'labels': []}])
        text = netlistlib.build_netlist(ok_graph, {'type': 'op'})
        self.assertIn('R_1 a_b 0 10.0', text)

    def test_no_directives_possible(self):
        graph = make_graph(
            [comp('.lib x', 'resistor', 10, 'ohm', '.include y', 'n0'),
             comp('V1', 'voltage_source', 5, 'V', '.include y', 'n0')],
            nodes=[{'id': '.include y', 'labels': []}, {'id': 'n0', 'labels': []}])
        text = netlistlib.build_netlist(graph, {'type': 'op'})
        self.assertNotIn('.include', text.lower())
        for line in text.splitlines():
            stripped = line.strip().lower()
            if stripped.startswith('.'):
                self.assertIn(stripped.split()[0],
                              ('.model', '.control', '.endc', '.end'))

    def test_analysis_bounds(self):
        graph = divider_graph()
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'dc', 'source': 'V1', 'start': 12, 'stop': 0,
                 'step': 0.1}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'dc', 'source': 'V1', 'start': 0, 'stop': 12,
                 'step': 1e-6}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'tran', 'step': 1e-9, 'stop': 1.0}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'ac', 'source': 'V1', 'start_hz': 1,
                 'stop_hz': 1e9, 'points_per_decade': 30000}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'dc', 'source': 'R1', 'start': 0, 'stop': 1,
                 'step': 0.1}, graph)

    def test_stimulus_and_probe_validation(self):
        graph = divider_graph()
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'tran', 'step': 1e-5, 'stop': 1e-2,
                 'stimulus': {'R1': {'kind': 'dc'}}}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'tran', 'step': 1e-5, 'stop': 1e-2,
                 'stimulus': {'V1': {'kind': 'pulse', 'v0': 0, 'v1': 5}}}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'op', 'probes': ['nope']}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis(
                {'type': 'op', 'probes': ['I(R1)']}, graph)
        with self.assertRaises(ToolError):
            netlistlib.normalize_analysis({'type': 'op', 'probes': []}, graph)
        norm = netlistlib.normalize_analysis({'type': 'op'}, graph)
        self.assertEqual(norm['probes'], ['n1', 'out', 'n0', 'I(V1)'])

    def test_control_saves_device_vectors(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'diode', None, '', 'n1', 'out', model='1N4148'),
            comp('C1', 'capacitor', 100, 'nF', 'out', 'n0'),
            comp('L1', 'inductor', 10, 'mH', 'out', 'n0'),
        ])
        text = netlistlib.build_netlist(graph, {'type': 'op'})
        self.assertIn('save ', text)
        self.assertIn('@D1[id]', text)
        self.assertIn('@C1[i]', text)
        self.assertIn('@L1[i]', text)
        self.assertTrue(text.index('save ') < text.index('write output.raw'))
        ac_text = netlistlib.build_netlist(
            graph, {'type': 'ac', 'source': 'V1', 'start_hz': 1,
                    'stop_hz': 100, 'points_per_decade': 10})
        self.assertNotIn('@', ac_text)

    def test_unknown_model_rejected(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'led', None, '', 'n1', 'n0', model='NOPE'),
        ])
        with self.assertRaises(ToolError) as raised:
            netlistlib.build_netlist(graph, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'unsupported_model')


class PhysicsTests(unittest.TestCase):
    def test_dc_divider(self):
        solved = physicslib.solve_dc(divider_graph())
        self.assertEqual(solved['status'], 'ok')
        self.assertAlmostEqual(solved['voltages']['out'], 8.0, places=6)
        self.assertAlmostEqual(solved['voltages']['n1'], 12.0, places=6)
        self.assertAlmostEqual(solved['currents']['V1'], -0.004, places=9)
        self.assertAlmostEqual(solved['currents']['R1'], 0.004, places=9)
        self.assertAlmostEqual(solved['currents']['R2'], 0.004, places=9)

    def test_dc_current_source(self):
        graph = make_graph([
            comp('I1', 'current_source', 0.002, 'A', 'n0', 'n1'),
            comp('R1', 'resistor', 1, 'kohm', 'n1', 'n0'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertAlmostEqual(solved['voltages']['n1'], 2.0, places=6)

    def test_dc_inductor_short(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 1, 'kohm', 'n1', 'out'),
            comp('L1', 'inductor', 10, 'mH', 'out', 'n0'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertAlmostEqual(solved['voltages']['out'], 0.0, places=9)

    def test_ac_rc_lowpass_corner(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 1, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 1, 'kohm', 'n1', 'out'),
            comp('C1', 'capacitor', 1, 'uF', 'out', 'n0'),
        ])
        corner = 1 / (2 * math.pi * 1000 * 1e-6)
        solved = physicslib.solve_ac(graph, 'V1', [corner])
        self.assertEqual(solved['status'], 'ok')
        ratio = abs(solved['voltages']['out'][0])
        self.assertAlmostEqual(ratio, 1 / math.sqrt(2), places=5)

    def test_diode_dc_solves_ac_stays_not_applicable(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'diode', None, '', 'n1', 'n0', model='1N4148'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'ok')
        self.assertGreater(solved['currents']['D1'], 0)
        ac = physicslib.solve_ac(graph, 'V1', [100])
        self.assertEqual(ac['status'], 'not_applicable')

    def test_compare_tolerances(self):
        verdicts = physicslib.compare({'a': 1.0, 'b': 1.0}, {'a': 1.0009, 'b': 1.002})
        self.assertTrue(verdicts['a']['agree'])
        self.assertFalse(verdicts['b']['agree'])
        self.assertEqual(verdicts['b']['ngspice'], 1.0)
        verdicts = physicslib.compare({'z': complex(2.5, -0.1)},
                                       {'z': complex(2.5001, -0.1001)})
        self.assertTrue(verdicts['z']['agree'])
        verdicts = physicslib.compare({'v': [1.0, 2.0, 3.0]},
                                       {'v': [1.0, 2.5, 3.0]})
        self.assertFalse(verdicts['v']['agree'])
        self.assertEqual(verdicts['v']['first_mismatch'], 1)
        verdicts = physicslib.compare({'v': [1.0]}, {'v': [1.0, 2.0]})
        self.assertFalse(verdicts['v']['agree'])


REAL_RAW = """Title: Draw2Verify simulation
Date: Sat Oct 31 00:00:00 2026
Plotname: Transient Analysis
Flags: real
No. Variables: 3
No. Points: 2
Variables:
\t0\ttime\ttime
\t1\tv(out)\tvoltage
\t2\ti(v1)\tcurrent
Values:
 0\t0.000000e+00\t0.000000e+00\t-1.000000e-03
 1\t1.000000e-05\t4.999000e+00\t-4.166667e-04
"""

COMPLEX_RAW = """Title: Draw2Verify simulation
Date: Sat Oct 31 00:00:00 2026
Plotname: AC Analysis
Flags: complex
No. Variables: 2
No. Points: 2
Variables:
\t0\tfrequency\tfrequency grid=2
\t1\tv(out)\tvoltage
Values:
 0\t1.000000e+00,0.000000e+00
\t2.500000e+00,0.000000e+00
 1\t1.000000e+01,0.000000e+00
\t2.400000e+00,-1.000000e-01
"""


class DiodePhysicsTests(unittest.TestCase):
    def test_series_led_current(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 150, 'ohm', 'n1', 'out'),
            comp('D1', 'led', None, '', 'out', 'n0',
                 model='LED_RED_GENERIC'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'ok')
        self.assertAlmostEqual(solved['currents']['D1'], 0.020, delta=0.003)
        self.assertAlmostEqual(solved['voltages']['out'], 1.9, delta=0.15)

    def test_parallel_leds_share_current(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 100, 'ohm', 'n1', 'out'),
            comp('D1', 'led', None, '', 'out', 'n0',
                 model='LED_RED_GENERIC'),
            comp('D2', 'led', None, '', 'out', 'n0',
                 model='LED_RED_GENERIC'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'ok')
        first = solved['currents']['D1']
        second = solved['currents']['D2']
        self.assertAlmostEqual(first, second, delta=1e-9)
        self.assertGreater(first, 0.005)
        self.assertAlmostEqual(first + second, 0.030, delta=0.005)

    def test_1n4148_forward(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 1000, 'ohm', 'n1', 'out'),
            comp('D1', 'diode', None, '', 'out', 'n0', model='1N4148'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'ok')
        self.assertAlmostEqual(solved['voltages']['out'], 0.7, delta=0.1)
        self.assertAlmostEqual(solved['currents']['D1'], 0.0043,
                               delta=0.0005)

    def test_reversed_diode_no_current(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 1000, 'ohm', 'n1', 'out'),
            comp('D1', 'diode', None, '', 'n0', 'out', model='1N4148'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'ok')
        self.assertAlmostEqual(solved['currents']['D1'], 0.0, delta=1e-6)
        self.assertAlmostEqual(solved['voltages']['out'], 5.0, delta=0.01)

    def test_breakdown_region_not_applicable(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'led', None, '', 'n0', 'n1',
                 model='LED_RED_GENERIC'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'not_applicable')
        self.assertIn('breakdown not modelled', solved['reason'])
        self.assertNotIn('pass', solved['status'])

    def test_non_convergence_not_applicable(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('R1', 'resistor', 150, 'ohm', 'n1', 'out'),
            comp('D1', 'led', None, '', 'out', 'n0',
                 model='LED_RED_GENERIC'),
        ])
        with patch.object(physicslib, '_NR_MAX_ITER', 1):
            solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'not_applicable')
        self.assertIn('did not converge', solved['reason'])

    def test_inductor_with_diode_not_applicable(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('L1', 'inductor', 0.01, 'H', 'n1', 'out'),
            comp('D1', 'diode', None, '', 'out', 'n0', model='1N4148'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'not_applicable')
        self.assertIn('inductor', solved['reason'])

    def test_unknown_diode_model_fails(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'diode', None, '', 'n1', 'n0', model='NOPE'),
        ])
        solved = physicslib.solve_dc(graph)
        self.assertEqual(solved['status'], 'failed')


class RawParserTests(unittest.TestCase):
    def write_raw(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'output.raw'
        path.write_text(text, encoding='ascii')
        return path

    def test_real_vectors(self):
        parsed = ngspicelib.parse_raw_file(self.write_raw(REAL_RAW))
        self.assertEqual(parsed['scale']['name'], 'time')
        self.assertEqual(parsed['scale']['values'], [0.0, 1e-05])
        self.assertEqual(parsed['vectors']['v(out)'], [0.0, 4.999])
        self.assertEqual(parsed['points'], 2)

    def test_complex_vectors(self):
        parsed = ngspicelib.parse_raw_file(self.write_raw(COMPLEX_RAW))
        self.assertEqual(parsed['vectors']['v(out)'],
                         [complex(2.5, 0.0), complex(2.4, -0.1)])
        self.assertEqual(parsed['scale']['values'],
                         [complex(1.0, 0.0), complex(10.0, 0.0)])

    def test_malformed_raw_rejected(self):
        with self.assertRaises(ngspicelib.RawParseError):
            ngspicelib.parse_raw_file(self.write_raw('not a raw file\n'))
        with self.assertRaises(ngspicelib.RawParseError):
            ngspicelib.parse_raw_file(self.write_raw(REAL_RAW + '9\t1 2 3\n'))


class NgspiceOfflineTests(unittest.TestCase):
    def test_not_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'NGSPICE_PATH': ''}):
                result = ngspicelib.run('netlist', tmp)
            self.assertEqual(result['status'], 'not_configured')
            self.assertTrue((Path(tmp) / 'netlist.cir').is_file())

    def test_missing_binary_failed_without_path_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / 'nope.exe')
            with patch.dict(os.environ, {'NGSPICE_PATH': missing}):
                result = ngspicelib.run('netlist', tmp)
        self.assertEqual(result['status'], 'failed')
        self.assertIn('nope.exe', result['reason'])
        self.assertNotIn(tmp, result['reason'])

    def test_settings_ngspice_path(self):
        with patch.dict(os.environ, {'NGSPICE_PATH': ''}):
            with self.assertRaises(ConfigError) as raised:
                settings.ngspice_path()
            self.assertIn('NGSPICE_PATH', str(raised.exception))
        with patch.dict(os.environ, {'NGSPICE_PATH': '  fake-bin '}):
            self.assertEqual(settings.ngspice_path(), 'fake-bin')


class ToolOfflineTests(TmpCase):
    def test_blocked_graph_refused(self):
        graph = divider_graph()
        graph['components'][1]['nodes'] = ['n1', None]
        self.save_graph(graph)
        with self.assertRaises(ToolError) as raised:
            self.simulate(1, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'blocked')
        self.assertIn('unresolved', str(raised.exception))

    def test_unconnected_node_blocked(self):
        graph = divider_graph()
        graph['nodes'].append({'id': 'stray', 'labels': []})
        blockers = graphlib.simulation_blockers(graph)
        self.assertTrue(any("node 'stray' is unconnected" in item
                            for item in blockers))
        self.save_graph(graph)
        with self.assertRaises(ToolError) as raised:
            self.simulate(1, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'blocked')

    def test_diode_and_led_without_model_blocked(self):
        for ctype in ('diode', 'led'):
            graph = make_graph([
                comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
                comp('D1', ctype, None, '', 'n1', 'n0'),
            ])
            blockers = graphlib.simulation_blockers(graph)
            self.assertTrue(any('has no model' in item for item in blockers),
                            ctype)
        self.save_graph(make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'led', None, '', 'n1', 'n0'),
        ]))
        with self.assertRaises(ToolError) as raised:
            self.simulate(1, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'blocked')

    def test_unknown_model_rejected_via_tool(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'led', None, '', 'n1', 'n0', model='NOPE'),
        ])
        graph['nodes'] = [{'id': 'n1', 'labels': []},
                          {'id': 'n0', 'labels': []}]
        self.save_graph(graph)
        with self.assertRaises(ToolError) as raised:
            self.simulate(1, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'unsupported_model')

    def test_stale_version_refused(self):
        self.save_graph(divider_graph())
        second = divider_graph()
        second['note'] = 'v2'
        self.save_graph(second)
        with self.assertRaises(ToolError) as raised:
            self.simulate(1, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'stale_version')
        with self.assertRaises(ToolError) as raised:
            self.simulate(99, {'type': 'op'})
        self.assertEqual(raised.exception.code, 'unknown_version')

    def test_alternative_does_not_stale(self):
        self.save_graph(divider_graph())
        case = progress.load(self.case['id'])
        case['simulations'] = [{'sim_id': 'x', 'graph_version': 1,
                                'type': 'op', 'status': 'completed',
                                'stale': False}]
        progress.save(case)
        alt = divider_graph()
        alt['created_by'] = 'alternative'
        result = self.save_graph(alt)
        self.assertTrue(any('nothing marked stale' in item
                            for item in result['warnings']))
        case = progress.load(self.case['id'])
        self.assertEqual(case['stale_versions'], [])
        self.assertFalse(case['simulations'][0]['stale'])
        self.assertEqual(case['current_version'], 2)
        third = divider_graph()
        third['note'] = 'v3'
        self.save_graph(third)
        self.assertEqual(progress.load(self.case['id'])['stale_versions'], [1, 2])
        fourth = divider_graph()
        fourth['created_by'] = 'user'
        fourth['note'] = 'v4'
        self.save_graph(fourth)
        self.assertEqual(progress.load(self.case['id'])['stale_versions'],
                         [1, 2, 3])

    def test_not_configured_result(self):
        self.save_graph(divider_graph())
        with patch.dict(os.environ, {'NGSPICE_PATH': ''}):
            result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'not_configured')
        self.assertFalse(result['reused'])
        sim_dir = self.ctx.case_dir / 'simulations' / result['sim_id']
        self.assertTrue((sim_dir / 'netlist.cir').is_file())
        self.assertTrue((sim_dir / 'result.json').is_file())
        self.assertEqual(result['independent_check']['status'], 'skipped')
        entries = progress.load(self.case['id'])['simulations']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['status'], 'not_configured')

    def test_completed_reuse_with_mocked_runner(self):
        self.save_graph(divider_graph())
        canned = {'status': 'completed', 'reason': None,
                  'vectors': {'v(n1)': [12.0], 'v(out)': [8.0], 'v(0)': [0.0],
                              'i(V1)': [-0.004]},
                  'scale': {'name': 'temp-sweep', 'values': [27.0]},
                  'points': 1, 'log_excerpt': ''}
        with patch('simulation.ngspice.run', return_value=canned) as mocked, \
                patch('simulation.ngspice.probe_version',
                      return_value='test-ngspice-1'):
            first = self.simulate(1, {'type': 'op'})
            second = self.simulate(1, {'type': 'op'})
        self.assertEqual(first['status'], 'completed')
        self.assertFalse(first['reused'])
        self.assertEqual(first['measurements']['V(out)']['value'], 8.0)
        self.assertEqual(first['measurements']['I(V1)']['value'], -0.004)
        self.assertEqual(first['measurements']['I(R1)']['value'], 0.004)
        self.assertEqual(first['measurements']['I(R2)']['value'], 0.004)
        self.assertTrue(
            first['independent_check']['probes']['I(R1)']['agree'])
        self.assertEqual(first['independent_check']['status'], 'compared')
        self.assertTrue(first['independent_check']['agree'])
        self.assertTrue(second['reused'])
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(first['created_at'], second['created_at'])
        self.assertEqual(len(progress.load(self.case['id'])['simulations']), 1)

    def test_device_currents_from_saved_vectors(self):
        graph = make_graph([
            comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
            comp('D1', 'diode', None, '', 'n1', 'out', model='1N4148'),
            comp('R1', 'resistor', 100, 'ohm', 'out', 'n0'),
        ])
        node_map, elem_map = netlistlib.spice_maps(graph)
        outcome = {'vectors': {'v(n1)': [5.0], 'v(out)': [0.7],
                               'i(@d1[id])': [0.043]},
                   'scale': {'name': 'v(n1)', 'values': [5.0]},
                   'points': 1}
        found = runsimlib._device_currents(outcome, graph, node_map,
                                           elem_map)
        self.assertEqual(found['I(D1)'],
                         {'unit': 'A', 'values': [0.043]})
        self.assertAlmostEqual(found['I(R1)']['values'][0], 0.007)

    def test_device_currents_need_vectors(self):
        graph = divider_graph()
        node_map, elem_map = netlistlib.spice_maps(graph)
        outcome = {'vectors': {'v(n1)': [12.0]},
                   'scale': {'name': 'v(n1)', 'values': [12.0]},
                   'points': 1}
        with self.assertRaises(KeyError):
            runsimlib._device_currents(outcome, graph, node_map,
                                       elem_map)

    def test_schema_rejects_bad_analysis(self):
        with self.assertRaises(ToolError):
            self.simulate(1, {'type': 'bogus'})
        with self.assertRaises(ToolError):
            self.simulate(1, {'type': 'dc', 'source': 'V1'})
        with self.assertRaises(ToolError):
            registry.dispatch('run_simulation', self.ctx,
                              {'graph_version': 0, 'analysis': {'type': 'op'}})


if __name__ == '__main__':
    unittest.main()
