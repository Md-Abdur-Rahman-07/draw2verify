"""Step 100: README quick links. Offline only."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _github_slug(heading):
    """GitHub heading anchor: lowercase, spaces to hyphens."""
    slug = re.sub(r'[^a-z0-9 -]', '', heading.lower())
    return '-'.join(slug.split())


class QuickLinksTests(unittest.TestCase):
    def test_every_anchor_matches_a_heading(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        line = next(line for line in readme.splitlines()
                    if line.startswith('**Quick links:**'))
        anchors = re.findall(r'\(#([a-z0-9-]+)\)', line)
        self.assertTrue(anchors)
        slugs = {_github_slug(heading) for heading in
                 re.findall(r'^## (.+)$', readme, re.M)}
        for anchor in anchors:
            self.assertIn(anchor, slugs)


if __name__ == '__main__':
    unittest.main()
