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
from simulation import models as devmodels

IMPLEMENTED = ('inspect_image', 'record_evidence', 'update_graph',
               'set_checklist', 'request_clarification', 'run_simulation',
               'test_alternative', 'submit_report')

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


PROBES_SCHEMA = {
    'description': ('Node ids and I(<voltage source id>) currents; '
                    'default is all nodes plus all source currents.'),
    'type': 'array',
    'minItems': 1,
    'items': {'type': 'string', 'minLength': 1},
}

STIMULUS_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['kind'],
    'properties': {
        'kind': {'enum': ['dc', 'step', 'pulse', 'sine']},
        'v0': {'type': 'number'},
        'v1': {'type': 'number'},
        'delay': {'type': 'number'},
        'rise': {'type': 'number'},
        'fall': {'type': 'number'},
        'width': {'type': 'number'},
        'period': {'type': 'number'},
        'offset': {'type': 'number'},
        'amplitude': {'type': 'number'},
        'freq_hz': {'type': 'number'},
    },
}

ANALYSIS_SCHEMA = {
    'type': 'object',
    'oneOf': [
        {'type': 'object', 'additionalProperties': False,
         'required': ['type'],
         'properties': {'type': {'const': 'op'}, 'probes': PROBES_SCHEMA}},
        {'type': 'object', 'additionalProperties': False,
         'required': ['type', 'source', 'start', 'stop', 'step'],
         'properties': {'type': {'const': 'dc'},
                        'source': {'type': 'string', 'minLength': 1},
                        'start': {'type': 'number'},
                        'stop': {'type': 'number'},
                        'step': {'type': 'number'},
                        'probes': PROBES_SCHEMA}},
        {'type': 'object', 'additionalProperties': False,
         'required': ['type', 'step', 'stop'],
         'properties': {'type': {'const': 'tran'},
                        'step': {'type': 'number'},
                        'stop': {'type': 'number'},
                        'stimulus': {'type': 'object',
                                     'additionalProperties': STIMULUS_SCHEMA},
                        'probes': PROBES_SCHEMA}},
        {'type': 'object', 'additionalProperties': False,
         'required': ['type', 'source', 'start_hz', 'stop_hz',
                      'points_per_decade'],
         'properties': {'type': {'const': 'ac'},
                        'source': {'type': 'string', 'minLength': 1},
                        'start_hz': {'type': 'number'},
                        'stop_hz': {'type': 'number'},
                        'points_per_decade': {'type': 'integer', 'minimum': 1},
                        'probes': PROBES_SCHEMA}},
    ],
}


REPORT_GOAL_STATUS = ['met', 'not_met', 'not_applicable', 'undetermined']

REPORT_SIM_LIST = {'type': 'array', 'items': {'type': 'string', 'minLength': 1}}

REPORT_ORIGINAL_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['graph_version', 'goal_status', 'sim_ids'],
    'properties': {
        'graph_version': {'type': 'integer', 'minimum': 1},
        'goal_status': {'enum': REPORT_GOAL_STATUS},
        'sim_ids': REPORT_SIM_LIST,
    },
}

REPORT_ALTERNATIVE_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['id', 'graph_version', 'description', 'goal_status',
                 'sim_ids'],
    'properties': {
        'id': {'description': 'Alternative id such as A1.',
               'type': 'string', 'pattern': r'^A[0-9]+$'},
        'graph_version': {'type': 'integer', 'minimum': 1},
        'description': {'type': 'string', 'minLength': 1},
        'goal_status': {'enum': REPORT_GOAL_STATUS},
        'sim_ids': REPORT_SIM_LIST,
    },
}

REPORT_FINDING_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['id', 'claim', 'kind', 'evidence_ids', 'sim_ids',
                 'checklist_ids'],
    'properties': {
        'id': {'type': 'string', 'minLength': 1},
        'claim': {'type': 'string', 'minLength': 1},
        'kind': {'enum': ['observed', 'measured', 'calculated', 'assumption']},
        'evidence_ids': {'type': 'array', 'items': {'type': 'string'}},
        'sim_ids': {'type': 'array', 'items': {'type': 'string'}},
        'checklist_ids': {'type': 'array', 'items': {'type': 'string'}},
    },
}

REPORT_UNRESOLVED_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['checklist_id', 'text'],
    'properties': {
        'checklist_id': {'type': ['string', 'null']},
        'text': {'type': 'string', 'minLength': 1},
    },
}

REPORT_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['summary', 'analysis_status', 'original', 'alternatives',
                 'findings', 'assumptions', 'unresolved'],
    'properties': {
        'summary': {'type': 'string', 'minLength': 1},
        'analysis_status': {'enum': ['complete', 'unsupported']},
        'original': REPORT_ORIGINAL_SCHEMA,
        'alternatives': {'type': 'array',
                         'items': REPORT_ALTERNATIVE_SCHEMA},
        'findings': {'type': 'array', 'minItems': 1,
                     'items': REPORT_FINDING_SCHEMA},
        'assumptions': {'type': 'array', 'items': {'type': 'string'}},
        'unresolved': {'type': 'array', 'items': REPORT_UNRESOLVED_SCHEMA},
    },
}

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
                        'older simulation/verification results go stale. '
                        'Only supported component types; never model an '
                        'unsupported part \u2014 record it as evidence instead.\n'
                        + devmodels.device_model_guidance()),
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
        'description': ('Ask the user ONE short question (max 300 '
                        'characters) with 2-5 short options and pause the '
                        'case until they answer. Never ask about anything '
                        'the task already states; confirm several unclear '
                        'values in one question with the list after a colon. '
                        'At most 2 questions per case. When asking about '
                        'a component value or connection, list the '
                        'component ids.'),
        'parameters': _parameters(
            ['question'],
            {'question': {'type': 'string', 'minLength': 1},
             'options': {'type': ['array', 'null'],
                         'items': {'type': 'string', 'minLength': 1}},
             'checklist_ids': {'type': ['array', 'null'],
                               'items': {'type': 'string'}},
             'component_ids': {'type': ['array', 'null'],
                               'items': {'type': 'string'}}}),
    },
    'test_alternative': {
        'name': 'test_alternative',
        'description': ('Copy a saved graph with component value/model edits, '
                        'save it as an alternative version, and simulate '
                        'both with the same analysis for comparison.'),
        'parameters': _parameters(
            ['base_version', 'changes', 'description', 'analysis'],
            {'base_version': {'type': 'integer', 'minimum': 1},
             'changes': {
                 'type': 'array', 'minItems': 1,
                 'items': {
                     'type': 'object', 'additionalProperties': False,
                     'required': ['component_id'],
                     'properties': {
                         'component_id': {'type': 'string', 'minLength': 1},
                         'value': {'type': 'number'},
                         'unit': {'type': 'string'},
                         'model': {'type': ['string', 'null']}}}},
             'description': {'type': 'string', 'minLength': 1},
             'analysis': ANALYSIS_SCHEMA}),
    },
    'submit_report': {
        'name': 'submit_report',
        'description': ('Submit a draft report with cited findings. Draft only; '
                        'never independently verified. Set analysis_status '
                        '"unsupported" with no numerical findings when the '
                        'drawing holds an unsupported part (transistor, '
                        'MOSFET, op-amp, IC, microcontroller, transformer, '
                        'relay, logic gate).'),
        'parameters': _parameters(
            ['report'],
            {'report': REPORT_SCHEMA}),
    },
    'run_simulation': {
        'name': 'run_simulation',
        'description': ('Simulate a saved graph version with ngspice '
                        '(op/dc/tran/ac) and return compact measurements '
                        'with an independent check.\n'
                        + devmodels.device_model_guidance()),
        'parameters': _parameters(
            ['graph_version', 'analysis'],
            {'graph_version': {'type': 'integer', 'minimum': 1},
             'analysis': ANALYSIS_SCHEMA}),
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
