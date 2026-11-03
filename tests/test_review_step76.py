"""Owner review step 76: evaluation page layout polish (UI only)."""
import json
import re
import shutil
import subprocess
import unittest

from tests.test_review_step75 import Step75Page

HAS_NODE = shutil.which('node') is not None


def _flat(asset):
    return re.sub(r'\s+', ' ', asset)


def _block(css, selector):
    start = css.index(selector)
    brace = css.index('{', start)
    return css[start:css.index('}', brace)]


def _node_probe(probe):
    proc = subprocess.run(['node', '--input-type=module', '-e', probe],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _function(script, name):
    match = re.search(r'^(async function|function) %s\(.*$' % name,
                      script, re.M)
    assert match is not None, name
    return match.group(0)


class FullWidthTests(Step75Page):
    def test_flex_layout_blocks(self):
        css = _flat(self.asset('style.css'))
        layout = _block(css, '.eval-layout {')
        for marker in ('display: flex', 'align-items: flex-start'):
            self.assertIn(marker, layout)
        main = _block(css, '.eval-main {')
        for marker in ('flex: 1', 'min-width: 0'):
            self.assertIn(marker, main)
        side = _block(css, '.eval-side {')
        for marker in ('flex: 0 0 290px', 'position: sticky'):
            self.assertIn(marker, side)

    def test_narrow_stacks(self):
        css = _flat(self.asset('style.css'))
        start = css.find('.eval-layout { flex-direction: column;')
        self.assertNotEqual(start, -1)
        block = css[start:css.find('}', start)]
        self.assertIn('align-items: stretch', block)
        self.assertIn('.eval-side { position: static;', css)


class FormCompactTests(Step75Page):
    def test_compact_suite_rows(self):
        css = _flat(self.asset('style.css'))
        self.assertIn('display: flex', _block(css, '.suite-cards {'))
        card = _block(css, '.suite-card {')
        for marker in ('justify-content: flex-start', 'text-align: left'):
            self.assertIn(marker, card)
        radio = _block(css, '.suite-card input[type="radio"] {')
        for marker in ('width: 18px', 'height: 18px'):
            self.assertIn(marker, radio)
        self.assertIn('.suite-card.selected', css)
        self.assertIn('.suite-cards { flex-direction: column; }', css)

    def test_two_column_fields_and_phone_stack(self):
        css = _flat(self.asset('style.css'))
        fields = _block(css, '.eval-fields {')
        for marker in ('display: grid',
                       'grid-template-columns: 1fr 1fr'):
            self.assertIn(marker, fields)
        self.assertIn('.eval-fields { grid-template-columns: 1fr; }', css)

    def test_totals_line_removed(self):
        page = self.page('/evaluation')
        script = self.asset('app.js')
        self.assertNotIn('eval-totals', page)
        self.assertNotIn('eval-totals', script)
        self.assertNotIn('Run totals:', page)
        self.assertNotIn('Run totals:', script)
        self.assertNotIn('renderEvalTotals', script)

    def test_suite_sync_markers(self):
        script = self.asset('app.js')
        for marker in ('syncSuiteCards', 'classList.toggle',
                       "'selected'"):
            self.assertIn(marker, script)


class FinalBoxTests(Step75Page):
    def test_markup_and_golden_style(self):
        page = self.page('/evaluation')
        self.assertIn('Final held-out result (both runs together)', page)
        self.assertIn('id="eval-final" hidden', page)
        self.assertIn('id="eval-final-cards"', page)
        self.assertIn('id="eval-final-note"', page)
        css = _flat(self.asset('style.css'))
        box = _block(css, '#eval-final {')
        self.assertIn('var(--verify-bg)', box)
        self.assertIn('var(--verify-border)', box)

    def test_merge_and_note_markers(self):
        script = self.asset('app.js')
        for marker in ('EVAL_DIMS', 'mergeDims', 'mainHeldoutRun',
                       'finalRunData', 'renderEvalFinal',
                       'appendScoreCard', "'Main run '",
                       "' stopped because of network/API problems and '",
                       "' run again in '",
                       'own record is unchanged below.'):
            self.assertIn(marker, script)

    def test_no_hard_coded_counts(self):
        script = self.asset('app.js')
        for marker in ('18/18', '15/17', '103d4017'):
            self.assertNotIn(marker, script)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_merge_counts_replaced_case_once(self):
        script = self.asset('app.js')
        dims = re.search(r'^const EVAL_DIMS=\[.*?\];$', script, re.M)
        self.assertIsNotNone(dims)
        probe = (dims.group(0) + '\n' + _function(script, 'mergeDims') +
                 '\nconst merged=mergeDims('
                 '{A:{dimensions:{components:{verdict:"pass"},'
                 'numerical:{verdict:"fail"}}},'
                 'C:{dimensions:{components:{verdict:"pass"}}}},'
                 '{A:{dimensions:{components:{verdict:"fail"}}},'
                 'B:{dimensions:{components:{verdict:"pass"},'
                 'numerical:{verdict:"pass"}}}});'
                 '\nconsole.log(JSON.stringify(merged));')
        merged = json.loads(_node_probe(probe).splitlines()[0])
        self.assertEqual(merged['count'], 3)
        self.assertEqual(merged['dims']['components'],
                         {'pass': 2, 'fail': 1})
        self.assertEqual(merged['dims']['numerical'],
                         {'pass': 1, 'fail': 0})

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_main_heldout_picks_most_cases(self):
        script = self.asset('app.js')
        probe = ('global.evalRuns=['
                 '{run_id:"dev",split:"dev",frozen:true,scores:{},'
                 'cases:[1,2,3]},'
                 '{run_id:"unscored",split:"heldout",frozen:true,'
                 'scores:null,cases:[1,2,3]},'
                 '{run_id:"small",split:"heldout",frozen:true,'
                 'scores:{},cases:[1,2,3]},'
                 '{run_id:"big",split:"heldout",frozen:true,'
                 'scores:{},cases:[1,2,3,4,5]},'
                 '{run_id:"thawed",split:"heldout",frozen:false,'
                 'scores:{},cases:[1,2,3,4,5,6]}];\n' +
                 _function(script, 'mainHeldoutRun') +
                 '\nconsole.log(mainHeldoutRun().run_id);')
        self.assertEqual(_node_probe(probe).strip(), 'big')


class RunsGridTests(Step75Page):
    def test_grid_columns(self):
        css = _flat(self.asset('style.css'))
        runs = _block(css, '#eval-runs {')
        for marker in ('display: grid',
                       'repeat(3, minmax(0, 1fr))'):
            self.assertIn(marker, runs)
        self.assertIn('repeat(2, minmax(0, 1fr))', css)
        self.assertIn('#eval-runs { grid-template-columns: 1fr; }', css)

    def test_compact_card_blocks(self):
        css = _flat(self.asset('style.css'))
        self.assertIn('padding: 10px 14px', _block(css, '.run-card {'))
        meta = _block(css, '.run-meta {')
        for marker in ('display: flex', 'flex-wrap: wrap',
                       'gap: 4px 8px'):
            self.assertIn(marker, meta)

    def test_card_and_order_markers(self):
        script = self.asset('app.js')
        for marker in ('run-meta', 'evalRunLabel', 'eval-selected-name',
                       "a.split==='heldout'?0:1"):
            self.assertIn(marker, script)


class TableBreakTests(Step75Page):
    def test_plain_breaks_and_nowrap(self):
        css = _flat(self.asset('style.css'))
        breaks = _block(css, '#evaluation th,')
        for marker in ('word-break: normal', 'overflow-wrap: normal'):
            self.assertIn(marker, breaks)
        head = _block(css, '#evaluation th {')
        for marker in ('white-space: normal', 'word-break: keep-all',
                       'overflow-wrap: normal'):
            self.assertIn(marker, head)
        self.assertNotIn('nowrap', head)
        self.assertIn('white-space: nowrap',
                      _block(css, '#evaluation td .chip {'))
        for marker in ('#eval-case-rows td:nth-child(2)',
                       '#eval-score-rows td:first-child',
                       '#eval-dim-rows td'):
            self.assertIn(marker, css)
        self.assertIn('overflow-x: auto', _block(css, '.table-scroll {'))


if __name__ == '__main__':
    unittest.main()
