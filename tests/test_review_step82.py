"""Step 82: eval phone stretch, one date format, blind-fetch guard.
Offline only."""
import json
import os
import re
import shutil
import subprocess
import unittest

from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None
MONTHS = ("['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep',"
          "'Oct','Nov','Dec']")


def _function(script, name):
    match = re.search(r'^function %s\(.*$' % name, script, re.M)
    assert match is not None, name
    return match.group(0)


def _node_probe(probe):
    proc = subprocess.run(['node', '--input-type=module', '-e', probe],
                          capture_output=True, text=True, timeout=30,
                          env={**os.environ, 'TZ': 'UTC'})
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


class NarrowLayoutTests(Step75Page):
    def test_flex_stretch_in_narrow_layout(self):
        css = self.asset('style.css')
        found = False
        start = 0
        while True:
            i = css.find('@media (max-width: 999px)', start)
            if i < 0:
                break
            depth = 0
            k = css.index('{', i)
            while True:
                if css[k] == '{':
                    depth += 1
                elif css[k] == '}':
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            block = css[i:k + 1]
            if '.eval-layout' in block:
                found = True
                self.assertIn('flex-direction: column', block)
                self.assertIn('align-items: stretch', block)
            start = k + 1
        self.assertTrue(found)


class SingleDateFormatTests(Step75Page):
    def test_one_helper_markers(self):
        script = self.asset('app.js')
        self.assertEqual(script.count(MONTHS), 1)
        self.assertIn('return fmtDate(dt)', script)
        self.assertIn("fmtDate(c.updated_at)", script)
        self.assertIn("fmtDate(v.created_at)", script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_format_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'fmtDate') +
                 '\nconsole.log(JSON.stringify(['
                 'fmtDate("2026-11-03T16:49:05+00:00"),'
                 'fmtDate("bogus")]));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         ['3 Nov 2026, 16:49', ''])


class BlindGuardTests(Step75Page):
    def test_guard_markers(self):
        script = self.asset('app.js')
        for marker in ('hasBlindReading', "k.check_id==='image'",
                       'if(!hasBlindReading(c))',
                       'Blind reading: not run yet. Verify the draft to '
                       'run it.'):
            self.assertIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_predicate_with_node(self):
        script = self.asset('app.js')
        probe = (_function(script, 'hasBlindReading') +
                 '\nconsole.log(JSON.stringify(['
                 'hasBlindReading({verification:{checks:'
                 '[{check_id:"image"}]}}),'
                 'hasBlindReading({verification:{checks:'
                 '[{check_id:"claims"}]}}),'
                 'hasBlindReading({verification:null}),'
                 'hasBlindReading({}),'
                 'hasBlindReading(null)]));')
        self.assertEqual(json.loads(_node_probe(probe).splitlines()[0]),
                         [True, False, False, False, False])


if __name__ == '__main__':
    unittest.main()
