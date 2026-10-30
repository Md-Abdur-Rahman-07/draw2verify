"""Synthetic UI fixture only. No models or ngspice are called here."""
from agent_kit.progress import save, now

def transition(case, action):
    if case['mode'] != 'demo': raise ValueError('Demo cannot process live cases')
    if action in ('investigate','continue'):
        if action == 'continue' and case['status'] != 'verification_failed':
            raise ValueError('Continue needs failed review')
        case['revision'] += 1
        case['status'] = 'draft_ready'
        case['verification'] = None
        case['checklist'] = ['Read values and connections', 'Investigate requested output', 'Test separate alternative']
        case['findings'] = ['DEMO: a loaded voltage divider misses the requested output.',
            'DEMO: a separate resistor change meets the example target under assumed loading.']
        case['versions'] = ['original','proposal']
    elif action == 'verify':
        if case['status'] != 'draft_ready': raise ValueError('A draft is required')
        failed = case['revision'] == 1
        case['status'] = 'verification_failed' if failed else 'verified'
        case['verification'] = {'status':'DEMO_FAIL' if failed else 'DEMO_PASS',
            'issues':['DEMO: load assumption lacks evidence. Continue to demonstrate feedback.'] if failed else [],
            'note':'Synthetic UI outcome. No real verification performed.'}
    case['events'].append({'time':now(),'message':'DEMO '+action+' → '+case['status']})
    return save(case)
