"""Standard-library-only dataset integrity check. No API requests or credits."""
from pathlib import Path
import json, hashlib, math
ROOT=Path(__file__).resolve().parents[1]
def main():
 m=json.loads((ROOT/'seeds/manifest.json').read_text());cases=m['cases'];assert len(cases)==30
 assert len({c['id'] for c in cases})==30
 assert sum(c['split']=='dev' for c in cases)==10
 assert sum(c['split']=='heldout' for c in cases)==20
 for c in cases:
  img=ROOT/'seeds'/c['image'];assert img.is_file(),f'Missing {img}'
  assert hashlib.sha256(img.read_bytes()).hexdigest()==c['image_sha256'],f'Image changed: {c["id"]}'
  task=json.loads((ROOT/'seeds'/c['task_file']).read_text());assert task['task']==c['task']
  r=json.loads((ROOT/'ground_truth'/c['split']/(c['id']+'.json')).read_text())
  assert r['id']==c['id'] and r['image_sha256']==c['image_sha256']
  g=r['graph'];assert len(g['nodes'])==len(set(g['nodes']))
  assert len(g['components'])==len({x['id'] for x in g['components']})
  for x in g['components']:
   assert len(x['nodes'])==2 and all(n in g['nodes'] for n in x['nodes'])
   if x['value'] is not None:assert math.isfinite(x['value']) and x['value']>0
   assert all(e in {e['id'] for e in r['evidence']} for e in x['evidence_ids'])
  assert 'reference_results' in r and r['expected_findings']
  if r['analysis_kind']=='clarification':assert r['required_clarifications']
 # Independent closed-form checks for important golden values.
 def load(cid,split):return json.loads((ROOT/'ground_truth'/split/(cid+'.json')).read_text())
 assert abs(load('D01','dev')['reference_results']['dc']['node_voltages_v']['OUT']-4)<1e-10
 assert abs(load('E03','heldout')['reference_results']['dc']['differential_v'])<1e-10
 e09=load('E09','heldout')['reference_results'];rp=1/(1/100000+1/1000000)
 assert abs(e09['dc']['node_voltages_v']['OUT']-5*rp/(47000+rp))<1e-10
 assert abs(e09['transient']['modal_time_constants_s'][0]-1/(1/47000+1/100000+1/1000000)*10e-6)<1e-10
 assert load('E05','heldout')['reference_results']['goal']['verdict']=='GOAL_MET'
 assert load('E01','heldout')['reference_results']['goal']['verdict']=='GOAL_NOT_MET'
 assert load('E17','heldout')['reference_results']['goal']['verdict']=='GOAL_NOT_MET'
 print('PASS: 30 images, 10 dev / 20 heldout, hashes, tasks, graphs, references and selected closed-form checks.')
 print('This validates the dataset package, not agent accuracy. No API requests sent.')
if __name__=='__main__':main()
