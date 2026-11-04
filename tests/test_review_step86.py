"""Step 86: judging cleanup. Internal notes removed, Muse Code
highlight, clear setup guide, preflight summary. Offline only;
preflight tests use patched env, no network calls."""
import io
import os
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import preflight

ROOT = Path(__file__).resolve().parent.parent


def _run_preflight(env, which):
    buffer = io.StringIO()
    with patch.dict(os.environ, env, clear=True):
        with patch('shutil.which', return_value=which):
            with redirect_stdout(buffer):
                preflight.main()
    return buffer.getvalue()


READY_ENV = {
    'MODEL_API_KEY': 'test-key-not-a-secret',
    'META_API_BASE_URL': 'https://api.test.invalid/v1',
    'AGENT_MODEL': 'test-agent',
    'READER_MODEL': 'test-reader',
    'VERIFIER_MODEL': 'test-verifier',
    'TRANSCRIBE_MODEL': 'test-transcribe',
    'NGSPICE_PATH': 'ngspice',
}


class PreflightSummaryTests(unittest.TestCase):
    def test_ready_summary(self):
        out = _run_preflight(READY_ENV, 'C:/fake/ngspice')
        self.assertIn(
            'No request was sent. If every line above says '
            'configured/found, start the app with: python app.py', out)
        self.assertIn('Ready for live analysis', out)
        self.assertNotIn('milestone 3, step 1', out)
        self.assertNotIn('test-key-not-a-secret', out)

    def test_not_ready_lists_names_only(self):
        out = _run_preflight({'META_API_BASE_URL': ''}, None)
        self.assertIn(
            'Not ready yet: missing MODEL_API_KEY, META_API_BASE_URL, '
            'AGENT_MODEL, READER_MODEL, VERIFIER_MODEL, '
            'TRANSCRIBE_MODEL, ngspice', out)
        self.assertNotIn('Ready for live analysis', out)


class ReadmeCleanupTests(unittest.TestCase):
    def test_no_removed_references(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for gone in ('handbook/', 'STATUS.md', 'DEMO_SCRIPT',
                     'demo script', 'objective.md', 'AGENTS.md',
                     'MUSE_CODE_PROMPTS', '00_OVERVIEW'):
            self.assertNotIn(gone, readme)
        self.assertIn('docs/                     Evaluation results, '
                      'data contracts, images', readme)
        self.assertFalse((ROOT / 'handbook').exists())
        self.assertTrue((ROOT / 'docs/CONTRACTS.md').is_file())

    def test_hackathon_and_muse_code_sections(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for marker in ('31 Oct - 4 Nov 2026',
                       '3-4 Nov: UI polish, evaluation page, reader '
                       'cut-off fix and simpler questions (added after '
                       'the evaluation)',
                       'See CHANGELOG.md for the dated build log.',
                       '## How Muse Code was used',
                       "Meta's Muse Code coding agent wrote the code",
                       'more than 80 focused steps',
                       'never let runtime tools touch ground_truth/',
                       'a network guard makes any test that tries to '
                       'call the API fail',
                       '68 commits from 29 Oct to 4 Nov 2026',
                       'more than 700 tests',
                       'Muse Spark (agent and reader)',
                       'Muse Wonder (blind second reading and claims '
                       'judge)',
                       'Muse Voice (speech to text)'):
            self.assertIn(marker, readme)
        self.assertLess(readme.index('## Built during the hackathon'),
                        readme.index('## How Muse Code was used'))

    def test_setup_guide(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index('## Setup'):
                         readme.index('## Running the evaluation')]
        for marker in ('### What you need',
                       'Python 3.12 or newer',
                       '### 1. Get the code',
                       'git clone https://github.com/Md-Abdur-Rahman-07/'
                       'draw2verify.git',
                       'cd draw2verify',
                       '### 2. Install Python packages',
                       '### 3. Install ngspice',
                       'ngspice.sourceforge.io/download.html',
                       r'C:\Spice64\bin\ngspice_con.exe',
                       '### 4. Add your settings',
                       'Copy-Item .env.example .env',
                       'cp .env.example .env',
                       'MODEL_API_KEY=<your Meta Model API key>',
                       'NGSPICE_PATH=<path from step 3>',
                       'already filled in',
                       '### 5. Check and start',
                       'scripts/preflight.py',
                       '"Ready for live analysis"',
                       'http://127.0.0.1:5000',
                       '### Try it in 2 minutes',
                       'seeds/images/dev/dev_01_loaded_divider.png',
                       '### No API key? You can still look around',
                       'Open the two example cases in the sidebar',
                       'D01 verified with a tested proposal',
                       'D09 asked a question, was corrected once, then '
                       'verified',
                       '-m unittest discover -s tests -v',
                       '### Troubleshooting',
                       'ngspice_con.exe, not ngspice.exe',
                       'MODEL_API_KEY not configured',
                       'model service problem'):
            self.assertIn(marker, section)
        self.assertTrue((ROOT / 'seeds/images/dev/dev_01_loaded_divider.png'
                        ).is_file())

    def test_readme_links_exist(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        targets = re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', readme)
        checked = 0
        for target in targets:
            if re.match(r'(https?://|mailto:|#)', target):
                continue
            path = (ROOT / target.split('#')[0]).resolve()
            self.assertTrue(str(path).startswith(str(ROOT)), target)
            self.assertTrue(path.is_file(), target)
            checked += 1
        self.assertGreater(checked, 0)


if __name__ == '__main__':
    unittest.main()
