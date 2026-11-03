"""Owner review step 77: evaluation phone overflow + header wrap (UI only)."""
import re
import unittest

from tests.test_review_step75 import Step75Page


def _flat(asset):
    return re.sub(r'\s+', ' ', asset)


def _block(css, selector):
    start = css.index(selector)
    brace = css.index('{', start)
    return css[start:css.index('}', brace)]


class PhoneOverflowTests(Step75Page):
    def test_shrinkable_children(self):
        css = _flat(self.asset('style.css'))
        self.assertIn('min-width: 0', _block(css, '.eval-main {'))
        self.assertIn('min-width: 0', _block(css, '.eval-main article {'))
        self.assertIn('min-width: 0',
                      _block(css, '#evaluation .score-card {'))

    def test_table_scroll_contained(self):
        css = _flat(self.asset('style.css'))
        self.assertIn('overflow-x: auto', _block(css, '.table-scroll {'))
        scoped = _block(css, '#evaluation .table-scroll {')
        for marker in ('display: block', 'max-width: 100%'):
            self.assertIn(marker, scoped)

    def test_headline_cards_grid(self):
        css = _flat(self.asset('style.css'))
        grid = _block(css, '#evaluation .score-cards {')
        for marker in ('display: grid',
                       'repeat(auto-fit, minmax(140px, 1fr))'):
            self.assertIn(marker, grid)


class HeaderWrapTests(Step75Page):
    def test_headers_wrap_between_words(self):
        css = _flat(self.asset('style.css'))
        head = _block(css, '#evaluation th {')
        for marker in ('white-space: normal', 'word-break: keep-all',
                       'overflow-wrap: normal'):
            self.assertIn(marker, head)
        self.assertNotIn('nowrap', head)

    def test_cells_keep_nowrap(self):
        css = _flat(self.asset('style.css'))
        for marker in ('#eval-case-rows td:nth-child(2)',
                       '#eval-case-rows td:nth-child(n+6)',
                       '#eval-score-rows td:first-child',
                       '#eval-dim-rows td'):
            self.assertIn(marker, css)
        self.assertIn('white-space: nowrap',
                      _block(css, '#evaluation td .chip {'))


if __name__ == '__main__':
    unittest.main()
