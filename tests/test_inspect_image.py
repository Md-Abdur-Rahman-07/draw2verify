"""Offline tests for inspect_image. client.respond is mocked; no network."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw

from agent_kit import progress
from agent_kit.errors import ModelResponseError, ModelServiceError
from agent_kit.tools import inspect_image, registry
from agent_kit.tools.context import ToolContext, ToolError

QUESTION = 'Read the value label next to R2.'
READING = {'observation': 'R2 reads 3.3k.', 'confidence': 'high',
           'uncertainty': None}


def make_response(text, model='reader-model', request_id='req-1'):
    return SimpleNamespace(text=text, model=model, request_id=request_id,
                           usage={'input_tokens': 100, 'output_tokens': 20,
                                  'total_tokens': 120}, duration_s=1.5)


def paint_bands(path, width=800, height=600):
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, width, height // 2 - 1], fill=(255, 0, 0))
    draw.rectangle([0, height // 2, width, height], fill=(0, 0, 255))
    image.save(path)


class InspectImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = patch.object(progress, 'RUNS', Path(self.tmp.name))
        runs.start()
        self.addCleanup(runs.stop)
        self.case = progress.create('Read the circuit')
        self.ctx = ToolContext(self.case['id'])
        paint_bands(self.ctx.case_dir / 'original.png')
        responder = patch('agent_kit.client.respond')
        self.respond_mock = responder.start()
        self.addCleanup(responder.stop)
        self.respond_mock.return_value = make_response(json.dumps(READING))
        env = patch.dict('os.environ', {'READER_MAX_OUTPUT_TOKENS': '8000'})
        env.start()
        self.addCleanup(env.stop)

    def dispatch(self, arguments):
        return registry.dispatch('inspect_image', self.ctx, arguments)

    def evidence_files(self):
        return sorted((self.ctx.case_dir / 'evidence').glob('E*.json')) \
            if (self.ctx.case_dir / 'evidence').exists() else []

    def test_whole_image_crop(self):
        result = self.dispatch({'question': QUESTION})
        self.assertEqual(result['reused'], False)
        self.assertEqual(result['region'], None)
        crops = list((self.ctx.case_dir / 'evidence' / 'crops').glob('*.png'))
        self.assertEqual(len(crops), 1)
        with Image.open(crops[0]) as crop:
            self.assertEqual(crop.size, (800, 600))
        _, kwargs = self.respond_mock.call_args
        self.assertEqual(kwargs['role'], 'reader')
        self.assertEqual(kwargs['instructions'], inspect_image.READER_INSTRUCTIONS)
        self.assertEqual(kwargs['reasoning_effort'], 'medium')
        self.assertEqual(kwargs['max_output_tokens'], 8000)
        content = kwargs['messages'][0]['content']
        self.assertEqual(content[0], {'type': 'input_text', 'text': QUESTION})
        self.assertEqual(content[1]['type'], 'input_image')
        self.assertTrue(content[1]['image_url'].startswith('data:image/png;base64,'))

    def test_cutoff_retry_then_success(self):
        self.respond_mock.side_effect = [
            ModelResponseError('Model response incomplete: max_output_tokens'),
            make_response(json.dumps(READING)),
        ]
        result = self.dispatch({'question': QUESTION})
        self.assertEqual(result['reused'], False)
        self.assertEqual(self.respond_mock.call_count, 2)
        limits = [call[1]['max_output_tokens']
                  for call in self.respond_mock.call_args_list]
        self.assertEqual(limits, [8000, 16000])
        stored = json.loads(self.evidence_files()[0].read_text())
        self.assertEqual(stored['output_retry'], True)

    def test_cutoff_twice_raises(self):
        self.respond_mock.side_effect = [
            ModelResponseError('Model response incomplete: max_output_tokens'),
            ModelResponseError('Model response incomplete: max_output_tokens'),
        ]
        with self.assertRaises(ModelResponseError):
            self.dispatch({'question': QUESTION})
        self.assertEqual(self.respond_mock.call_count, 2)
        self.assertEqual(self.evidence_files(), [])

    def test_other_response_error_not_retried(self):
        self.respond_mock.side_effect = ModelResponseError('bad shape')
        with self.assertRaises(ModelResponseError):
            self.dispatch({'question': QUESTION})
        self.assertEqual(self.respond_mock.call_count, 1)

    def test_reader_limit_env_override(self):
        with patch.dict('os.environ', {'READER_MAX_OUTPUT_TOKENS': '4000'}):
            self.dispatch({'question': QUESTION})
        _, kwargs = self.respond_mock.call_args
        self.assertEqual(kwargs['max_output_tokens'], 4000)

    def test_region_crop_pixel_box(self):
        self.dispatch({'question': QUESTION, 'region': [0, 0, 1.0, 0.5]})
        crops = list((self.ctx.case_dir / 'evidence' / 'crops').glob('*.png'))
        self.assertEqual(len(crops), 1)
        with Image.open(crops[0]) as crop:
            self.assertEqual(crop.size, (800, 300))
            self.assertEqual(crop.getpixel((0, 0)), (255, 0, 0))
            self.assertEqual(crop.getpixel((799, 299)), (255, 0, 0))

    def test_small_crop_upscaled_to_768(self):
        result = self.dispatch({'question': QUESTION, 'region': [0, 0, 0.1, 0.1]})
        crops = list((self.ctx.case_dir / 'evidence' / 'crops').glob('*.png'))
        with Image.open(crops[0]) as crop:
            self.assertEqual(crop.size, (768, 576))
        stored = json.loads(self.evidence_files()[0].read_text())
        self.assertEqual(stored['crop_size'], [768, 576])
        self.assertEqual(result['evidence_id'], 'E1')

    def test_large_crop_capped_at_2048(self):
        paint_bands(self.ctx.case_dir / 'original.png', width=3000, height=1500)
        self.dispatch({'question': QUESTION})
        crops = list((self.ctx.case_dir / 'evidence' / 'crops').glob('*.png'))
        with Image.open(crops[0]) as crop:
            self.assertEqual(crop.size, (2048, 1024))

    def test_too_small_region_rejected(self):
        with self.assertRaises(ToolError):
            self.dispatch({'question': QUESTION, 'region': [0, 0, 0.01, 0.5]})
        with self.assertRaises(ToolError):
            self.dispatch({'question': QUESTION, 'region': [0, 0, 0.5, 0.019]})
        self.respond_mock.assert_not_called()

    def test_bad_region_order_rejected(self):
        with self.assertRaises(ToolError):
            self.dispatch({'question': QUESTION, 'region': [0.5, 0, 0.1, 0.5]})
        with self.assertRaises(ToolError):
            self.dispatch({'question': QUESTION, 'region': [0, 0.4, 0.5, 0.4]})
        self.respond_mock.assert_not_called()

    def test_missing_image(self):
        (self.ctx.case_dir / 'original.png').unlink()
        with self.assertRaises(ToolError) as raised:
            self.dispatch({'question': QUESTION})
        self.assertEqual(raised.exception.code, 'no_image')
        self.respond_mock.assert_not_called()

    def test_valid_reply_saves_evidence(self):
        result = self.dispatch({'question': QUESTION, 'region': [0, 0, 0.5, 0.5]})
        self.assertEqual(result, {
            'evidence_id': 'E1', 'observation': 'R2 reads 3.3k.',
            'confidence': 'high', 'uncertainty': None,
            'region': [0, 0, 0.5, 0.5], 'reused': False})
        stored = json.loads(self.evidence_files()[0].read_text())
        self.assertEqual(stored['kind'], 'image_reading')
        self.assertEqual(stored['question'], QUESTION)
        self.assertEqual(stored['reader_model'], 'reader-model')
        self.assertEqual(stored['request_id'], 'req-1')
        crop_bytes = next((self.ctx.case_dir / 'evidence' / 'crops').glob('*.png')
                          ).read_bytes()
        self.assertEqual(stored['crop_sha256'], hashlib.sha256(crop_bytes).hexdigest())

    def test_fenced_json_accepted(self):
        self.respond_mock.return_value = make_response(
            '```json\n' + json.dumps(READING) + '\n```')
        result = self.dispatch({'question': QUESTION})
        self.assertEqual(result['observation'], 'R2 reads 3.3k.')
        self.assertEqual(len(self.evidence_files()), 1)

    def test_malformed_reply_records_no_evidence(self):
        for bad in ('not json at all',
                    json.dumps({'observation': 'x', 'confidence': 'huge',
                                'uncertainty': None}),
                    json.dumps({'observation': 'x'})):
            with self.subTest(bad=bad):
                self.respond_mock.return_value = make_response(bad)
                with self.assertRaises(ToolError) as raised:
                    self.dispatch({'question': QUESTION})
                self.assertEqual(raised.exception.code, 'reader_malformed')
        self.assertEqual(self.evidence_files(), [])

    def test_model_errors_propagate_and_record_no_evidence(self):
        for error in (ModelServiceError('busy', status_code=503, retryable=True),
                      ModelResponseError('missing output')):
            with self.subTest(error=type(error).__name__):
                self.respond_mock.side_effect = error
                with self.assertRaises(type(error)):
                    self.dispatch({'question': QUESTION})
        self.assertEqual(self.evidence_files(), [])

    def test_repeat_call_reused_without_client_call(self):
        first = self.dispatch({'question': QUESTION, 'region': [0, 0, 0.5, 0.5]})
        self.respond_mock.reset_mock()
        second = self.dispatch({'question': QUESTION, 'region': [0, 0, 0.5, 0.5]})
        self.assertEqual(second['reused'], True)
        self.assertEqual(second['evidence_id'], first['evidence_id'])
        self.assertEqual(second['observation'], first['observation'])
        self.respond_mock.assert_not_called()
        self.assertEqual(len(self.evidence_files()), 1)

    def test_different_question_makes_new_call(self):
        self.dispatch({'question': QUESTION})
        second = self.dispatch({'question': 'What color is the band?'})
        self.assertEqual(self.respond_mock.call_count, 2)
        self.assertEqual(second['reused'], False)
        self.assertEqual(second['evidence_id'], 'E2')

    def test_definitions_lists_eight_tools(self):
        self.assertEqual([item['name'] for item in registry.definitions()],
                         ['inspect_image', 'record_evidence', 'update_graph',
                          'set_checklist', 'request_clarification',
                          'run_simulation', 'test_alternative',
                          'submit_report'])

    def test_schema_rejects_bad_arguments(self):
        with self.assertRaises(ToolError):
            self.dispatch({'question': ''})
        with self.assertRaises(ToolError):
            self.dispatch({'question': 'x' * 501})
        with self.assertRaises(ToolError):
            self.dispatch({'question': QUESTION, 'region': [0, 0, 0.5]})
        with self.assertRaises(ToolError):
            self.dispatch({'question': QUESTION, 'region': [0, 0, 1.5, 0.5]})
        self.respond_mock.assert_not_called()


if __name__ == '__main__':
    unittest.main()
