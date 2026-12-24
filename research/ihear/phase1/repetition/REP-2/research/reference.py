"""Compact, machine-readable matching baseline. Group means are descriptive over cycles."""
from records import *
from itertools import combinations
def create(tag):
    def table(k):return rows('tables/'+tag+'_'+k+'.csv')
    d=Data(tag);assert len(d.parts)==30 and not d.cfg['extra_ticks']
    c=read('checks/'+tag+'_continuity.json')
    assert c['result']=='PASS'
    pairs=table('pairs');edge=table('boundary_diffs')
    assert len(pairs)==435 and len(edge)==1305
    summary=[]
    for lo,hi in ((1,30),(2,4),(2,30),(5,30),(6,30)):
        for lag in (0,1,2):
            subset=[r for r in pairs if lo<=int(r['earlier'])<int(r['later'])<=hi and (not lag or int(r['lag'])==lag)]
            s=dict(start=lo,end=hi,lag=lag or 'all',pairs=len(subset))
            for k in subset[0]:
                if k not in ['earlier','later','lag','common_A_s']:s['max_abs_'+k]=max(abs(float(q[k])) for q in subset)
            for event in ('A','M','T'):
                sel=[r for r in edge if r['event']==event and lo<=int(r['earlier'])<int(r['later'])<=hi and (not lag or int(r['lag'])==lag)]
                assert len(sel)==len(subset)
                for k in ('q_deg','dq_deg_s','ddq_deg_s2','force_N','moment_Nm','tau_Nm','observer_deg','observer_deg_s',
                         'fast_deg_s2','slow_deg_s2','response_N','response_Nm','ref_history_deg','remaining_ms'):
                    s[event+'_boundary_'+k]=max(float(q[k]) for q in sel)
            summary.append(s)
    save(tag+'_regimes',summary)
    ag=table('aggregates')
    group={}
    for row in ag:
        group.setdefault(row['group'],{})[row['metric']]={k:float(v) for k,v in row.items() if v and k not in ('group','metric')}
    stages=table('costs')
    assert len(stages)==61 and len(table('repetitions'))==30 and len(table('transitions'))==29
    assert int(stages[-1]['to_step'])==c['steps']
    for key in ('duration_s','JF_Ns','JM_Nms'):
        v=sum(group[k][key]['sum'] for k in ('startup','motion','bridges'))
        assert abs(v-group['session'][key]['sum'])<1e-8
    # Every neighboring decision and candidate comparison, plus all pairs with R2.
    calls=table('plan_pairs')
    matches=[r for r in calls if int(r['earlier'])>=2]
    changed=sum(any(int(rec[k])!=0 for k in ('unpaired_calls','unpaired_candidates','status_or_audit_changed','candidate_numeric_changed',
                        'selection_changed','new_inc_changed','choice_numeric_changed','digest_changed','relative_source_changed')) for rec in matches)
    assert {int(x['later']) for x in matches if x['earlier']=='2'}==set(range(3,31))
    assert sum(int(x['mpc_calls']) for x in table('repetitions'))==len(table('requests'))
    write('checks/'+tag+'_learning_reference.json',dict(fingerprint=c['physics37_sha256'],case='P00',belief=351,
        learning=False,live_identifier=False,N_humans=1,N_sessions=1,rounds=30,rounds_independent=False,
        physical_dt_s=.00025,cost='trapezoid on native wrench norms including shared endpoints',
        motion_only='A through T',bridge='T through next A',primary_motion_group='R6_end',session_includes_startup_and_all_bridges=True,
        groups=group,plan_comparisons_after_R1=len(matches),plan_differences=changed,metrics='tables/'+tag+'_repetitions.csv',
        states='tables/'+tag+'_states.csv',raw_parameters='runs/'+tag+'/identifier_off.json'))
if __name__=='__main__':create(sys.argv[1] if len(sys.argv)>1 else 'R30')
