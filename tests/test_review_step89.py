"""Step 89: UI asset tests independent of Windows line endings.
Tests only; no app code changed. Offline."""
import re
import unittest

from tests.test_review_step75 import Step75Page


def _function(script, name):
    match = re.search(r'^(async function|function) %s\(.*$' % name,
                      script, re.M)
    assert match is not None, name
    return match.group(0)


EVAL_DIMS_RE = r'^const EVAL_DIMS=\[.*?\];$'


class LineEndingTests(Step75Page):
    def test_asset_and_page_have_no_cr(self):
        self.assertNotIn('\r', self.asset('app.js'))
        self.assertNotIn('\r', self.page('/'))

    def test_crlf_snippet_matches_after_normalise(self):
        crlf = ("const EVAL_DIMS=['a','b'];\r\n"
                'async function hello(){return 1}\r\n')
        self.assertIsNone(re.search(EVAL_DIMS_RE, crlf, re.M))
        script = crlf.replace('\r\n', '\n')
        self.assertIsNotNone(re.search(EVAL_DIMS_RE, script, re.M))
        self.assertEqual(_function(script, 'hello'),
                         'async function hello(){return 1}')


if __name__ == '__main__':
    unittest.main()
