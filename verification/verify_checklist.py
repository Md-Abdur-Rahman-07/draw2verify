"""Deterministic checklist half: states, evidence links and coverage.

The task-coverage judgment needs a model and runs in step 2, so this check
stays inconclusive until then unless its deterministic part already fails.
"""
from verification.common import Issues

CHECK_ID = 'checklist'
NOT_RUN_NOTE = 'Task-coverage judgment runs in step 2.'


def run(ctx, report, case):
    issues = Issues(CHECK_ID)
    items = [item for item in case.get('checklist') or []
             if isinstance(item, dict)]
    findings = [item for item in report.get('findings') or []
                if isinstance(item, dict)]
    cited = set()
    for finding in findings:
        for cid in finding.get('checklist_ids') or []:
            cited.add(cid)
    excused = set()
    for entry in report.get('unresolved') or []:
        if isinstance(entry, dict):
            excused.add(entry.get('checklist_id'))
    for item in items:
        cid = item.get('id')
        status = item.get('status')
        if status == 'open':
            issues.add('error', cid, f"checklist item '{cid}' is still open",
                       (), 'Resolve the item or mark it unresolved with a '
                           'note.')
        elif status not in ('supported', 'unresolved', 'needs_user'):
            issues.add('error', cid, f"checklist item '{cid}' has status "
                       f'{status!r}', (),
                       'Set a valid checklist status and submit a new report.')
        if status == 'supported' and not item.get('evidence_ids'):
            issues.add('error', cid, f"supported checklist item '{cid}' has "
                       'no evidence', (),
                       'Link evidence or mark the item unresolved.')
        if cid not in cited and cid not in excused:
            issues.add('error', cid, f"checklist item '{cid}' is neither "
                       'cited by a finding nor listed in unresolved', (),
                       'Cover the item in a finding or list it unresolved.')
    if issues.has_errors():
        return {'check_id': CHECK_ID, 'status': 'fail',
                'issues': issues.items, 'notes': []}
    return {'check_id': CHECK_ID, 'status': 'inconclusive',
            'issues': issues.items, 'notes': [NOT_RUN_NOTE]}
