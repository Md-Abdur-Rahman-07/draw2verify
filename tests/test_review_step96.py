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

# LF-normalised scores.json/scores.md hashes from before the Step 96
# fix; re-scoring the held-out and development runs must reproduce
# them exactly (line endings may differ per checkout).
FROZEN_SCORES = {
    'dev-20261101-151649-18004fb2': {
        'scores.json': '356fc0573416e015fcfb2dbb246130bbc93f190797dd'
                       '784f1460db3a680add1d',
        'scores.md': 'd7e27bf708e6fcdcb5ed9cc98d1e37bd226aebb585e608'
                     'cac02e27e74676fc7a'},
    'dev-20261101-161446-c33a5266': {
        'scores.json': 'c47d0691c9cf975e1cf8f554f380b0a61a43a786cafe'
                       '2e6a93e2d4006296acb6',
        'scores.md': '3628ea3dbca4af448a497f9da9954560993fd637aaef01'
                     '773b2cb0bc31c5ef2b'},
    'dev-20261101-173150-423cde74': {
        'scores.json': 'bc284957ed61708687e6c17b6ae11c6def79f141ce10'
                       '37e43b4f47251766cfa7',
        'scores.md': '7d315daebbae830db8eb48e978c0fd45e81f08d7fae8f1'
                     '742a9ff47d95b29d37'},
    'dev-20261103-185629-930f3d36': {
        'scores.json': 'dab0065de95f221f36588883e1918bb41d52871c5d689'
                       '9d64669d8be9dd63447',
        'scores.md': '68bee3c78a2411614d8eac76317ef7b316150481376e62'
                     'f4692cb39e265aa3cd'},
    'heldout-20261102-064246-103d4017': {
        'scores.json': '8a718874ac2f562b56426d64e1e768f0420cbc156241'
                       'b427796c9ab1f5b3b181',
        'scores.md': '5da418e8fa16f31aeff7a0347a569d525d06ae026b010b'
                     '1266ccdc2181063b1d'},
    'heldout-20261102-075851-51a96165': {
        'scores.json': 'd3e0eb55a9488f494f051bac2cbfcfa067c17cff1128e'
                       '367b7b73d09a92105fc',
        'scores.md': '041a35436aadb5ed8e2015220a6eab270f7967f49c5d1b'
                     '1d577837cc45a8633c'},
}


class FrozenScoresTests(unittest.TestCase):
    def test_heldout_and_dev_scores_unchanged(self):
        results = ROOT / 'evaluation' / 'results'
        self.assertEqual(len(FROZEN_SCORES), 6)
        for run_id, files in sorted(FROZEN_SCORES.items()):
            for name, want in sorted(files.items()):
                blob = (results / run_id / name).read_bytes()
                digest = hashlib.sha256(
                    blob.replace(b'\r\n', b'\n')).hexdigest()
                self.assertEqual(digest, want, '%s %s' % (run_id, name))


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
