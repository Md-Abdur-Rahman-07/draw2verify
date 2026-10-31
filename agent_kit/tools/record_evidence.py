"""Save immutable evidence with image region, source, hash, and uncertainty."""
import copy

from agent_kit.tools import context
from agent_kit.tools.context import ToolError

REQUIRED = ('kind', 'source_image', 'region', 'observation',
            'confidence', 'uncertainty')


def run(ctx, evidence):
    data = copy.deepcopy(evidence)
    if not isinstance(data, dict):
        raise ToolError('invalid_evidence', 'evidence must be an object')
    problems = [f"missing '{key}'" for key in REQUIRED if key not in data]
    region = data.get('region')
    if isinstance(region, list):
        numbers = [item for item in region
                   if isinstance(item, (int, float)) and not isinstance(item, bool)]
        if len(region) == 4 and len(numbers) == 4:
            x0, y0, x1, y1 = region
            if x0 > x1 or y0 > y1:
                problems.append(
                    f'region must satisfy x0<=x1 and y0<=y1 (got {region})')
    observation = data.get('observation')
    if isinstance(observation, str) and not observation.strip():
        problems.append('observation must be non-empty text')
    if problems:
        raise ToolError('invalid_evidence',
                        'Invalid evidence:\n- ' + '\n- '.join(problems))
    evidence_id, sha256 = context.write_evidence(
        ctx.case_dir, kind=data['kind'], source_image=data['source_image'],
        region=data['region'], observation=data['observation'],
        confidence=data['confidence'], uncertainty=data['uncertainty'])
    return {'evidence_id': evidence_id, 'sha256': sha256}
