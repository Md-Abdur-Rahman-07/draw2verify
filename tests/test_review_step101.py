"""Step 101: user answers are linked to the components they confirm
(added after the evaluation). Offline only."""
import unittest
from pathlib import Path

from agent_kit.tools import registry

ROOT = Path(__file__).resolve().parents[1]


class AnswerLinkInstructionTests(unittest.TestCase):
    def test_agent_instruction_names_citation(self):
        text = (ROOT / 'agent' / 'system_instruction.md').read_text(
            encoding='utf-8')
        for marker in ('After the user confirms a value or connection',
                       'add the user_answer',
                       "evidence_ids in the next update_graph"):
            self.assertIn(marker, text)

    def test_clarification_description_names_component_ids(self):
        by_name = {item['name']: item['description']
                   for item in registry.definitions()}
        self.assertIn('list the component ids',
                      by_name['request_clarification'])


class Step101DocsTests(unittest.TestCase):
    def test_changelog_and_results_note(self):
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        for marker in ('Step 101', 'component_ids',
                       'added after the evaluation'):
            self.assertIn(marker, changelog)
        results = (ROOT / 'docs' / 'EVALUATION_RESULTS.md').read_text(
            encoding='utf-8')
        for marker in ('Step 101', 'component_ids',
                       'added after the evaluation'):
            self.assertIn(marker, results)


if __name__ == '__main__':
    unittest.main()
