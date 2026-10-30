"""Independent verification entry point; must not modify the agent's graph."""
from agent_kit.errors import FeatureNotImplemented

def verify_case(case_id: str) -> dict:
    raise FeatureNotImplemented('Independent verification not implemented. See handbook/04_VERIFICATION.md.')
