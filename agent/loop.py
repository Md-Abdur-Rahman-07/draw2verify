"""Muse Code milestone 2: implement model-selected tools, not a fixed pipeline.
Read handbook/02_AGENT_LOOP.md. Persist every turn; resume without redoing completed calls.
Neither this module nor its tools may import evaluation or ground_truth.
"""
from agent_kit.errors import FeatureNotImplemented

def run_agent(case_id: str) -> dict:
    raise FeatureNotImplemented('Agent loop is not implemented. Follow handbook/02_AGENT_LOOP.md.')

def resume_run(case_id: str, feedback: str = '') -> dict:
    raise FeatureNotImplemented('Agent resume is not implemented.')
