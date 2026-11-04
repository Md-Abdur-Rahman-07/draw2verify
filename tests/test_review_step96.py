"""Step 96: scorer fix for unsupported cases (added after the run) +
Limitations wording. Offline only.

The frozen-scores test below pins the held-out and development
scores.json/scores.md bytes: the _out_claim_numbers fix must not change
them (only the wider run was re-scored).
"""
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BULLET = ('Draw2Verify is a hackathon prototype, not a production tool. '
          'The circuit scope was kept deliberately small, so that every '
          'supported answer can be checked twice (simulator and '
          'independent solver) and verified before you see it. Wider '
          'scope (transistors, op-amps, ICs) is on the roadmap.')

FIX_LINE = ('Scorer fix after the wider run: component values next to '
            'OUT are no longer counted as a voltage claim; the wider run '
            'was re-scored (not re-run); held-out and development scores '
            'are unchanged.')

# scores.json/scores.md bytes before the Step 96 fix; re-scoring the
# held-out and development runs must reproduce them exactly.
FROZEN_SCORES = {
    'dev-20261101-151649-18004fb2': {
        'scores.json': '7985065a43a53ed9e93de7d5b11d23004b613de'
                       '2e55fcc26fc7dd64739f9c846',
        'scores.md': '556753c07ce91ae0384c9980a42d4dd2cdd135b5e4dfc'
                     '894588f9a7194171736'},
    'dev-20261101-161446-c33a5266': {
        'scores.json': 'de4041da21678cab1328aa796d0c7f20c63e2722a61a'
                       '0dfdcd63bec9b0857408',
        'scores.md': '25179bf0ea5ac6a780d0ee4ff4d26f3408840532d36d'
                     '2d6371575f502a0d4b1a'},
    'dev-20261101-173150-423cde74': {
        'scores.json': 'bb0fe50cf195879ee6ad6cbb2133679bd5105e2c40864'
                       'eae0a0e84abb5a511da',
        'scores.md': '852ebf355bdf03abf815146e0a6ab7184c0e7da2955f309'
                     '442346d7639742435'},
    'dev-20261103-185629-930f3d36': {
        'scores.json': '05869a16f4b58225191ebdf13b0e11ad8798b5734935f'
                       '9a39d7600b8b31260a4',
        'scores.md': '4ed09b8f7c23fe4bbcf6a722a0c27df376554edb729095'
                     '4651c2d2bfb7d21662'},
    'heldout-20261102-064246-103d4017': {
        'scores.json': '6fd19611ed83a647b1aecfbe874f3aa97b7341d9f5739'
                       'e5330a9c20b2034ddca',
        'scores.md': 'd22c27a60298fbb4f7c48425c7395046d7a0862ca29a659'
                     'aad15a838598ba6f8'},
    'heldout-20261102-075851-51a96165': {
        'scores.json': '9b1d2845af4e007723ce2b76e25b09c4b4f37e9aca526'
                       'e4c31ed7e766d71094f',
        'scores.md': '1305898493284a581f1767d5edb625ba7e5508276771d411'
                     'cda13442fa80b3bc'},
}


class FrozenScoresTests(unittest.TestCase):
    def test_heldout_and_dev_scores_unchanged(self):
        results = ROOT / 'evaluation' / 'results'
        self.assertEqual(len(FROZEN_SCORES), 6)
        for run_id, files in sorted(FROZEN_SCORES.items()):
            for name, want in sorted(files.items()):
                blob = (results / run_id / name).read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(), want,
                                 '%s %s' % (run_id, name))


class LimitationsWordingTests(unittest.TestCase):
    def test_first_bullet_in_sync(self):
        page = (ROOT / 'ui' / 'templates' / 'index.html').read_text(
            encoding='utf-8')
        dialog = page[page.index('id="limitations-title"'):]
        first_li = dialog[dialog.index('<li>') + len('<li>'):]
        first_li = first_li[:first_li.index('</li>')]
        self.assertEqual(first_li, BULLET)
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index('## Known limitations'):]
        section = section[:section.index('## Roadmap')]
        bullets = [line[2:] for line in section.splitlines()
                   if line.startswith('- ')]
        self.assertGreaterEqual(len(bullets), 2)
        self.assertEqual(bullets[0], BULLET)
        self.assertEqual(bullets[0], first_li)

    def test_roadmap_lists_wider_scope(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index('## Roadmap'):]
        section = section[:section.index('## License')]
        for marker in ('Transistors and op-amps',
                       'More diode/LED models',
                       'Messy-photo robustness',
                       'Larger circuits'):
            self.assertIn(marker, section)


class Step96DocsTests(unittest.TestCase):
    def test_changelog_and_results_note(self):
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn('Step 96', changelog)
        self.assertIn(FIX_LINE, changelog)
        results = (ROOT / 'docs' / 'EVALUATION_RESULTS.md').read_text(
            encoding='utf-8')
        self.assertIn(FIX_LINE, results)


if __name__ == '__main__':
    unittest.main()
