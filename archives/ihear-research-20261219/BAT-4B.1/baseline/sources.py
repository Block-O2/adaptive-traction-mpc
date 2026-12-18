"""Read-only code map for live scientific kernels. No episode, actuator or solver."""
from overlap import *
import tier3,tier4,tick42
def expose(key,fn):
    try:
        s=inspect.getsource(fn);loc=inspect.getfile(fn)
        print(key,loc,len(s))
        (out/(key+'.txt')).write_text(s)
        return [key,loc,hashlib.sha256(Path(loc).read_bytes()).hexdigest()]
    except (TypeError,OSError) as e:print(key,e)
def gather():
    fixed()
    p=lab.sensor_plant()
    stream8.apply_arm(5)
    target={'tick':tick42,'interface':backup.code.robot_interface_sensor_truth,'cuff':backup.code.RobotCuffSensor,
      'le':speed.le,'hw':speed.hw,'sf':speed.sf,'ca':speed.ca,'exec':speed.ex,'robot':tier4.cr.CR12TorqueRobot,
      'fields':lab.model_key,'rguard':guard6.same,'corr':tier3.orig_correction,
      'act':revised.version,'stop':backup.code.RobotStop,'life':rt.ScientificPlanLifecycle.__base__,
      'mapping':lab.model_key,'solve':upper.measured_residual,'applyarm':stream8.apply_arm,'contract':rt,
      'maintain':p._refresh,'sample':p.observe,'jac':p._attachment_state,'soft':p.step_native}
    for i,cls in enumerate(type(p).__mro__):
        if cls is object:continue
        target['plant'+str(i)]=cls
    rows=[]
    for k,fn in target.items():
        r=expose(k,fn)
        if r:rows.append(dict(key=k,path=r[1],sha256=r[2]))
    table('inputs.csv',rows)
if __name__=='__main__':gather()
