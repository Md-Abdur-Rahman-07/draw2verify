"""Offline answer-key calculation. EVALUATOR ONLY: never expose to the live agent.
Requires numpy/scipy. Does not call APIs or ngspice; uses nodal linear algebra.
Run from repository root: python seed_tools/rebuild_reference_numbers.py
"""
from pathlib import Path
import json, copy, math
import numpy as np
from scipy.linalg import expm
from scipy.optimize import brentq, minimize_scalar
ROOT=Path(__file__).resolve().parents[1]

def solve(graph, sources, frequency=0):
    fixed={'0':0,**sources}
    if any(v is None for v in fixed.values()):raise ValueError('Undefined source')
    cs=graph['components']; nodes=sorted({n for c in cs for n in c['nodes']}-fixed.keys())
    ix={n:i for i,n in enumerate(nodes)}
    M=np.zeros((len(nodes),len(nodes)),complex); rhs=np.zeros(len(nodes),complex)
    for c in cs:
        a,b=c['nodes'];v=c['value']
        if v is None:raise ValueError('Unspecified component '+c['id'])
        if c['type']=='resistor': y=1/v
        elif c['type']=='capacitor':y=2j*np.pi*frequency*v
        else:raise ValueError('Nonlinear component requires an explicit model')
        for u,w in [(a,b),(b,a)]:
            if u in ix:
                M[ix[u],ix[u]]+=y
                if w in ix:M[ix[u],ix[w]]-=y
                else:rhs[ix[u]]+=y*fixed[w]
    x=np.linalg.solve(M,rhs) if nodes else np.array([])
    residual=float(np.max(np.abs(M@x-rhs))) if nodes else 0
    assert residual<1e-9
    return {**{n:complex(v) for n,v in fixed.items()},**dict(zip(nodes,x))},residual

def dc(graph,sources):
    volts,residual=solve(graph,sources)
    currents={c['id']:float(((volts[c['nodes'][0]]-volts[c['nodes'][1]])/c['value']).real) for c in graph['components'] if c['type']=='resistor'}
    return dict(node_voltages_v={n:float(v.real) for n,v in volts.items()},resistor_currents_a=currents,current_direction='from nodes[0] to nodes[1]',max_kcl_residual_a=residual)

def modified(graph,remove=(),values=None,merge=None):
    g=copy.deepcopy(graph);g['components']=[c for c in g['components'] if c['id'] not in remove]
    for c in g['components']:
        if values and c['id'] in values:c['value']=values[c['id']]
        if merge:c['nodes']=[merge.get(n,n) for n in c['nodes']]
    g['nodes']=sorted({n for c in g['components'] for n in c['nodes']});return g

def fixed_led(graph,sources,vf):
    g=modified(graph,remove=[c['id'] for c in graph['components'] if c['type']=='diode'])
    result=dc(g,{**sources,**vf});nodes=result['node_voltages_v'];led={}
    for c in graph['components']:
        if c['type']!='diode':continue
        a,b=c['nodes']; assert b=='0'
        current=0
        for r in g['components']:
            if r['type']!='resistor':continue
            u,w=r['nodes']
            if u==a:current+=(nodes[w]-nodes[u])/r['value']
            elif w==a:current+=(nodes[u]-nodes[w])/r['value']
        assert current>=0
        led[c['id']]=current
    result['led_currents_a']=led
    return result

def ac(g,sources,f):
    vals,_=solve(g,{n:1 if n=='VIN' else 0 for n in sources},f)
    return vals['OUT']

def ac_summary(g,sources,fmin,fmax,extra=()):
    points=sorted(set([fmin,fmax]+[f for f in (1,10,20,100,1000,5000,10000,100000,1000000) if fmin<=f<=fmax]+list(extra)))
    samples=[]
    for f in points:
        h=ac(g,sources,f);samples.append({'frequency_hz':f,'gain_v_per_v':float(abs(h)),'gain_db':float(20*np.log10(abs(h))),'phase_deg':float(np.angle(h,deg=True))})
    return {'samples':samples}

def transient(g,sources,spec):
    final=dc(g,sources)['node_voltages_v'];nodes=sorted(set(g['nodes'])-{'0',*sources});ix={n:i for i,n in enumerate(nodes)}
    G=np.zeros((len(nodes),len(nodes)));C=np.zeros_like(G)
    for c in g['components']:
        a,b=c['nodes'];v=c['value']
        mat=G if c['type']=='resistor' else C
        y=1/v if c['type']=='resistor' else v
        for u,w in [(a,b),(b,a)]:
            if u in ix:
                mat[ix[u],ix[u]]+=y
                if w in ix:mat[ix[u],ix[w]]-=y
    assert np.linalg.matrix_rank(C)==len(nodes), 'This helper only handles full-rank RC state capacitance matrices.'
    A=-np.linalg.solve(C,G);xf=np.array([final[n] for n in nodes]);x0=np.zeros(len(nodes))
    def val(t):return xf+expm(A*t)@(x0-xf)
    duration=spec['duration_s'];times=np.linspace(0,duration,101)
    traces=[{'time_s':float(t),**{n:float(v) for n,v in zip(nodes,val(t))}} for t in times]
    i=ix['OUT']; target=.98*xf[i]
    # All packaged step networks have a monotone OUT step response.
    assert all(traces[j+1]['OUT']>=traces[j]['OUT']-1e-10 for j in range(len(traces)-1))
    upper=duration
    while val(upper)[i]<target:upper*=2
    settling=brentq(lambda t:val(t)[i]-target,0,upper,xtol=1e-12)
    tau=sorted([float(-1/e.real) for e in np.linalg.eigvals(A)])
    return {'samples':traces,'final_node_voltages_v':{n:final[n] for n in nodes},'settling_time_2pct_s':float(settling),'modal_time_constants_s':tau,'method':'Exact matrix exponential of C dv/dt + G v = b; zero initial capacitor voltages.'}

def main():
    for p in sorted((ROOT/'ground_truth').glob('*/*.json')):
        r=json.loads(p.read_text());cid=r['id'];g=r['graph'];sources=r['supplies'];kind=r['analysis_kind']; nums={}
        r['variants']=[]
        if kind in ('dc','ac','transient'):
            nums['dc']=dc(g,sources)
        if kind=='ac':
            lo,hi=r['frequency_range_hz'];nums['ac']=ac_summary(g,sources,lo,hi,r.get('sample_frequencies_hz',[]))
            if cid in ('D04','E07','E10'):
                gain=abs(ac(g,sources,1e-8));f=brentq(lambda f:abs(ac(g,sources,f))-gain/np.sqrt(2),lo,hi)
                nums['ac'].update(low_frequency_gain=float(gain),cutoff_3db_relative_to_low_gain_hz=float(f))
            if cid in ('E08','E11'):
                opt=minimize_scalar(lambda lf:-abs(ac(g,sources,10**lf)),bounds=(math.log10(lo),math.log10(hi)),method='bounded')
                f=10**opt.x;peak=abs(ac(g,sources,f));level=peak/np.sqrt(2)
                nums['ac'].update(peak_frequency_hz=float(f),peak_gain=float(peak),lower_3db_hz=float(brentq(lambda x:abs(ac(g,sources,x))-level,lo,f)),upper_3db_hz=float(brentq(lambda x:abs(ac(g,sources,x))-level,f,hi)))
            if cid=='E15':
                f=1/(2*np.pi*10000*10e-9)
                nums['ac'].update(ideal_notch_hz=float(f),ideal_notch_gain=0,notch_db=None,notch_note='Ideal transmission zero: dB tends to negative infinity. Do not score finite sampled depth as exact zero.')
                gg=modified(g,values={'R3':5600});opt=minimize_scalar(lambda lf:abs(ac(gg,sources,10**lf)),bounds=(2,4),method='bounded');ff=10**opt.x;h=abs(ac(gg,sources,ff))
                r['variants'].append({'name':'R3 changed to 5600 ohm','changes':{'R3':5600},'ac':{'notch_hz':float(ff),'notch_gain':float(h),'notch_db':float(20*np.log10(h))},'dc':dc(gg,sources)})
        if kind=='transient':nums['transient']=transient(g,sources,r['transient'])
        if cid=='D01':r['variants'].append({'name':'R1-only exact 6 V proposal','changes':{'R1':5000},'dc':dc(modified(g,values={'R1':5000}),sources)})
        if cid=='E02':r['variants'].append({'name':'RS replaced by ideal wire','changes':{'remove':['RS'],'merge_nodes':{'A':'S'}},'dc':dc(modified(g,remove=['RS'],merge={'A':'S'}),sources)})
        if cid=='E05':
            rv=1/(1/6800+1/10000+1/22000)
            r['variants'].append({'name':'R1-only exact 4.5 V proposal','required':False,'note':'Optional exact-target alternative, not a necessary correction.','changes':{'R1':rv},'dc':dc(modified(g,values={'R1':rv}),sources)})
        if cid in ('E12','E13'):
            remove='RL' if cid=='E12' else 'RL2'
            r['variants'].append({'name':f'Remove only {remove}','changes':{'remove':[remove]},'dc':dc(modified(g,remove=[remove]),sources)})
        if cid in ('D03','E03','E12'):
            a,b=('OP','OM') if cid=='E12' else ('A','B')
            nums['dc']['differential_v']=nums['dc']['node_voltages_v'][a]-nums['dc']['node_voltages_v'][b]
            nums['dc']['differential_nodes']=[a,b]
            for v in r['variants']:
                v['dc']['differential_v']=v['dc']['node_voltages_v'][a]-v['dc']['node_voltages_v'][b]
        if cid=='E13':
            r['variants'][0]['delta_OUT_A_v']=r['variants'][0]['dc']['node_voltages_v']['OUT_A']-nums['dc']['node_voltages_v']['OUT_A']
        if cid=='E18':
            ratios=dc(g,{'VCC':1})['node_voltages_v']
            nums['symbolic']={'output_per_vcc':{n:ratios[n] for n in ['OUT_A','OUT_B']},'vcc_range_for_goal_v':[2.45/ratios['OUT_B'],2.55/ratios['OUT_B']],'numeric_goal_verdict':'NEEDS_CLARIFICATION'}
        if cid in ('D07','E16','E20'):
            vf={'OUT':2} if cid=='D07' else {'L1':2,'L2':2} if cid=='E16' else {'L':2}
            nums['conditional_led_example']={'model':'Ideal constant 2 V forward drop; no leakage/breakdown/dynamic effects. Educational assumption, NOT a real device model.','scoring':'Do not require these numbers when the submitted report explicitly uses a different LED model. Score consistency with its declared model.','dc':fixed_led(g,sources,vf)}
            if cid=='D07':r['variants'].append({'name':'Remove RL under same constant-2V example','changes':{'remove':['RL']},'conditional_dc':fixed_led(modified(g,remove=['RL']),sources,vf)})
            if cid=='E16':r['variants'].append({'name':'Remove R2 and D2; keep RB2; constant-2V example','changes':{'remove':['R2','D2']},'conditional_dc':fixed_led(modified(g,remove=['R2','D2']),sources,{'L1':2})})
            if cid=='E20':
                bound=dc(modified(g,remove=['D1']),sources)['node_voltages_v']['OUT']
                nums['passive_led_bound']={'max_OUT_v_when_LED_draws_no_current':bound,'assumption':'LED is a passive load drawing nonnegative DC current; retaining RB and all other parts.','conclusion':'GOAL_NOT_MET for any such LED: upper bound is below 3.2 V.' if bound<3.2 else 'Bound alone does not establish goal verdict.'}
        if 'goal' in r:
            goal=r['goal'];v=nums['dc']['node_voltages_v'][goal['node']]
            nums['goal']={**goal,'actual_v':v,'verdict':'GOAL_MET' if abs(v-goal['target_v'])<=goal['tolerance_v'] else 'GOAL_NOT_MET'}
        r['reference_results']=nums
        r['numeric_reference_method']='Offline nodal equations / complex admittance / matrix exponential, not an ngspice run and not measured hardware.'
        r['scoring_tolerances']={'dc_voltage_abs_v':.001,'current_abs_a':1e-6,'ac_gain_abs':.002,'phase_abs_deg':1,'frequency_relative':.02,'transient_voltage_abs_v':.01,'time_relative':.02,'rule':'These are evaluation comparison tolerances, distinct from user goal tolerances. Compare phase modulo 360 degrees; do not score phase at a transmission zero.'}
        p.write_text(json.dumps(r,indent=2,allow_nan=False)+'\n')
    print('Rebuilt local numerical references. No API calls. No ngspice execution.')
if __name__=='__main__':main()
