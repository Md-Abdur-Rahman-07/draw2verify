"""Explicit allowlist. No arbitrary shell, Python execution, or filesystem tool."""
import copy
from importlib import import_module

from agent_kit.tools import schemas
from agent_kit.tools.context import ToolError

NAMES = ('inspect_image', 'set_checklist', 'record_evidence', 'update_graph', 'request_clarification', 'run_simulation', 'test_alternative', 'submit_report')


def definitions():
    """Tool definitions for implemented tools only (client-compatible shape)."""
    return [copy.deepcopy(schemas.SCHEMAS[name]) for name in schemas.IMPLEMENTED]


def _log(ctx, tool, call_id, arguments, result, ok):
    log = getattr(ctx, 'log_event', None)
    if callable(log):
        log(tool=tool, call_id=call_id, arguments=arguments, result=result, ok=ok)


def dispatch(name, ctx, arguments, call_id=None):
    if name not in NAMES:
        raise ValueError('Tool not allowed')
    module = import_module('agent_kit.tools.' + name)
    if name not in schemas.SCHEMAS:
        return module.run(ctx, **arguments)
    try:
        validated = schemas.validate_arguments(name, arguments)
    except ToolError as exc:
        _log(ctx, name, call_id, arguments,
             {'error': exc.code, 'message': exc.message}, False)
        raise
    try:
        result = module.run(ctx, **validated)
    except ToolError as exc:
        _log(ctx, name, call_id, arguments,
             {'error': exc.code, 'message': exc.message}, False)
        raise
    _log(ctx, name, call_id, arguments, result, True)
    return result
