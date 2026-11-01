"""Cached input token recording (token counts only)."""

import unittest

from agent_kit import progress, usage


class UsageHelperTests(unittest.TestCase):
    def test_cached_tokens_or_none(self):
        self.assertEqual(
            usage.cached_tokens_or_none(
                {'input_tokens_details': {'cached_tokens': 800}}), 800)
        self.assertEqual(
            usage.cached_tokens_or_none({'cached_input_tokens': 5}), 5)
        self.assertIsNone(usage.cached_tokens_or_none(
            {'input_tokens': 10}))
        self.assertIsNone(usage.cached_tokens_or_none(None))

    def test_cached_tokens_defaults_to_zero(self):
        self.assertEqual(usage.cached_tokens({'input_tokens': 10}), 0)
        self.assertEqual(usage.cached_tokens(None), 0)


class CachedTokensTests(unittest.TestCase):
    def record(self, case, cached):
        reply = {'input_tokens': 1000, 'output_tokens': 50,
                 'total_tokens': 1050}
        if cached is not None:
            reply['input_tokens_details'] = {'cached_tokens': cached}
        progress.record_model_call(
            case, model='m1', purpose='update_graph', usage=reply,
            duration_s=1.0, request_id='r1')

    def test_cached_tokens_recorded_in_all_places(self):
        case = {'id': 'c1'}
        self.record(case, 800)
        call = case['model_calls'][0]
        self.assertEqual(call['cached_input_tokens'], 800)
        self.assertEqual(
            case['usage_by_model']['m1']['cached_input_tokens'], 800)
        self.assertEqual(case['usage_total']['cached_input_tokens'], 800)
        self.assertEqual(case['usage_total']['input_tokens'], 1000)

    def test_missing_cached_details_defaults_to_zero(self):
        case = {'id': 'c1'}
        self.record(case, None)
        self.assertEqual(case['model_calls'][0]['cached_input_tokens'], 0)
        self.assertEqual(case['usage_total']['cached_input_tokens'], 0)

    def test_sums_stay_consistent(self):
        case = {'id': 'c1'}
        self.record(case, 100)
        self.record(case, 200)
        self.assertEqual(
            case['usage_by_model']['m1']['cached_input_tokens'], 300)
        self.assertEqual(case['usage_total']['cached_input_tokens'], 300)
        self.assertEqual(case['usage_total']['input_tokens'], 2000)


if __name__ == '__main__':
    unittest.main()
