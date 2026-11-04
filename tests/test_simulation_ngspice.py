"""Integration tests that run real ngspice.

Skipped automatically when ngspice is not configured (NGSPICE_PATH unset).
Never prints the configured path.
"""
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from agent_kit import settings
from agent_kit.errors import ConfigError
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext
from simulation import ngspice as ngspicelib


def comp(cid, ctype, value, unit, n0, n1, origin='drawn', model=None):
    return {'id': cid, 'type': ctype, 'value': value, 'unit': unit,
            'nodes': [n0, n1], 'evidence_ids': [], 'origin': origin,
            'model': model, 'notes': ''}


def make_graph(components):
    return {'created_by': 'agent', 'note': 't',
            'nodes': [{'id': 'n1', 'labels': []}, {'id': 'out', 'labels': []},
                      {'id': 'n0', 'labels': []}],
            'ground_node': 'n0', 'components': components,
            'assumptions': [], 'uncertainties': []}


def rc_graph():
    return make_graph([
        comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 1, 'kohm', 'n1', 'out'),
        comp('C1', 'capacitor', 1, 'uF', 'out', 'n0'),
    ])


def divider_graph():
    return make_graph([
        comp('V1', 'voltage_source', 12, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 1, 'kohm', 'n1', 'out'),
        comp('R2', 'resistor', 2, 'kohm', 'out', 'n0'),
    ])


def led_graph():
    return make_graph([
        comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 220, 'ohm', 'n1', 'out'),
        comp('D1', 'led', None, '', 'out', 'n0', model='LED_RED_GENERIC'),
    ])


def series_led_graph():
    return make_graph([
        comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 150, 'ohm', 'n1', 'out'),
        comp('D1', 'led', None, '', 'out', 'n0', model='LED_RED_GENERIC'),
    ])


def parallel_led_graph():
    return make_graph([
        comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 100, 'ohm', 'n1', 'out'),
        comp('D1', 'led', None, '', 'out', 'n0', model='LED_RED_GENERIC'),
        comp('D2', 'led', None, '', 'out', 'n0', model='LED_RED_GENERIC'),
    ])


def small_diode_graph():
    return make_graph([
        comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 1000, 'ohm', 'n1', 'out'),
        comp('D1', 'diode', None, '', 'out', 'n0', model='1N4148'),
    ])


def reversed_diode_graph():
    return make_graph([
        comp('V1', 'voltage_source', 5, 'V', 'n1', 'n0'),
        comp('R1', 'resistor', 1000, 'ohm', 'n1', 'out'),
        comp('D1', 'diode', None, '', 'n0', 'out', model='1N4148'),
    ])


def current_led_graph(model):
    graph = make_graph([
        comp('I1', 'current_source', 0.02, 'A', 'n0', 'out'),
        comp('D1', 'led', None, '', 'out', 'n0', model=model),
    ])
    graph['nodes'] = [{'id': 'out', 'labels': []},
                      {'id': 'n0', 'labels': []}]
    return graph


class NgspiceCase(unittest.TestCase):
    def setUp(self):
        try:
            settings.ngspice_path()
        except ConfigError:
            self.skipTest('ngspice not configured (NGSPICE_PATH unset)')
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


class NgspiceIntegrationTests(NgspiceCase):
    def test_loaded_divider_op_matches_physics(self):
        self.save_graph(divider_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        self.assertAlmostEqual(result['measurements']['V(out)']['value'], 8.0,
                               places=4)
        self.assertAlmostEqual(result['measurements']['I(V1)']['value'], -0.004,
                               places=6)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_rc_lowpass_ac_3db_near_analytic(self):
        self.save_graph(rc_graph())
        result = self.simulate(1, {'type': 'ac', 'source': 'V1', 'start_hz': 1,
                                   'stop_hz': 1e6, 'points_per_decade': 20})
        self.assertEqual(result['status'], 'completed')
        corner = 1 / (2 * math.pi * 1000 * 1e-6)
        measured = result['measurements']['V(out)']['f3db_hz']
        self.assertIsNotNone(measured)
        self.assertAlmostEqual(measured, corner, delta=corner * 0.05)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_rc_step_transient_final_value(self):
        self.save_graph(rc_graph())
        result = self.simulate(1, {'type': 'tran', 'step': 1e-5, 'stop': 5e-2,
                                   'stimulus': {'V1': {'kind': 'step', 'v0': 0,
                                                       'v1': 5, 'delay': 0,
                                                       'rise': 1e-9}}})
        self.assertEqual(result['status'], 'completed')
        final = result['measurements']['V(out)']['final']
        self.assertAlmostEqual(final, 5.0, delta=0.01)
        settled_i = result['measurements']['I(R1)']['final']
        self.assertAlmostEqual(settled_i, 0.0, delta=1e-4)
        settled_c = result['measurements']['I(C1)']['final']
        self.assertAlmostEqual(settled_c, 0.0, delta=1e-4)
        self.assertEqual(result['independent_check']['status'], 'compared')
        self.assertTrue(result['independent_check']['agree'])

    def test_led_op_compared_with_physics(self):
        self.save_graph(led_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        volts = result['measurements']['V(out)']['value']
        self.assertGreater(volts, 1.5)
        self.assertLess(volts, 2.5)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_blue_led_forward_voltage(self):
        self.save_graph(current_led_graph('LED_BLUE_GENERIC'))
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        volts = result['measurements']['V(out)']['value']
        self.assertAlmostEqual(volts, 3.0, delta=0.1)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_white_led_forward_voltage(self):
        self.save_graph(current_led_graph('LED_WHITE_GENERIC'))
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        volts = result['measurements']['V(out)']['value']
        self.assertAlmostEqual(volts, 3.1, delta=0.1)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_led_dc_sweep_compared_with_physics(self):
        self.save_graph(series_led_graph())
        result = self.simulate(1, {'type': 'dc', 'source': 'V1',
                                   'start': 0, 'stop': 5, 'step': 0.5})
        self.assertEqual(result['status'], 'completed')
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertEqual(check['detail'], 'dc_full_sweep')
        self.assertTrue(check['agree'])

    def test_parallel_leds_compared_with_physics(self):
        self.save_graph(parallel_led_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_1n4148_op_compared_with_physics(self):
        self.save_graph(small_diode_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_reversed_diode_op_compared_with_physics(self):
        self.save_graph(reversed_diode_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_current_source_op(self):
        graph = make_graph([
            comp('I1', 'current_source', 0.002, 'A', 'n0', 'n1'),
            comp('R1', 'resistor', 1, 'kohm', 'n1', 'n0'),
        ])
        graph['nodes'] = [{'id': 'n1', 'labels': []},
                          {'id': 'n0', 'labels': []}]
        self.save_graph(graph)
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        self.assertAlmostEqual(result['measurements']['V(n1)']['value'], 2.0,
                               places=4)
        self.assertEqual(result['independent_check']['status'], 'compared')
        self.assertTrue(result['independent_check']['agree'])

    def test_divider_dc_sweep(self):
        self.save_graph(divider_graph())
        result = self.simulate(1, {'type': 'dc', 'source': 'V1', 'start': 0,
                                   'stop': 12, 'step': 6})
        self.assertEqual(result['status'], 'completed')
        sweep = result['measurements']['V(out)']
        self.assertAlmostEqual(sweep['final'], 8.0, places=4)
        self.assertAlmostEqual(sweep['min'], 0.0, places=6)
        sweep_i = result['measurements']['I(R1)']
        self.assertAlmostEqual(sweep_i['final'], 0.004, places=6)
        self.assertAlmostEqual(sweep_i['min'], 0.0, places=6)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])

    def test_device_currents_resistor_and_led(self):
        self.save_graph(led_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        meas = result['measurements']
        self.assertEqual(meas['I(R1)']['unit'], 'A')
        self.assertEqual(meas['I(D1)']['unit'], 'A')
        i_r1 = meas['I(R1)']['value']
        i_d1 = meas['I(D1)']['value']
        self.assertGreater(i_r1, 0.0)
        self.assertGreater(i_d1, 0.0)
        self.assertAlmostEqual(i_r1, i_d1, delta=i_r1 * 0.02)
        vout = meas['V(out)']['value']
        self.assertAlmostEqual(i_r1, (5.0 - vout) / 220.0, places=9)
        samples = json.loads(
            (self.ctx.case_dir / 'simulations' / result['sim_id']
             / 'samples.json').read_text(encoding='utf-8'))
        self.assertEqual(samples['data']['I(R1)']['values'], [i_r1])
        self.assertEqual(samples['data']['I(D1)']['values'], [i_d1])

    def test_device_currents_compared_with_physics(self):
        self.save_graph(divider_graph())
        result = self.simulate(1, {'type': 'op'})
        self.assertEqual(result['status'], 'completed')
        meas = result['measurements']
        self.assertAlmostEqual(meas['I(R1)']['value'], 0.004, places=6)
        self.assertAlmostEqual(meas['I(R2)']['value'], 0.004, places=6)
        check = result['independent_check']
        self.assertEqual(check['status'], 'compared')
        self.assertTrue(check['agree'])
        self.assertTrue(check['probes']['I(R1)']['agree'])
        self.assertTrue(check['probes']['I(R2)']['agree'])

    def test_broken_netlist_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = ngspicelib.run(
                'Broken\nX1 1 0 BOGUS_SUBCKT\n.end\n', tmp)
        self.assertEqual(outcome['status'], 'failed')
        self.assertTrue(outcome['log_excerpt'])

    def test_reuse_returns_reused_true(self):
        self.save_graph(divider_graph())
        first = self.simulate(1, {'type': 'op'})
        self.assertEqual(first['status'], 'completed')
        second = self.simulate(1, {'type': 'op'})
        self.assertTrue(second['reused'])
        self.assertEqual(first['created_at'], second['created_at'])
        self.assertEqual(first['sim_id'], second['sim_id'])


if __name__ == '__main__':
    unittest.main()
