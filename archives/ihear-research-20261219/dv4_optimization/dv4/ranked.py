"""Experimental approximate order of candidate certification; no changes to physical guards.

Only attempt the lowest-cost unrestored SLSQP candidate first. If all such candidates
are rejected or no improvements exist, call the complete original restoration search.
"""
import ast,inspect,textwrap
def install():
    import joint_decision as jd,stage1g_driver as driver
    old=jd.optimize
    src=inspect.getsource(old)
    # Keep the original objective, incumbent, generator, bounds, optimizer, tolerances.
    i=src.index('    for family,witness_phase,build in families:',src.index('except (ValueError,RuntimeError):continue'))
    j=src.index('        for exponent in range(17)',i)
    prefix=src[:i].replace('    if chosen is None:\n','    if chosen is None:return original(**inputs)\n    if chosen is None:\n',1)
    prefix=prefix[:prefix.index('    if chosen is None:\n')] # original fallback handles invalid incumbents
    k=prefix.index('    start=time.monotonic()')
    prefix=prefix[:k]+'    inputs=locals().copy()\n'+prefix[k:]
    src=prefix+'    pool=[]\n'+src[i:j]+"""        records.append(row)
        if opt.success:
            try:
                # Follow the original binary64 expression even at exponent zero.
                u=guess+(opt.x-guess)
                s=wrap(build(u),phase,task_phase,witness_phase)
                score=obj.evaluate(s.plan)
                if score['J']<best:pool.append((score['J'],len(records)-1,s,u,score))
            except (ValueError,RuntimeError) as e:row['rejections'].append(dict(exponent=0,reason=str(e)))
    for _,i,s,u,score in sorted(pool,key=lambda r:(r[0],r[1])):
        try:
            cert=certificate(s,scheduler,belief,offset)
            if not cert['feasible']:raise ValueError('FULL_CERTIFICATE_REJECTED')
            cov=prepare_events(s,scheduler,belief,offset,phase_elapsed_s,epoch_s,through_s=.100)
            chosen=s;best=score['J'];chosen_certificate=cert;coverage=cov
            selected=dict(family=records[i]['family'],u=u,restoration_exponent=0)
            records[i].update(accepted=True,score=score,restoration_exponent=0)
            break
        except (ValueError,RuntimeError) as e:records[i]['rejections'].append(dict(exponent=0,reason=str(e)))
    if coverage is None and not pool and not any(r['rejections'] for r in records):
        coverage=prepare_events(chosen,scheduler,belief,offset,phase_elapsed_s,epoch_s,through_s=.100)
    if coverage is None:
        s,c,r=original(**inputs);r['full_restoration_fallback']=True
        r['wall_s']=time.monotonic()-start
        return s,c,r
"""+src[src.index('    return chosen,coverage,dict('):]
    ns={**old.__globals__,'original':old}
    exec(compile(src,'<ranked-v4>','exec'),ns)
    driver.optimize=ns['optimize']
