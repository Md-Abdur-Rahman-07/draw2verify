"""Step 85: evaluation side-panel scrolling + README app-run option.
Offline only; no network calls."""
import re
import unittest
from pathlib import Path

from tests.test_review_step75 import Step75Page

ROOT = Path(__file__).resolve().parent.parent


def _flat(asset):
    return re.sub(r'\s+', ' ', asset)


def _side_blocks(css):
    blocks = []
    pos = 0
    while True:
        start = css.find('.eval-side {', pos)
        if start == -1:
            return blocks
        brace = css.index('{', start)
        blocks.append(css[start:css.index('}', brace)])
        pos = brace + 1


class SideScrollTests(Step75Page):
    def test_desktop_side_scrolls(self):
        css = _flat(self.asset('style.css'))
        desktop = _side_blocks(css)[0]
        for marker in ('position: sticky', 'top: 16px',
                       'max-height: calc(100vh - 32px)',
                       'overflow-y: auto',
                       'overscroll-behavior: contain',
                       'scrollbar-width: thin'):
            self.assertIn(marker, desktop)

    def test_phone_side_resets(self):
        css = _flat(self.asset('style.css'))
        blocks = _side_blocks(css)
        self.assertEqual(len(blocks), 2)
        for marker in ('position: static', 'flex: none',
                       'max-height: none', 'overflow: visible'):
            self.assertIn(marker, blocks[1])
        media = css.index('@media (max-width: 999px) {')
        self.assertGreater(css.index('.eval-side {',
                                     css.index('.eval-side {') + 1),
                           media)


class ReadmeRunTests(unittest.TestCase):
    def test_option_a_steps(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index('## Running the evaluation'):]
        option_a = section.index('### Option A: from the app (easiest)')
        option_b = section.index('### Option B: command line')
        self.assertLess(option_a, option_b)
        app_part = section[option_a:option_b]
        for marker in (r'.\.venv\Scripts\python.exe app.py',
                       'http://127.0.0.1:5000/evaluation',
                       'Development (10 practice cases)',
                       'Held-out (20 final-test cases)',
                       'type case ids (e.g. D01)',
                       'a token limit',
                       'Click Run evaluation',
                       'which model is working',
                       'scored automatically (no AI in scoring)',
                       'Runs grid',
                       'D09, E18, E19',
                       'asking is the correct behaviour',
                       'the recorded score does not change',
                       '![Run an evaluation from the app]'
                       '(docs/images/evaluation-run.png)',
                       'calls the Meta Model API with your key',
                       'one development case takes a few minutes'):
            self.assertIn(marker, app_part)

    def test_option_b_kept(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        section = readme[readme.index('## Running the evaluation'):]
        cli_part = section[section.index('### Option B: command line'):]
        for marker in ('agent only sees the image and the task',
                       '-m evaluation.runner --split dev',
                       '--split heldout --max-cases 2',
                       'Freeze rule:',
                       '`--cases`, `--max-cases`, `--max-tokens`, '
                       '`--allow-dirty`',
                       '-m evaluation.scorer RUN_ID',
                       'The runner never reads the answer keys; the '
                       'scorer loads them only after the run\'s outputs '
                       'are saved. Both options use the same runner and '
                       'scorer.'):
            self.assertIn(marker, cli_part)
        self.assertNotIn('offers the same run/score flow', section)
        for banned in ('price', 'cost', 'payment'):
            self.assertNotIn(banned, section.lower())

    def test_readme_images_exist(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        links = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', readme)
        self.assertGreater(len(links), 0)
        for link in links:
            self.assertTrue((ROOT / link).is_file(), link)


if __name__ == '__main__':
    unittest.main()
