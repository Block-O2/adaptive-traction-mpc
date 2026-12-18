"""Approximate candidate-family pruning. Only used when a legal internal endpoint is offered.

Keep both independent continuous velocity variables, both tail constructors and the
original all-phase score. Invalid incumbents keep the entire frozen restoration search.
"""
import inspect
def install():
    import stage1g_driver as driver,joint_decision as jd
    src=inspect.getsource(jd.optimize)
    key="    # An invalid incumbent"
    assert src.count(key)==1
    src=src.replace(key,"    if endpoint is not None and chosen is not None:\n        families=[f for f in families if f[0].startswith('terminal_set_')]\n"+key)
    ns=dict(jd.optimize.__globals__)
    exec(compile(src,'<terminal families>','exec'),ns)
    driver.optimize=ns['optimize']
