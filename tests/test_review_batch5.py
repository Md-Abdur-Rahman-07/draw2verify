"""Owner review batch 5 (UI only) plus the two follow-up tweaks.

Checklist words, no Draft findings, inline Report status, compact
design options, one-row usage boxes, sidebar-free evaluation page,
unbulleted usage lines, sidebar file labels. Offline only."""
import json
import re
import shutil
import subprocess
import unittest

from ui.app import app

HAS_NODE = shutil.which('node') is not None


class Batch5Page(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text


class ChecklistWordsTests(Batch5Page):
    def test_ids_spacing_and_friendly_words(self):
        script = self.asset('app.js')
        for marker in ('checklistStatusWord',
                       '✓ answered with proof',
                       '✗ not answered',
                       'needs your answer',
                       'checklistStatusWord(x.status)',
                       "createElement('strong')"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        self.assertIn('.check-item', css)
        block = css[css.index('.check-item'):]
        block = block[:block.index('}')]
        self.assertIn('gap:', block)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_status_words_with_node(self):
        script = self.asset('app.js')
        match = re.search(r'^function checklistStatusWord\(.*$', script,
                          re.M)
        self.assertIsNotNone(match)
        probe = (match.group(0) +
                 '\nconsole.log(JSON.stringify(['
                 "checklistStatusWord('supported'),"
                 "checklistStatusWord('unresolved'),"
                 "checklistStatusWord('needs_user'),"
                 "checklistStatusWord('open')]));")
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['✓ answered with proof', '✗ not answered',
                          'needs your answer', 'open'])


class NoDraftFindingsTests(Batch5Page):
    def test_section_removed_findings_stay(self):
        page = self.page()
        script = self.asset('app.js')
        self.assertNotIn('Draft findings', page)
        self.assertNotIn('id="findings"', page)
        self.assertNotIn("list('findings'", script)
        self.assertNotIn('No draft findings', script)
        self.assertIn('<h3>Findings</h3>', page)
        self.assertIn('id="report-findings"', page)


class ReportHeadTests(Batch5Page):
    def test_inline_status_no_brackets_no_banner(self):
        page = self.page()
        script = self.asset('app.js')
        self.assertIn('<div class="report-head">', page)
        self.assertIn('<h2>Report</h2>', page)
        self.assertIn('id="report-status"', page)
        self.assertNotIn('(not yet verified)', page)
        self.assertNotIn('(not yet verified)', script)
        self.assertNotIn('id="report-heading"', page)
        self.assertNotIn('id="report-banner"', page)
        for marker in ('reportStatus(c)', "rstat.className='chip '+rs.tone",
                       'rstat.textContent=rs.text'):
            self.assertIn(marker, script)


class CompactChoiceTests(Batch5Page):
    def test_compact_option_list(self):
        script = self.asset('app.js')
        for marker in ("t.textContent=o.name", "s.className='tested'",
                       "lab.classList.add('selected')"):
            self.assertIn(marker, script)
        self.assertNotIn('t.textContent=o.label', script)
        css = self.asset('style.css')
        self.assertIn('#step-design-choice', css)
        choice = css[css.index('#step-design-choice'):]
        self.assertIn('flex-direction: column',
                      choice[:choice.index('}')])
        for marker in ('.design-opt.selected', '.design-opt .tested',
                       'white-space: nowrap'):
            self.assertIn(marker, css)


class UsageRowTests(Batch5Page):
    def test_key_value_lines_and_one_row(self):
        script = self.asset('app.js')
        for marker in ('usage-lines', "key.className='ukey'",
                       "'Calls'", "'Tokens'", "'Cached'", "'Time'",
                       "'not reported'",
                       "if(k==='Other / not itemized')continue"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        cards = css[css.index('.usage-cards'):]
        self.assertIn('flex-wrap: nowrap', cards[:cards.index('}')])
        for marker in ('.usage-card.usage-total', '.usage-lines',
                       '.usage-lines .ukey', 'flex: 1 1 0'):
            self.assertIn(marker, css)

    def test_lines_have_no_bullets_keys_muted(self):
        css = self.asset('style.css')
        lines = css[css.index('.usage-lines'):]
        head = lines[:lines.index('}')]
        self.assertIn('list-style: none', head)
        self.assertIn('padding: 0', head)
        key = css[css.index('.usage-lines .ukey'):]
        key = key[:key.index('}')]
        self.assertIn('color: var(--muted)', key)
        self.assertIn('min-width:', key)

    @unittest.skipUnless(HAS_NODE, 'node is required')
    def test_unknown_tokens_line_with_node(self):
        script = self.asset('app.js')
        lines = []
        for name in ('fmtNum', 'fmtDur', 'usageCard'):
            match = re.search(r'^function %s\(.*$' % name, script, re.M)
            self.assertIsNotNone(match, name)
            lines.append(match.group(0))
        probe = ('\n'.join(lines) +
                 '\nglobal.document = {createElement: t => '
                 '({tag: t, className: "", textContent: "", kids: [], '
                 'append(...k) { this.kids.push(...k); }})};'
                 '\nconst card = usageCard("Muse Voice", {calls: 2}, '
                 'false);'
                 '\nconsole.log(JSON.stringify('
                 'card.kids[1].kids.map(li => li.kids[0].textContent + '
                 'li.kids[1].textContent)));')
        proc = subprocess.run(['node', '-e', probe], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         ['Calls: 2', 'Tokens: not reported', 'Cached: —',
                          'Time: 0:00'])


class EvalFullWidthTests(Batch5Page):
    def test_sidebar_hidden_on_evaluation_page(self):
        script = self.asset('app.js')
        for marker in ("$('sidebar').hidden=true",
                       "$('sidebar-toggle').hidden=true",
                       "classList.add('eval-full')"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        self.assertIn('.layout.eval-full', css)
        block = css[css.index('.layout.eval-full'):]
        self.assertIn('grid-template-columns: minmax(0, 1fr)',
                      block[:block.index('}')])
        page = self.page()
        self.assertIn('>Analysis<', page)


class FileLabelTests(Batch5Page):
    def test_label_markup_and_truncation(self):
        script = self.asset('app.js')
        for marker in ("fn.className='file-label'",
                       'fn.title=c.image_name', 'excerpt', 'meta'):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('.history-open .file-label', 'width: fit-content',
                       'text-overflow: ellipsis',
                       'color: var(--muted)'):
            self.assertIn(marker, css)


if __name__ == '__main__':
    unittest.main()
