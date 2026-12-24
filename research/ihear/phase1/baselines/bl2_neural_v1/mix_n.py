"""No new simulation. Exact symmetric decomposition by task phase for measured pairs."""
from study import *
import pandas as pd
def collect(folder):
    p=Path(folder)
    table=pd.read_csv(p/'stages.csv')
    table=table[table.split.isin(['test','dev'])]
    src=table.set_index(['run','phase'])
    assert src.index.is_unique
    rows=[]
    for row in table[table.phase=='TASK'].itertuples():
        b=src.loc[(row.base,'TASK')]
        local=[]
        for phase in PH:
            a=src.loc[(row.run,phase)];c=src.loc[(row.base,phase)]
            w=a.time/row.time;v=c.time/b.time
            within=(a.fmean-c.fmean)*(w+v)/2
            share=(w-v)*(a.fmean+c.fmean)/2
            item=dict(split=row.split,run=row.run,base=row.base,arm=row.arm,h=row.h,noise=row.noise,
                      version=row.version,selected=row.selected,phase=phase,duration=a.time,
                      shift_s=a.time-c.time,weight=w,base_weight=v,within_N=within,share_N=share,
                      within_pp=-100*within/b.fmean,share_pp=-100*share/b.fmean)
            local.append(item)
        assert abs(sum(x['within_N']+x['share_N'] for x in local)-row.fmean+b.fmean)<1.e-7
        assert abs(sum(x['within_pp']+x['share_pp'] for x in local)-row.mean_gain)<1.e-7
        rows+=local
    v=pd.DataFrame(rows)
    v.to_csv(p/'mix.csv',index=False,encoding='utf-8-sig')
    print(v[v.selected].groupby(['split','arm','h','noise'])[['within_pp','share_pp']].sum().groupby(
        ['split','arm','h']).mean().groupby(['split','arm']).mean())
if __name__=='__main__':collect(sys.argv[1])
