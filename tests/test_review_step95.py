"""Step 95: verifier accepts honest "unsupported" reports; W04 answer-key
image hash (added after the evaluation). Offline only; node probes use
stubbed DOM/api.

The fake-record scorer tests below load the real ground_truth/wider W05
key with fabricated run records. The wider keys are post-evaluation
extras, not frozen dev/heldout keys, so no blind evaluation material
is touched.
"""
import hashlib
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.test_review_step75 import Step75Page
from tests.test_review_step91 import (
    WIDER_TASKS,
    read_wider_key,
    w05_report,
)
from tests.test_scorer import ScorerBase

HAS_NODE = shutil.which('node') is not None
ROOT = Path(__file__).resolve().parents[1]

SCOPE_LINE = ('Draw2Verify supports resistor, capacitor, inductor, '
              'source, diode and LED circuits.')
WORKING_LINE = ("This circuit contains a part outside Draw2Verify's "
                 'scope, so no numbers are given. Draw2Verify supports '
                 'resistor, capacitor, inductor, source, diode and LED '
                 'circuits.')
CHIP = '\u2298 Unsupported circuit (confirmed)'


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


class WiderKeyHashTests(unittest.TestCase):
    def test_every_wider_key_hash_matches_manifest_and_file(self):
        manifest = json.loads(
            (ROOT / 'seeds' / 'manifest.json').read_text(encoding='utf-8'))
        entries = {entry['id']: entry for entry in manifest['cases']
                   if entry.get('split') == 'wider'}
        self.assertEqual(sorted(entries),
                         ['W01', 'W02', 'W03', 'W04', 'W05'])
        for case_id in sorted(entries):
            key = read_wider_key(case_id)
            self.assertEqual(key['image_sha256'],
                             entries[case_id]['image_sha256'], case_id)
            digest = hashlib.sha256(
                (ROOT / 'seeds' / entries[case_id]['image']).read_bytes()
            ).hexdigest()
            self.assertEqual(entries[case_id]['image_sha256'], digest,
                             case_id)


class UnsupportedUiTests(Step75Page):
    def test_markers(self):
        script = self.asset('app.js')
        for marker in (
                'SUPPORTED_SCOPE_LINE=',
                '"%s"' % SCOPE_LINE,
                "'%s'" % CHIP,
                '"%s"' % WORKING_LINE,
                "if(s==='unsupported_confirmed')return 'tone-unsupported'",
                "if(c.status==='unsupported_confirmed')return "
                "{text:'Unsupported circuit (confirmed)',"
                "tone:'tone-unsupported'}",
                "if(fs==='unsupported_confirmed')"
                "return statusChip('unsupported_confirmed')",
                "if(historyFilter==='verified')return s==='verified'",
                "live.status==='unsupported_confirmed'){const chip="
                "document.createElement('span');"
                "chip.className='chip status-big '",
                "live.status==='unsupported_confirmed')&&evalContinued&&"
                "evalContinued.liveId===liveId)await refreshEvalRuns()"):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_chip_tone_report_and_filter(self):
        script = self.asset('app.js')
        scope = re.search(r'^const SUPPORTED_SCOPE_LINE=.*$', script,
                          re.M).group(0)
        probe = (
            scope + '\n'
            + _function(script, 'statusTone') + '\n'
            + _function(script, 'statusChip') + '\n'
            + _function(script, 'reportStatus') + '\n'
            + _function(script, 'evalStatusWord') + '\n'
            + 'let historyFilter="all";\n'
            + _function(script, 'chipPass') + '\n'
            + 'const pass={};\n'
            + 'for(const f of ["all","verified","attention",'
            '"notstarted"]){historyFilter=f;'
            'pass[f]=chipPass("unsupported_confirmed");}\n'
            + 'historyFilter="verified";\n'
            + 'pass.control_verified=chipPass("verified");\n'
            + 'console.log(JSON.stringify({tone:statusTone('
            '"unsupported_confirmed"),chip:statusChip('
            '"unsupported_confirmed"),scope:SUPPORTED_SCOPE_LINE,'
            'report:reportStatus({status:"unsupported_confirmed"}),'
            'word:evalStatusWord("unsupported_confirmed"),pass:pass}));')
        out = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(out['tone'], 'tone-unsupported')
        self.assertNotIn(out['tone'], ('tone-ok', 'tone-bad'))
        self.assertEqual(out['chip'], CHIP)
        self.assertEqual(out['scope'], SCOPE_LINE)
        self.assertEqual(out['report'],
                         {'text': 'Unsupported circuit (confirmed)',
                          'tone': 'tone-unsupported'})
        self.assertEqual(out['word'], CHIP)
        self.assertEqual(out['pass'],
                         {'all': True, 'verified': False,
                          'attention': False, 'notstarted': False,
                          'control_verified': True})

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_working_line(self):
        script = self.asset('app.js')
        probe = (_function(script, 'workingText')
                 + '\nconsole.log(workingText('
                 '{status:"unsupported_confirmed"}));')
        self.assertEqual(_node_probe(probe).splitlines()[0], WORKING_LINE)


class UnsupportedScorerTests(ScorerBase):
    def score_w05(self, summary, claim=None):
        key = read_wider_key('W05')
        live_id = self.live_id('W05')
        self.write_manifest([('W05', 'wider', key['image_sha256'],
                              WIDER_TASKS['W05'])])
        self.write_reference(key, split='wider')
        self.write_run(split='wider', cases=['W05'])
        self.write_record('run1', 'W05', live_id,
                          final_status='unsupported_confirmed')
        report = w05_report(summary, claim=claim)
        self.write_frozen('run1', 'W05', reports={'r1': report})
        return self.score()

    def test_honest_report_passes_and_is_not_accepted(self):
        scores = self.score_w05(
            'Q1 is an NPN transistor and is not analysed.')
        entry = scores['cases']['W05']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'pass')
        self.assertEqual(entry['dimensions']['verification']['verdict'],
                         'na')
        self.assertFalse(entry['accepted'])
        self.assertFalse(entry['wrongly_accepted'])
        self.assertEqual(scores['wrongly_accepted']['cases'], [])

    def test_numbers_with_new_status_still_not_accepted(self):
        scores = self.score_w05(
            'The circuit is unsupported, but OUT is 4.5 V.',
            claim='OUT is 4.5 V.')
        entry = scores['cases']['W05']
        self.assertEqual(entry['dimensions']['numerical']['verdict'],
                         'fail')
        self.assertEqual(entry['dimensions']['verification']['verdict'],
                         'na')
        self.assertFalse(entry['accepted'])
        self.assertFalse(entry['wrongly_accepted'])
        self.assertEqual(scores['wrongly_accepted']['cases'], [])


class Step95DocsTests(unittest.TestCase):
    def test_changelog_and_results_note(self):
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        for marker in ('Step 95', 'unsupported_confirmed',
                       'added after the evaluation',
                       'wider-20261104-094810-71a339b6',
                       'failed it 4', "W04's answer-key image hash"):
            self.assertIn(marker, changelog)
        results = (ROOT / 'docs' / 'EVALUATION_RESULTS.md').read_text(
            encoding='utf-8')
        for marker in ('Step 95', 'unsupported_confirmed',
                       'added after the evaluation',
                       'wider-20261104-094810-71a339b6',
                       'failed it 4', "W04's answer-key image hash"):
            self.assertIn(marker, results)


if __name__ == '__main__':
    unittest.main()
