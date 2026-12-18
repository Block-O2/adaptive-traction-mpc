"""Decode logged prediction diagnostics at the anomaly, including the unmodified B reference."""
import json,gzip,os,csv
from pathlib import Path
root=Path('D:/CodexResearchEvidence' if os.name=='nt' else '/data/evidence')
out=Path(__file__).resolve().parent/'analysis'
def summarize(p):
    with gzip.open(p/'native/runtime_artifacts.json.gz') as f: w=json.load(f)
    t0=w['task_decisions'][0]['request_measurement_timestamp_s']
    trace={round(4000*q['time_s']):q for q in w['trace']}
    data=[]
    for j in w['execution_attempts']:
        cf=j.get('clearance_feedback',{})
        t=j['start_physics_s']
        if t<t0-1e-9 or 'post_filter_gap_constraint_satisfied' not in cf:continue
        k=round((t-t0)/.005)
        assert abs(t-t0-.005*k)<1e-8
        idx=round(t*4000)
        final=trace[round(j['end_physics_s']*4000)]
        r=dict(run=p.name,tick=k,t=.005*k,wall_s=t,applied=j['applied'],mode=j['mode'],
               before=trace[idx]['dev_d_measured_sleeve_gap_m'],after=final['dev_d_measured_sleeve_gap_m'],
               shank=trace[idx]['shank_clearance_session_m'],shank_next=final['shank_clearance_session_m'],
               geom=j['actual_loaded_target_geometry']['feasible'])
        for name in ('gap_m','gap_velocity_m_s','model_curvature_m_s2','required_gap_acceleration_m_s2',
                     'active','constraint_satisfied','post_filter_predicted_gap_acceleration_m_s2',
                     'post_filter_gap_constraint_satisfied'):
            r[name]=cf[name]
        r['box_max']=cf['model_curvature_m_s2']+sum(abs(g)*a for g,a in zip(cf['model_gap_gradient_m_rad'],cf['joint_acceleration_box_rad_s2']))
        data.append(r)
    print(p.name,len(data),min(x['before'] for x in data),
        [(x['tick'],x['before'],x['after'],x['box_max'],x['post_filter_predicted_gap_acceleration_m_s2'])
        for x in data if not x['post_filter_gap_constraint_satisfied']][:10])
    return data
if __name__=='__main__':
    old=root/'bl2_neural_v1/runs';new=root/'bl2_neural_diagnosis_v1/runs'
    rows=[]
    for p in [old/'test_F74021_X4_170631',new/'x4_frozen',new/'x4_spike',old/'test_B_X4_170631']:
        rows.extend(summarize(p))
    with (out/'clearance.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
