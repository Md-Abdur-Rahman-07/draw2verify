"""Import-time network ban plus a test proving it bites.

Loads first alphabetically so the ban does not depend on any other test
module's imports. tests/__init__.py installs the same ban; both stay.
"""
import unittest

import requests


def _no_network(*args, **kwargs):
    raise AssertionError('network access in tests')


requests.Session.post = _no_network
requests.Session.get = _no_network
requests.Session.request = _no_network
requests.post = _no_network
requests.get = _no_network
requests.request = _no_network


class NetworkGuardTests(unittest.TestCase):
    def test_requests_post_raises(self):
        with self.assertRaises(AssertionError) as raised:
            requests.post('http://example.invalid')
        self.assertEqual(str(raised.exception), 'network access in tests')

    def test_session_post_raises(self):
        with self.assertRaises(AssertionError) as raised:
            requests.Session().post('http://example.invalid')
        self.assertEqual(str(raised.exception), 'network access in tests')


if __name__ == '__main__':
    unittest.main()
