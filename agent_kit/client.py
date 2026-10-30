"""Milestone 1: implement Meta requests here; model IDs come only from settings.
Preserve call IDs and tool output types. Bound retries; redact secrets; record usage.
Use captured playground request examples to confirm current API contracts.
"""
from agent_kit.errors import FeatureNotImplemented

def respond(*, role, instructions, messages, tool_definitions=None):
    raise FeatureNotImplemented('Meta adapter not implemented')

def transcribe(*, audio_path):
    raise FeatureNotImplemented('Transcription adapter not implemented')
