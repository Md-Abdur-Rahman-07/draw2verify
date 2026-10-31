"""Exact JSON argument schemas for the implemented tools.

Single source of truth for registry.definitions() and dispatch validation.
The update_graph graph argument reuses schemas/graph.schema.json, except the
model-sent version/parent_version accept anything because update_graph always
overwrites them with server-assigned values.
"""
import copy

import jsonschema

from agent_kit import graph as graphlib
from agent_kit.tools.context import ToolError

IMPLEMENTED = ('inspect_image', 'record_evidence', 'update_graph',
               'set_checklist', 'request_clarification')

EVIDENCE_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['kind', 'source_image', 'region', 'observation',
                 'confidence', 'uncertainty'],
    'properties': {
        'kind': {'enum': ['image_reading', 'user_answer', 'calculation_note']},
        'source_image': {'enum': ['original']},
        'region': {
            'description': 'Normalized [x0, y0, x1, y1] crop bounds, or null.',
            'type': ['array', 'null'],
            'minItems': 4,
            'maxItems': 4,
            'items': {'type': 'number', 'minimum': 0, 'maximum': 1},
        },
        'observation': {'type': 'string', 'minLength': 1},
        'confidence': {'enum': ['high', 'medium', 'low']},
        'uncertainty': {'type': ['string', 'null']},
    },
}

CHECKLIST_ITEM_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['id', 'question', 'status', 'evidence_ids', 'note'],
    'properties': {
        'id': {'description': 'Stable id such as C1.', 'type': 'string',
               'minLength': 1},
        'question': {'type': 'string', 'minLength': 1},
        'status': {'enum': ['open', 'supported', 'unresolved', 'needs_user']},
        'evidence_ids': {'type': 'array', 'items': {'type': 'string'}},
        'note': {'type': 'string'},
    },
}


def _graph_argument_schema():
    schema = copy.deepcopy(graphlib.load_schema())
    required = schema.get('required', [])
    schema['required'] = [key for key in required
                          if key not in ('version', 'parent_version')]
    properties = schema.get('properties', {})
    properties['version'] = True
    properties['parent_version'] = True
    return schema


def _parameters(required, properties):
    return {'type': 'object', 'additionalProperties': False,
            'required': required, 'properties': properties}


SCHEMAS = {
    'inspect_image': {
        'name': 'inspect_image',
        'description': ('Read the case image or a bounded crop with the vision '
                        'model and store the reading as evidence.'),
        'parameters': _parameters(
            ['question'],
            {'question': {'type': 'string', 'minLength': 1, 'maxLength': 500},
             'region': {
                 'description': ('Normalized [x0, y0, x1, y1] crop bounds with '
                                 'x0<x1 and y0<y1, or null for the whole image.'),
                 'type': ['array', 'null'],
                 'minItems': 4,
                 'maxItems': 4,
                 'items': {'type': 'number', 'minimum': 0, 'maximum': 1}}}),
    },
    'record_evidence': {
        'name': 'record_evidence',
        'description': ('Save one immutable evidence record (image reading, '
                        'user answer, or calculation note) and get its id.'),
        'parameters': _parameters(['evidence'], {'evidence': EVIDENCE_SCHEMA}),
    },
    'update_graph': {
        'name': 'update_graph',
        'description': ('Validate and save a new versioned circuit graph; '
                        'older simulation/verification results go stale.'),
        'parameters': _parameters(['graph'],
                                  {'graph': _graph_argument_schema()}),
    },
    'set_checklist': {
        'name': 'set_checklist',
        'description': ('Replace the case checklist with validated items '
                        'linked to evidence.'),
        'parameters': _parameters(['items'], {'items': {
            'type': 'array', 'items': CHECKLIST_ITEM_SCHEMA}}),
    },
    'request_clarification': {
        'name': 'request_clarification',
        'description': ('Ask the user one question and pause the case until '
                        'they answer.'),
        'parameters': _parameters(
            ['question'],
            {'question': {'type': 'string', 'minLength': 1},
             'options': {'type': ['array', 'null'],
                         'items': {'type': 'string', 'minLength': 1}},
             'checklist_ids': {'type': ['array', 'null'],
                               'items': {'type': 'string'}}}),
    },
}


def validate_arguments(name, arguments):
    """Return arguments when valid, else raise ToolError listing problems."""
    if name not in SCHEMAS:
        raise ValueError(f'No argument schema for tool {name!r}')
    if not isinstance(arguments, dict):
        raise ToolError('invalid_arguments', 'arguments must be an object')
    validator = jsonschema.Draft202012Validator(SCHEMAS[name]['parameters'])
    errors = sorted(validator.iter_errors(arguments),
                    key=lambda e: (list(e.absolute_path), e.message))
    if errors:
        details = []
        for error in errors:
            location = '/'.join(str(bit) for bit in error.absolute_path)
            details.append(f'{location or "<root>"}: {error.message}')
        raise ToolError('invalid_arguments',
                        f'Invalid arguments for {name}:\n- ' + '\n- '.join(details))
    return arguments
