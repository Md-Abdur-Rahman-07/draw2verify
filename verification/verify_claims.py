"""Judge claims against evidence; unknown or malformed result is inconclusive, never pass. See handbook/04_VERIFICATION.md."""
def run_verification(ctx, work):
    return {'status': 'NOT_IMPLEMENTED', 'passed': False, 'issues': [{'check': 'verify_claims', 'message': 'Implement this check before live verification.'}]}
