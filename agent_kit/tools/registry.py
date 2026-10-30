"""Explicit allowlist. No arbitrary shell, Python execution, or filesystem tool."""
from importlib import import_module
NAMES = ('inspect_image', 'set_checklist', 'record_evidence', 'update_graph', 'request_clarification', 'run_simulation', 'test_alternative', 'submit_report')

def dispatch(name, ctx, arguments):
    if name not in NAMES:
        raise ValueError('Tool not allowed')
    return import_module('agent_kit.tools.' + name).run(ctx, **arguments)

def definitions():
    # Populate exact JSON schemas before enabling the loop. Empty does not mean ready.
    from agent_kit.errors import FeatureNotImplemented
    raise FeatureNotImplemented('Define and validate tool argument schemas first')
