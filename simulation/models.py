"""Allowlisted SPICE device models for diode/led components.

Graph model names must match a key exactly; anything else is rejected with
ToolError('unsupported_model'). Each entry carries fixed server-side .model
parameters plus a plain-language assumption: these are generic stand-ins,
never manufacturer datasheet models.
"""

MODELS = {
    '1N4148': {
        'spice_name': 'D_1N4148',
        'parameters': ('IS=2.52e-09 RS=0.568 N=1.752 TT=2e-08 CJO=4e-12 '
                       'VJ=0.4 M=0.33 BV=100 IBV=0.0001'),
        'assumption': ("Generic 1N4148-like small-signal silicon diode model; "
                       "typical published parameters, not a manufacturer "
                       "datasheet model for the drawn part."),
    },
    'LED_RED_GENERIC': {
        'spice_name': 'D_LED_RED',
        'parameters': 'IS=1e-18 N=2 RS=2 BV=5 IBV=1e-05',
        'assumption': ("Generic red LED model (about 1.9 V at 20 mA); a "
                       "stand-in, not a datasheet model for the drawn LED."),
    },
    'LED_GREEN_GENERIC': {
        'spice_name': 'D_LED_GREEN',
        'parameters': 'IS=1e-20 N=2 RS=2 BV=5 IBV=1e-05',
        'assumption': ("Generic green LED model (about 2.2 V at 20 mA); a "
                       "stand-in, not a datasheet model for the drawn LED."),
    },
    'LED_BLUE_GENERIC': {
        'spice_name': 'D_LED_BLUE',
        'parameters': 'IS=3e-27 N=2 RS=2 BV=5 IBV=1e-05',
        'assumption': ("Generic blue LED model (about 3.0 V at 20 mA); a "
                       "stand-in, not a datasheet model for the drawn LED."),
    },
    'LED_WHITE_GENERIC': {
        'spice_name': 'D_LED_WHITE',
        'parameters': 'IS=1e-27 N=2 RS=2 BV=5 IBV=1e-05',
        'assumption': ("Generic white LED model (about 3.1 V at 20 mA); a "
                       "stand-in, not a datasheet model for the drawn LED."),
    },
}


def model_line(name):
    """Render the .model card for an allowlisted graph model name."""
    entry = MODELS.get(name)
    if entry is None:
        raise KeyError(name)
    return f".model {entry['spice_name']} D({entry['parameters']})"


def assumption_text(name):
    """Plain-language assumption recorded with each simulation result."""
    entry = MODELS.get(name)
    if entry is None:
        raise KeyError(name)
    return entry['assumption']


def device_model_guidance():
    """Agent-facing allowlist: every model name with its assumption text.

    Single source for the tool descriptions and the agent instructions;
    generated here so the list can never go stale.
    """
    lines = ['Device models for diode/led components (exact names only; '
             'anything else is rejected):']
    for name in sorted(MODELS):
        lines.append(f'- {name}: {MODELS[name]["assumption"]}')
    lines.append('Use LED_* models for LED symbols and diode models only '
                 'for plain diodes; state the choice as an assumption.')
    return '\n'.join(lines)
