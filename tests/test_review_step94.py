"""Step 94: evaluation page polish + new W04 photo (UI + manifest/docs
only). Offline only."""
import hashlib
import json
import unittest
from pathlib import Path

from tests.test_review_step75 import Step75Page

ROOT = Path(__file__).resolve().parent.parent
RETAKE_LINE = ("W04's photo was retaken on 4 Nov because the first photo "
               "was too unclear (R1 was misread); the circuit and values "
               "are unchanged.")


class SuiteLabelTests(Step75Page):
    def test_short_suite_label(self):
        page = self.page('/evaluation')
        self.assertIn('Wider scope</strong> \u2014 5 extra cases</span>',
                      page)
        self.assertNotIn('(LEDs, diode, filter, transistor)', page)


class ReportBoxStyleTests(Step75Page):
    def test_boxes_have_own_class(self):
        page = self.page('/evaluation')
        self.assertIn('id="eval-report-a" class="eval-report-box"', page)
        self.assertIn('id="eval-report-b" class="eval-report-box"', page)

    def test_box_css(self):
        css = self.asset('style.css')
        box = css[css.index('.eval-report-box {'):
                   css.index('.eval-report-box h3 {')]
        for marker in ('background: var(--bg)',
                       'border: 1px solid var(--border)',
                       'border-radius: 8px',
                       'padding: 16px'):
            self.assertIn(marker, box)
        title = css[css.index('.eval-report-box h3 {'):]
        self.assertIn('font-weight: 700', title[:200])
        grid = css[css.index('.eval-report-grid {'):]
        self.assertIn('gap: 16px', grid[:300])
        phone = css[css.index('@media (max-width: 800px)',
                              css.index('.eval-report-box h3 {')):]
        self.assertIn('.eval-report-grid', phone[:300])
        self.assertIn('grid-template-columns: 1fr', phone[:300])


class W04PhotoTests(unittest.TestCase):
    def test_manifest_hash_matches_new_photo(self):
        manifest = json.loads(
            (ROOT / 'seeds' / 'manifest.json').read_text(encoding='utf-8'))
        entries = {entry['id']: entry for entry in manifest['cases']}
        for case_id in ('W01', 'W02', 'W03', 'W04', 'W05'):
            entry = entries[case_id]
            digest = hashlib.sha256(
                (ROOT / 'seeds' / entry['image']).read_bytes()).hexdigest()
            self.assertEqual(entry['image_sha256'], digest, case_id)
        self.assertEqual(
            entries['W04']['image_sha256'],
            '117a455bad832e278c8f0fc2731d09668cf7159a632712d97418d7daff40559b')

    def test_retake_line_in_docs(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index('## Extra tests after the evaluation'):]
        self.assertIn(RETAKE_LINE, section)
        results = (ROOT / 'docs' / 'EVALUATION_RESULTS.md').read_text(
            encoding='utf-8')
        wider = results[results.index('A wider-scope suite (W01\u2013W05)'):]
        self.assertIn(RETAKE_LINE, wider)
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn(RETAKE_LINE, changelog)
        self.assertIn('Step 94', changelog)


if __name__ == '__main__':
    unittest.main()
