"""Claims judgment against evidence (step 2). Not run in this step."""

CHECK_ID = 'claims'
NOT_RUN_MESSAGE = 'Claims judgment runs in step 2.'


def run(ctx, report, case):
    return {'check_id': CHECK_ID, 'status': 'not_run', 'issues': [],
            'notes': [NOT_RUN_MESSAGE]}
