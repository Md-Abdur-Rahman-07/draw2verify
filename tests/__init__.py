"""Test package init. Bans real network access for the whole suite.

Every test must use a fake model (patched agent_kit.client.respond) or a
mocked HTTP session. Any code path that reaches the real requests API
fails loudly instead of asking for network access.
"""
import requests


def _no_network(*args, **kwargs):
    raise AssertionError('network access in tests')


requests.Session.post = _no_network
requests.Session.get = _no_network
requests.Session.request = _no_network
requests.post = _no_network
requests.get = _no_network
requests.request = _no_network
