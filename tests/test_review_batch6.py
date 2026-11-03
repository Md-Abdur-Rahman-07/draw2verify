"""Owner review batch 6 (UI only): dialog cards, compare order, design
thumbnails, report link, Downloads-before-Usage, header column,
wording, eval CSS. Offline only."""
import unittest

from ui.app import app


class Batch6Page(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def page(self):
        with self.client.get('/') as response:
            return response.text

    def asset(self, name):
        with self.client.get('/static/%s' % name) as response:
            return response.text

    def dialog(self, page, dialog_id):
        start = page.index('<dialog id="%s"' % dialog_id)
        end = page.index('</dialog>', start)
        return page[start:end]


class DialogCardTests(Batch6Page):
    def test_analysis_steps_are_numbered_cards(self):
        page = self.page()
        body = self.dialog(page, 'how-analysis')
        for marker in ('class="how-steps"', 'class="how-step"',
                       'class="how-num"', '<strong>Upload</strong>',
                       '<strong>Analyze</strong>', '<strong>Verify</strong>',
                       '<strong>Feedback</strong>',
                       '<strong>Choose and download</strong>'):
            self.assertIn(marker, body)
        self.assertEqual(body.count('class="how-step"'), 5)
        self.assertNotIn('<li>', body)
        for model in ('Muse Spark', 'ngspice', 'Muse Wonder',
                      'Muse Voice'):
            self.assertIn('class="model-tag">%s<' % model, body)
        self.assertIn(
            '<p class="how-note">Verified means supported by evidence '
            'and simulation, not a hardware test.</p>', body)
        self.assertIn('id="demo"', body)
        self.assertIn('id="how-analysis-close" class="primary"', body)

    def test_evaluation_dialog_same_styling(self):
        page = self.page()
        body = self.dialog(page, 'how-evaluation')
        self.assertIn('class="how-steps"', body)
        self.assertEqual(body.count('class="how-step"'), 4)
        self.assertNotIn('<li>', body)
        self.assertIn('id="how-evaluation-close" class="primary"', body)
        css = self.asset('style.css')
        for marker in ('.how-steps', '.how-step', '.how-num',
                       '.model-tag', '.how-note'):
            self.assertIn(marker, css)


class CompareOrderTests(Batch6Page):
    def test_goal_then_schematic_then_title(self):
        page = self.page()
        for suffix in ('-a', '-b'):
            goal = page.index('id="compare-goal%s"' % suffix)
            sch = page.index('id="compare-sch%s"' % suffix)
            title = page.index('id="compare-title%s"' % suffix)
            self.assertLess(goal, sch)
            self.assertLess(sch, title)


class DesignThumbTests(Batch6Page):
    def test_thumbnails_markup_and_renderer(self):
        page = self.page()
        self.assertIn('<div id="step-design-thumbs">', page)
        self.assertIn('id="step-design-selected"', page)
        self.assertNotIn('step-design-original', page)
        script = self.asset('app.js')
        for marker in ('renderDesignThumbs', 'design-thumb', 'thumb-sch',
                       'thumb-cap', 'cap.append(goalChip(d.goal))',
                       'Schematic.draw', "showTab('compare')",
                       "$('tab-compare').scrollIntoView()",
                       "'Selected: '+selectionValue(c)"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('#step-design-thumbs', '.design-thumb',
                       '.thumb-sch', '.thumb-cap'):
            self.assertIn(marker, css)


class StepLinkTests(Batch6Page):
    def test_report_and_details_buttons(self):
        page = self.page()
        for marker in ('id="report-details" class="step-link"',
                       'aria-label="Open report details"', 'Report →',
                       'id="verify-details" class="step-link"',
                       'aria-label="Open verification details"',
                       'Details →'):
            self.assertIn(marker, page)
        script = self.asset('app.js')
        for marker in ("$('report-details').onclick",
                       "showTab('report')",
                       "$('tab-report').scrollIntoView()",
                       "$('tabbtn-report').focus()",
                       "$('verify-details').onclick",
                       "showTab('verification')"):
            self.assertIn(marker, script)
        css = self.asset('style.css')
        for marker in ('.step-link', '.step-link:hover',
                       '.step-link:focus-visible'):
            self.assertIn(marker, css)

    def test_step1_report_prominent(self):
        css = self.asset('style.css')
        block = css[css.index('#step-analysis-report'):]
        head = block[:block.index('}')]
        self.assertIn('1.08rem', head)
        self.assertIn('color: var(--text)', head)


class StepOrderTests(Batch6Page):
    def test_downloads_before_usage(self):
        page = self.page()
        downloads = page.index('4 · Downloads')
        usage = page.index('5 · Usage')
        self.assertLess(downloads, usage)
        self.assertNotIn('4 · Usage', page)
        self.assertNotIn('5 · Downloads', page)


class HeaderColumnTests(Batch6Page):
    def test_actions_status_note_in_right_column(self):
        page = self.page()
        clarify = page.index('id="clarification"')
        order = ['id="case-title"', 'id="status"', 'class="case-head"',
                 'id="task-text"', 'id="working-line"',
                 'id="investigate"', 'id="verify"', 'id="continue"',
                 'The verifier is separate', 'id="clarification"']
        positions = [page.index(m) for m in order]
        for first, second in zip(positions, positions[1:]):
            self.assertLess(first, second)
        self.assertLess(positions[-2], clarify)

    def test_downloads_wording(self):
        script = self.asset('app.js')
        self.assertIn('Verified. Choose your design in Downloads.',
                      script)
        self.assertNotIn('Compare & simulate tab', script)


class CompactRowTests(Batch6Page):
    def test_rows_left_aligned(self):
        css = self.asset('style.css')
        block = css[css.index('.design-opt {'):]
        head = block[:block.index('}')]
        self.assertIn('justify-content: flex-start', head)
        self.assertIn('text-align: left', head)
        self.assertNotIn('space-between', head)


class EvalCssTests(Batch6Page):
    def test_centred_content_and_plain_runs(self):
        css = self.asset('style.css')
        block = css[css.index('.layout.eval-full .content>section'):]
        head = block[:block.index('}')]
        self.assertIn('margin-left: auto', head)
        self.assertIn('margin-right: auto', head)
        runs = css[css.index('#eval-runs'):]
        head = runs[:runs.index('}')]
        self.assertIn('list-style: none', head)
        self.assertIn('padding: 0', head)


class Step74HeaderTests(Batch6Page):
    def test_status_chip_in_title_row_and_enlarged(self):
        page = self.page()
        row = page[page.index('<div class="row">'):
                   page.index('class="case-head"')]
        self.assertIn('id="case-title"', row)
        self.assertIn('id="status" class="chip status-big"', row)
        self.assertNotIn('id="status"',
                         page[page.index('id="task-text"'):
                              page.index('id="working-line"')])
        script = self.asset('app.js')
        self.assertIn("'chip status-big '+statusTone(chipStatus)", script)
        css = self.asset('style.css')
        big = css[css.index('.status-big'):]
        head = big[:big.index('}')]
        for marker in ('font-size: 15px', 'padding: 6px 14px',
                       'font-weight: 600', 'border-radius: 999px'):
            self.assertIn(marker, head)

    def test_empty_lines_collapse_note_close(self):
        page = self.page()
        self.assertIn('class="muted header-note">The verifier is separate',
                      page)
        css = self.asset('style.css')
        self.assertIn('#action-error:empty', css)
        self.assertIn('#correction-round:empty', css)
        collapse = css[css.index('#action-error:empty'):]
        head = collapse[:collapse.index('}')]
        self.assertIn('display: none', head)
        note = css[css.index('.header-note'):]
        self.assertIn('margin-top: 8px', note[:note.index('}')])


class OverallWordingTests(Batch6Page):
    def test_goal_shown_separately(self):
        script = self.asset('app.js')
        self.assertIn('(the goal status is shown separately in the '
                      'report)', script)
        self.assertNotIn('reported separately', script)


if __name__ == '__main__':
    unittest.main()
