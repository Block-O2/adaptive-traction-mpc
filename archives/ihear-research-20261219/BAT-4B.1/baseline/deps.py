"""Record live implementation identities used to specialize isolated adapters."""
from integrated import *
def dump():
    fixed()
    import original_exact_sampler as orig, hermite_exact as exact
    p=lab.sensor_plant()
    g=rt._run_dev_a_active_recovery.__globals__
    act=g['validate_activation']
    choose=rt._run_executed_case.__globals__['choose_feedback_commissioning_target']
    functions=dict(sample=orig,exact=exact,activation=act,lower=act.__globals__['certified_original_schedule_lower'],
        geo=act.__globals__['clearance_geometry_signature'],mechanics=g['AdaptiveMechanicsScreenV22'],life=rt.ScientificPlanLifecycle.__base__,
        sensor_model=type(p),sensor_velocity=p.control_feedback_velocity_snapshot,
        evaluate=choose.__globals__['RigidTableReferenceEnvelopeV1'].check_quintic,
        launch=stream8.Fixed,prepare=rt.HumanWaypointMPCShadowContractV1.prepare,
        chooser=choose,supervisor=type(lab.alloc))
    for k,v in functions.items():
        (out/(k+'.txt')).write_text(inspect.getsource(v))
    print(list(vars(p)))
    store('modules.json',dict((k,inspect.getfile(v)) for k,v in functions.items()))
    print('sch',type(lab.sch),list(vars(lab.sch)))
if __name__=='__main__':dump()
