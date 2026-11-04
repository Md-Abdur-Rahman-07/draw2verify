"""Step 90: Limitations dialog and README markers. Offline only."""
import unittest

from tests.test_review_step75 import Step75Page

BULLETS = (
    'Circuits: resistors, capacitors, inductors, voltage and current '
    'sources, diodes (1N4148) and LEDs (red, green, blue, white; '
    'generic models).',
    'Analyses: DC voltages and currents, DC sweeps, time response '
    '(step), frequency response, and testing a proposed change.',
    'Transistors, op-amps, ICs (for example 555), microcontrollers, '
    'transformers and digital logic. These are reported as '
    'unsupported, without numbers.',
    'Diode and LED results use generic models: close, not exact, for '
    'a specific part.',
    'Clear drawings work best. When a value or connection is unclear, '
    'the agent asks.',
    '"Verified" means the evidence and two independent calculations '
    'agree. It is not a hardware measurement.',
    'Needs internet and a Meta Model API key; runs on your computer.',
    'Tested on 35 hand-drawn circuits; answer keys reviewed by the '
    'author.',
)


class LimitationsDialogTests(Step75Page):
    def test_dialog_present(self):
        page = self.page('/')
        for marker in ('id="limitations-btn"', '>Scope</button>',
                       'id="limitations"',
                       'aria-labelledby="limitations-title"',
                       'id="limitations-title"',
                       'Scope and limitations',
                       '<h3>Supported</h3>',
                       '<h3>Not supported yet</h3>',
                       '<h3>Good to know</h3>',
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

    def test_compact_styling(self):
        css = self.asset('style.css')
        self.assertIn('#limitations h3', css)
        self.assertIn('font-size: 15px', css)
        self.assertIn('#limitations ul', css)
        self.assertIn('#limitations p:last-child', css)


class ReadmeStep90Tests(unittest.TestCase):
    def test_updates(self):
        import pathlib
        readme = (pathlib.Path(__file__).resolve().parent.parent
                  / 'README.md').read_text(encoding='utf-8')
        self.assertIn('## Scope and limitations', readme)
        for heading in ('### Supported',
                        '### Not supported yet',
                        '### Good to know'):
            self.assertIn(heading, readme)
        for bullet in BULLETS:
            self.assertIn(bullet, readme)
        for marker in ('diodes (1N4148) and LEDs (red, green, blue, '
                       'white; generic models)',
                       'DC results with diodes/LEDs are also '
                       'cross-checked by the independent solver (added '
                       'after the evaluation)',
                       '## Extra tests after the evaluation (W01–W05)',
                       '| Case | What it tries | Expected result |',
                       '| W01 |', '| W02 |', '| W03 |', '| W04 |', '| W05 |',
                       'Run them from the Evaluation page: choose Wider scope.',
                       'Run wider-20261104-103439-9dfc60a1 (frozen, '
                       'commit ea73bf7 (recorded as 9361bcc before the history rewrite))'):
            self.assertIn(marker, readme)
        self.assertNotIn('A second physics check for LED/diode circuits.',
                         readme)


if __name__ == '__main__':
    unittest.main()
