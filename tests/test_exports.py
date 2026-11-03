"""Milestone 8 step 2: exports for the selected design. No network."""
import csv
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from agent_kit import progress
from agent_kit.tools import registry
from agent_kit.tools.context import ToolContext
from exports import parts_csv, schematic_pdf
from ui.app import app

OP1 = 'a' * 16
AC1 = 'b' * 16
OP2 = 'c' * 16
STALE = 'd' * 16
FAILED = 'e' * 16


def comp(cid, ctype, value, unit, n1, n2, origin='drawn', model=None):
    return {'id': cid, 'type': ctype, 'value': value, 'unit': unit,
            'nodes': [n1, n2], 'evidence_ids': [], 'origin': origin,
            'model': model, 'notes': ''}


def graph(r1_value):
    return {
        'created_by': 'agent', 'note': 'test',
        'nodes': [{'id': 'n1', 'labels': ['+12 V']},
                  {'id': 'out', 'labels': ['OUT']},
                  {'id': 'n0', 'labels': []}],
        'ground_node': 'n0',
        'components': [
            comp('V1', 'voltage_source', 12, 'V', 'n1', 'n0',
                 origin='assumed'),
            comp('R1', 'resistor', r1_value, 'ohm', 'n1', 'out'),
            comp('R2', 'resistor', 2000, 'ohm', 'out', 'n0'),
            comp('C1', 'capacitor', 5, 'nF', 'out', 'n0',
                 origin='user_supplied'),
            comp('D1', 'led', None, '', 'out', 'n0',
                 model='LED_RED_GENERIC'),
        ],
        'assumptions': [{'id': 'A1', 'text': 'Leads have no resistance.',
                         'component_ids': ['V1']}],
        'uncertainties': [],
    }


class ExportCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.client = app.test_client()

    def write_sim(self, case_id, sim_id, record, samples=None,
                  netlist='* test netlist\n', log='test log\n'):
        sim_dir = ToolContext(case_id).resolve('simulations', sim_id)
        sim_dir.mkdir(parents=True, exist_ok=True)
        (sim_dir / 'result.json').write_text(
            json.dumps(record), encoding='utf-8')
        if samples is not None:
            (sim_dir / 'samples.json').write_text(
                json.dumps(samples), encoding='utf-8')
        if netlist is not None:
            (sim_dir / 'netlist.cir').write_text(netlist, encoding='utf-8')
        if log is not None:
            (sim_dir / 'ngspice.log').write_text(log, encoding='utf-8')

    def op_record(self, sim_id, version, measurements):
        return {'sim_id': sim_id, 'graph_version': version,
                'analysis': {'type': 'op'}, 'status': 'completed',
                'measurements': measurements,
                'independent_check': {'status': 'compared'},
                'assumptions': [], 'ngspice_version': 'ngspice-47'}

    def op_samples(self):
        return {'analysis': 'op',
                'scale': {'name': 'temp-sweep', 'values': [27.0]},
                'data': {'V(n1)': {'unit': 'V', 'values': [12.0]}}}

    def make_case(self, selected='original', verification='passed',
                  image_name='my circuit (1).png'):
        case = progress.create('Why does OUT sag under load?')
        case['image_name'] = image_name
        ctx = ToolContext(case['id'])
        registry.dispatch('update_graph', ctx, {'graph': graph(5000)})
        registry.dispatch('update_graph', ctx, {'graph': graph(10000)})
        self.write_sim(
            case['id'], OP1,
            self.op_record(OP1, 1, {'V(n1)': {'value': 12.0, 'unit': 'V'},
                                    'V(out)': {'value': 8.0, 'unit': 'V'},
                                    'V(n0)': {'value': 0.0, 'unit': 'V'}}),
            self.op_samples())
        self.write_sim(
            case['id'], AC1,
            {'sim_id': AC1, 'graph_version': 1,
             'analysis': {'type': 'ac', 'variation': 'dec', 'points': 2,
                          'fstart': 10.0, 'fstop': 1000.0,
                          'probes': ['out']},
             'status': 'completed',
             'measurements': {'V(out)': {'mag_first': 5.0, 'mag_last': 1.0}},
             'independent_check': {'status': 'compared'},
             'assumptions': [], 'ngspice_version': 'ngspice-47'},
            {'analysis': 'ac',
             'scale': {'name': 'frequency', 'values': [10.0, 100.0]},
             'data': {'V(out)': {'unit': 'V',
                                 'values': [[3.0, 4.0], [0.0, 1.0]]}}})
        self.write_sim(
            case['id'], OP2,
            self.op_record(OP2, 2, {'V(n1)': {'value': 12.0, 'unit': 'V'},
                                    'V(out)': {'value': 10.0,
                                               'unit': 'V'}}),
            self.op_samples())
        self.write_sim(
            case['id'], STALE,
            self.op_record(STALE, 1, {'V(n1)': {'value': 1.0,
                                                'unit': 'V'}}),
            self.op_samples())
        failed = self.op_record(FAILED, 1, {})
        failed['status'] = 'failed'
        self.write_sim(case['id'], FAILED, failed, self.op_samples())
        case['simulations'] = [
            {'sim_id': OP1, 'graph_version': 1, 'type': 'op',
             'status': 'completed', 'stale': False},
            {'sim_id': AC1, 'graph_version': 1, 'type': 'ac',
             'status': 'completed', 'stale': False},
            {'sim_id': OP2, 'graph_version': 2, 'type': 'op',
             'status': 'completed', 'stale': False},
            {'sim_id': STALE, 'graph_version': 1, 'type': 'op',
             'status': 'completed', 'stale': True},
            {'sim_id': FAILED, 'graph_version': 1, 'type': 'op',
             'status': 'failed', 'stale': False},
        ]
        record = {
            'id': 'r1', 'label': 'draft: not independently verified',
            'summary': 'OUT sags because the divider is loaded.',
            'analysis_status': 'complete',
            'original': {'graph_version': 1, 'goal_status': 'not_met',
                         'sim_ids': [OP1, AC1, STALE, FAILED]},
            'alternatives': [
                {'id': 'A1', 'description': 'Bigger upper resistor',
                 'graph_version': 2, 'goal_status': 'met',
                 'sim_ids': [OP2]}],
            'findings': [], 'assumptions': ['Loading assumed 1 mA.'],
            'unresolved': [], 'evidence_sha256': {},
            'created_at': '2026-11-01T00:00:00+00:00',
        }
        reports = ctx.resolve('reports')
        reports.mkdir(parents=True, exist_ok=True)
        (reports / 'r1.json').write_text(json.dumps(record),
                                         encoding='utf-8')
        case['report'] = {'id': 'r1', 'path': 'reports/r1.json',
                          'graph_version': 1}
        if selected == 'original':
            case['selected'] = {'kind': 'original', 'alternative_id': None,
                                'graph_version': 1}
            case['status'] = 'draft_ready'
        else:
            case['selected'] = {'kind': 'alternative',
                                'alternative_id': 'A1', 'graph_version': 2}
            case['status'] = 'draft_ready'
        if verification is not None:
            verify = {'id': 'v1', 'report_id': 'r1',
                      'overall': verification, 'checks': [],
                      'created_at': '2026-11-01T00:00:00+00:00'}
            vdir = ctx.resolve('verification')
            vdir.mkdir(parents=True, exist_ok=True)
            (vdir / 'v1.json').write_text(json.dumps(verify),
                                          encoding='utf-8')
            case['verification'] = {'overall': verification}
            case['status'] = 'verified' if verification == 'passed' \
                else 'verification_failed'
        progress.save(case)
        return progress.load(case['id'])

    def get_export(self, case_id, name):
        with self.client.get('/api/cases/%s/export/%s' % (case_id, name)) \
                as response:
            return (response.status_code, response.data,
                    response.headers.get('Content-Disposition', ''),
                    response.headers.get('Content-Type', ''))

    def csv_rows(self, data):
        lines = [line for line in data.decode('utf-8').splitlines()
                 if not line.startswith('#')]
        return list(csv.reader(lines))


class SchematicPdfTests(ExportCase):
    def test_pdf_original(self):
        case = self.make_case()
        status, data, disposition, ctype = self.get_export(
            case['id'], 'schematic.pdf')
        self.assertEqual(status, 200)
        self.assertIn('application/pdf', ctype)
        self.assertTrue(data.startswith(b'%PDF'))
        for marker in (b'Draw2Verify schematic', b'Graph version: v1',
                       b'Original \\(graph v1\\)', b'Graph sha256: ',
                       b'Report: r1', b'Verification: Passed',
                       b'Goal: NOT MET', b'Traceability',
                       b'Generated by Draw2Verify', b'Assumptions',
                       b'Prototype aid only', b'R1', b'5 kOhm',
                       b'user value', b'OUT', b'not a hardware test'):
            self.assertIn(marker, data)
        self.assertNotIn(b'not_met', data)
        self.assertIn('draw2verify_my_circuit_1_original_v1_'
                      'schematic.pdf', disposition)

    def test_pdf_alternative_uses_selected_version_only(self):
        case = self.make_case(selected='A1')
        status, data, _disposition, _ctype = self.get_export(
            case['id'], 'schematic.pdf')
        self.assertEqual(status, 200)
        for marker in (b'Graph version: v2', b'Proposal A1 \\(graph v2\\)',
                       b'10 kOhm', b'Goal: MET'):
            self.assertIn(marker, data)
        self.assertNotIn(b'Graph version: v1', data)
        self.assertNotIn(b'5 kOhm', data)

    def test_status_lines_honest_for_failed_and_unverified(self):
        failed = self.make_case(verification='failed')
        _s, failed_pdf, _d, _c = self.get_export(failed['id'],
                                                 'schematic.pdf')
        self.assertIn(b'Verification: Failed', failed_pdf)
        self.assertIn(b'Goal: NOT MET', failed_pdf)
        fresh = self.make_case(verification=None)
        _s, fresh_pdf, _d, _c = self.get_export(fresh['id'],
                                                'schematic.pdf')
        self.assertIn(b'Verification: Not verified', fresh_pdf)

    def test_no_report_gives_400(self):
        case = progress.create('no report yet')
        for name in ('schematic.pdf', 'parts.csv', 'simulation.zip',
                     'all.zip'):
            status, _data, _d, _c = self.get_export(case['id'], name)
            self.assertEqual(status, 400)

    def test_unknown_export_name_is_404(self):
        case = self.make_case()
        status, _data, _d, _c = self.get_export(case['id'], 'other.pdf')
        self.assertEqual(status, 404)

    def test_draw_scale_uses_page_width(self):
        self.assertAlmostEqual(
            schematic_pdf._draw_scale(770.0, 300.0, 450.0, 200.0), 1.5)
        self.assertAlmostEqual(
            schematic_pdf._draw_scale(770.0, 300.0, 900.0, 100.0),
            770.0 / 900.0)

    def test_source_labels_move_beside_symbol(self):
        items = [
            {'k': 'symbol', 't': 'voltage_source', 'c': [200.0, 100.0],
             'rot': 0, 'frame': False},
            {'k': 'text', 'p': [200.0, 66.0], 'a': 'middle',
             't': 'V1', 's': 'id'},
            {'k': 'text', 'p': [200.0, 132.0], 'a': 'middle',
             't': '12 V', 's': 'sub'},
            {'k': 'text', 'p': [227.0, 92.0], 'a': 'middle',
             't': '+', 's': 'sub'},
            {'k': 'symbol', 't': 'resistor', 'c': [400.0, 100.0],
             'rot': 0, 'frame': False},
            {'k': 'text', 'p': [400.0, 66.0], 'a': 'middle',
             't': 'R1', 's': 'id'},
        ]
        moved = {item['t']: item
                 for item in schematic_pdf._move_source_labels(items)
                 if item.get('k') == 'text'}
        self.assertEqual(moved['V1']['p'], [244.0, 92.0])
        self.assertEqual(moved['V1']['a'], 'start')
        self.assertEqual(moved['12 V']['p'], [244.0, 107.0])
        self.assertEqual(moved['12 V']['a'], 'start')
        self.assertEqual(moved['+']['p'], [227.0, 92.0])
        self.assertEqual(moved['R1']['p'], [400.0, 66.0])

    def test_pdf_keeps_moved_source_labels(self):
        case = self.make_case()
        _s, data, _d, _c = self.get_export(case['id'], 'schematic.pdf')
        self.assertIn(b'V1', data)
        self.assertIn(b'12 V', data)


class PartsCsvTests(ExportCase):
    HEADER = ['ref', 'type', 'value', 'unit', 'display_value',
              'quantity_group', 'suggested_standard_value',
              'rating_basis', 'rating_note', 'nodes', 'origin', 'notes']

    def by_ref(self, rows):
        return {row[0]: row for row in rows[1:]}

    def test_csv_header_status_and_rows(self):
        case = self.make_case()
        status, data, _d, ctype = self.get_export(case['id'], 'parts.csv')
        self.assertEqual(status, 200)
        self.assertIn('text/csv', ctype)
        text = data.decode('utf-8')
        for marker in ('# Selected design: original', '# Graph version: v1',
                       '# Graph sha256: ', '# Report: r1',
                       '# Verification: Passed',
                       '# Goal: NOT MET',
                       '# Assumption: Loading assumed 1 mA.',
                       '# Prototype aid only'):
            self.assertIn(marker, text)
        self.assertNotIn('not_met', text)
        rows = self.csv_rows(data)
        self.assertEqual(rows[0], self.HEADER)
        parts = self.by_ref(rows)
        self.assertNotIn('V1', parts)
        self.assertIn('not a part', parts)
        self.assertIn('V1', parts['not a part'][11])
        self.assertEqual(parts['R1'][4], '5 kOhm')
        self.assertEqual(parts['R1'][9], 'n1, out')
        self.assertEqual(parts['C1'][10], 'user_supplied')

    def test_standard_suggestions(self):
        case = self.make_case()
        _s, data, _d, _c = self.get_export(case['id'], 'parts.csv')
        parts = self.by_ref(self.csv_rows(data))
        self.assertEqual(
            parts['R1'][6],
            '5.1 kOhm (suggested standard value; confirm tolerance)')
        self.assertEqual(
            parts['C1'][6],
            '4.7 nF (suggested standard value; confirm tolerance)')
        self.assertEqual(parts['D1'][6],
                         'LED_RED_GENERIC (confirm part)')

    def test_ratings_from_op_sim_only(self):
        case = self.make_case()
        _s, data, _d, _c = self.get_export(case['id'], 'parts.csv')
        parts = self.by_ref(self.csv_rows(data))
        self.assertEqual(
            parts['R1'][7],
            'computed 3.2 mW at the simulated operating point; '
            'choose a rating with margin')
        self.assertEqual(parts['C1'][7], 'at least 8 V; confirm')
        self.assertEqual(parts['R2'][7],
                         'computed 32 mW at the simulated operating '
                         'point; choose a rating with margin')

    def test_ratings_unresolved_without_op_sim(self):
        case = self.make_case()
        stored = progress.load(case['id'])
        stored['simulations'] = [
            row for row in stored['simulations']
            if row['sim_id'] == AC1]
        record = json.loads((ToolContext(case['id']).resolve(
            'reports', 'r1.json')).read_text(encoding='utf-8'))
        record['original']['sim_ids'] = [AC1]
        (ToolContext(case['id']).resolve(
            'reports', 'r1.json')).write_text(json.dumps(record),
                                              encoding='utf-8')
        progress.save(stored)
        _s, data, _d, _c = self.get_export(case['id'], 'parts.csv')
        parts = self.by_ref(self.csv_rows(data))
        self.assertEqual(parts['R1'][7], 'unresolved: confirm')
        self.assertEqual(parts['C1'][7], 'unresolved: confirm')

    def test_csv_uses_selected_version(self):
        case = self.make_case(selected='A1')
        _s, data, _d, _c = self.get_export(case['id'], 'parts.csv')
        parts = self.by_ref(self.csv_rows(data))
        self.assertEqual(parts['R1'][4], '10 kOhm')

    def drop_measurement(self, case_id, sim_id, probe):
        path = ToolContext(case_id).resolve(
            'simulations', sim_id, 'result.json')
        record = json.loads(path.read_text(encoding='utf-8'))
        del record['measurements'][probe]
        path.write_text(json.dumps(record), encoding='utf-8')

    def test_missing_node_uses_ideal_source_voltage(self):
        case = self.make_case()
        self.drop_measurement(case['id'], OP1, 'V(n1)')
        _s, data, _d, _c = self.get_export(case['id'], 'parts.csv')
        parts = self.by_ref(self.csv_rows(data))
        self.assertEqual(
            parts['R1'][7],
            'computed 3.2 mW at the simulated operating point; '
            'choose a rating with margin')
        self.assertIn('node voltage from ideal source V1',
                      parts['R1'][8])
        self.assertIn('op sim', parts['R1'][8])

    def test_unfixed_missing_node_stays_unresolved(self):
        case = self.make_case()
        self.drop_measurement(case['id'], OP1, 'V(n1)')
        self.drop_measurement(case['id'], OP1, 'V(out)')
        _s, data, _d, _c = self.get_export(case['id'], 'parts.csv')
        parts = self.by_ref(self.csv_rows(data))
        self.assertEqual(parts['R1'][7], 'unresolved: confirm')
        self.assertEqual(parts['C1'][7], 'unresolved: confirm')

    def test_source_voltage_polarity_and_scope(self):
        graph = {'ground_node': 'g', 'components': [
            {'id': 'V1', 'type': 'voltage_source', 'value': 12,
             'unit': 'V', 'nodes': ['a', 'g']},
            {'id': 'V2', 'type': 'voltage_source', 'value': 5,
             'unit': 'V', 'nodes': ['g', 'b']},
            {'id': 'V3', 'type': 'voltage_source', 'value': 9,
             'unit': 'V', 'nodes': ['a', 'b']},
            {'id': 'V4', 'type': 'voltage_source', 'value': None,
             'unit': 'V', 'nodes': ['c', 'g']},
            {'id': 'I1', 'type': 'current_source', 'value': 1,
             'unit': 'mA', 'nodes': ['d', 'g']},
        ]}
        self.assertEqual(parts_csv._source_voltages(graph, 'g'),
                         {'a': (12.0, 'V1'), 'b': (-5.0, 'V2')})


class SimulationZipTests(ExportCase):
    def open_zip(self, case_id):
        status, data, _d, ctype = self.get_export(case_id, 'simulation.zip')
        self.assertEqual(status, 200)
        self.assertIn('application/zip', ctype)
        return zipfile.ZipFile(io.BytesIO(data))

    def test_zip_contents_and_manifest(self):
        case = self.make_case()
        archive = self.open_zip(case['id'])
        names = archive.namelist()
        for name in ('README.txt', 'graph_v1.json', 'report_summary.json',
                     'verification_summary.json', 'manifest.json',
                     OP1 + '/netlist.cir', OP1 + '/result.json',
                     OP1 + '/samples.csv', OP1 + '/ngspice.log',
                     AC1 + '/netlist.cir', AC1 + '/result.json',
                     AC1 + '/samples.csv', AC1 + '/ngspice.log'):
            self.assertIn(name, names)
        for name in names:
            self.assertFalse(name.startswith(STALE + '/'))
            self.assertFalse(name.startswith(FAILED + '/'))
        self.assertNotIn('graph_v2.json', names)
        manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
        self.assertEqual(set(manifest['files']), set(names) - {'manifest.json'})
        for name in names:
            if name == 'manifest.json':
                continue
            self.assertEqual(manifest['files'][name],
                             hashlib.sha256(
                                 archive.read(name)).hexdigest())
    def test_ngspice_version_line_cleaned(self):
        case = self.make_case()
        for sim_id in (OP1, AC1):
            path = ToolContext(case['id']).resolve(
                'simulations', sim_id, 'result.json')
            record = json.loads(path.read_text(encoding='utf-8'))
            record['ngspice_version'] = '  **ngspice-47 (batch mode)  '
            path.write_text(json.dumps(record), encoding='utf-8')
        archive = self.open_zip(case['id'])
        readme = archive.read('README.txt').decode('utf-8')
        self.assertIn('ngspice version used: ngspice-47 (batch mode)',
                      readme)
        self.assertNotIn('**', readme)

    def test_zip_contents_and_manifest(self):
        case = self.make_case()
        archive = self.open_zip(case['id'])
        names = archive.namelist()
        for name in ('README.txt', 'graph_v1.json', 'report_summary.json',
                     'verification_summary.json', 'manifest.json',
                     OP1 + '/netlist.cir', OP1 + '/result.json',
                     OP1 + '/samples.csv', OP1 + '/ngspice.log',
                     AC1 + '/netlist.cir', AC1 + '/result.json',
                     AC1 + '/samples.csv', AC1 + '/ngspice.log'):
            self.assertIn(name, names)
        for name in names:
            self.assertFalse(name.startswith(STALE + '/'))
            self.assertFalse(name.startswith(FAILED + '/'))
        self.assertNotIn('graph_v2.json', names)
        manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
        self.assertEqual(set(manifest['files']), set(names) - {'manifest.json'})
        for name in names:
            if name == 'manifest.json':
                continue
            self.assertEqual(manifest['files'][name],
                             hashlib.sha256(
                                 archive.read(name)).hexdigest())
        readme = archive.read('README.txt').decode('utf-8')
        for marker in ('ngspice -b netlist.cir', 'ngspice-47',
                       'Selected design: original', 'Graph version: v1',
                       'Verification: Passed',
                       'Goal: NOT MET',
                       'Loading assumed 1 mA.',
                       'Prototype aid only'):
            self.assertIn(marker, readme)
        self.assertNotIn('not_met', readme)
        graph = json.loads(archive.read('graph_v1.json').decode('utf-8'))
        self.assertEqual(graph['version'], 1)

    def test_ac_samples_csv(self):
        case = self.make_case()
        archive = self.open_zip(case['id'])
        rows = list(csv.reader(
            io.StringIO(archive.read(AC1 + '/samples.csv').decode('utf-8'))))
        self.assertEqual(rows[0],
                         ['frequency', 'V(out)_mag', 'V(out)_phase_deg'])
        self.assertAlmostEqual(float(rows[1][0]), 10.0)
        self.assertAlmostEqual(float(rows[1][1]), 5.0)
        self.assertAlmostEqual(float(rows[1][2]), 53.13010235415598)
        self.assertAlmostEqual(float(rows[2][1]), 1.0)
        self.assertAlmostEqual(float(rows[2][2]), 90.0)

    def test_zip_uses_selected_version(self):
        case = self.make_case(selected='A1')
        archive = self.open_zip(case['id'])
        names = archive.namelist()
        self.assertIn('graph_v2.json', names)
        self.assertNotIn('graph_v1.json', names)
        self.assertIn(OP2 + '/netlist.cir', names)
        self.assertNotIn(OP1 + '/netlist.cir', names)

    def test_all_zip_contains_three_files(self):
        case = self.make_case()
        status, data, disposition, ctype = self.get_export(case['id'],
                                                           'all.zip')
        self.assertEqual(status, 200)
        self.assertIn('application/zip', ctype)
        self.assertIn('draw2verify_my_circuit_1_original_v1_all.zip',
                      disposition)
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertEqual(len(names), 3)
        self.assertTrue(any(n.endswith('_schematic.pdf') for n in names))
        self.assertTrue(any(n.endswith('_parts.csv') for n in names))
        self.assertTrue(any(n.endswith('_simulation.zip') for n in names))


class ExportUiTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_download_buttons_present(self):
        with self.client.get('/') as response:
            page = response.text
        for marker in ('id="dl-schematic"', 'id="dl-parts"',
                       'id="dl-sim"', 'id="dl-all"', 'id="dl-design"',
                       'Download selected design',
                       'Prototype aid only'):
            self.assertIn(marker, page)
        self.assertNotIn('Available in Milestone 8.', page)
        with self.client.get('/static/app.js') as response:
            js = response.text
        self.assertIn('/export/', js)
        self.assertIn('Downloads for: ', js)


if __name__ == '__main__':
    unittest.main()

