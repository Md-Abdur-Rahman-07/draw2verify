"""Step 90: Limitations dialog and README markers. Offline only."""
import unittest

from tests.test_review_step75 import Step75Page

BULLETS = (
    'No transistors, op-amps, ICs (for example 555), '
    'microcontrollers, transformers or digital logic: the agent says '
    'the circuit is unsupported.',
    'Diodes and LEDs use 5 generic models (1N4148, red, green, blue, '
    'white LED). Results are close, not exact for a specific part. '
    'Reverse breakdown is not checked by the second solver.',
    'Drawings must be readable. Clear hand drawings were tested; '
    'messy photos are less tested. When unsure, the agent asks you.',
    'Small circuits work best; very large circuits make the '
    'blind-reading comparison slow.',
    '"Verified" means evidence and simulations agree. It is not a '
    'hardware measurement.',
    'Needs internet and a Meta Model API key; runs locally on your '
    'computer.',
    'The evaluation is small: 30 hand-drawn circuits, answer keys '
    'reviewed by the author.',
)


class LimitationsDialogTests(Step75Page):
    def test_dialog_present(self):
        page = self.page('/')
        for marker in ('id="limitations-btn"', '>Limitations</button>',
                       'id="limitations"',
                       'aria-labelledby="limitations-title"',
                       'id="limitations-title"',
                       'What Draw2Verify cannot do (yet)',
                       'id="limitations-close"'):
            self.assertIn(marker, page)
        for bullet in BULLETS:
            self.assertIn(bullet, page)

    def test_wiring_present(self):
        script = self.asset('app.js')
        for marker in ("$('limitations-btn').onclick",
                       "$('limitations').showModal()",
                       "$('limitations-close').onclick",
                       "$('limitations').addEventListener('close'"):
            self.assertIn(marker, script)
        self.assertNotIn('innerHTML', script)


class ReadmeStep90Tests(unittest.TestCase):
    def test_updates(self):
        import pathlib
        readme = (pathlib.Path(__file__).resolve().parent.parent
                  / 'README.md').read_text(encoding='utf-8')
        self.assertIn('## Known limitations', readme)
        for bullet in BULLETS:
            self.assertIn(bullet, readme)
        for marker in ('5 generic models (1N4148, red, green, blue, '
                       'white LED)',
                       'DC results with diodes/LEDs are also '
                       'cross-checked by the independent solver (added '
                       'after the evaluation)',
                       '## Extra tests after the evaluation (W01–W05)',
                       '| Case | What it tries | Expected result |',
                       '| W01 |', '| W02 |', '| W03 |', '| W04 |', '| W05 |',
                       'Run them from the Evaluation page: choose Wider scope.',
                       'Run wider-20261104-103439-9dfc60a1 (frozen, '
                       'commit 9361bcc)'):
            self.assertIn(marker, readme)
        self.assertNotIn('A second physics check for LED/diode circuits.',
                         readme)


if __name__ == '__main__':
    unittest.main()
