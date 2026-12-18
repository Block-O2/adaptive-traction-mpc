"""Frozen BAT-3C STOP/HOLD. Private work robot and two-phase state update, never touches a plant."""
from base import *
from copy import copy
import importlib.util
spec=importlib.util.spec_from_file_location('bat3c_stop','../BAT-3C/robot_stop.py')
code=importlib.util.module_from_spec(spec);sys.modules[spec.name]=code;spec.loader.exec_module(code)
assert code.STOP_BETA==.8
def archived(i):
    o=snapshot(i)
    d=o['runtime']['measurement_layer']['_current']
    # Recorded sensor interface fixture. This does not establish independent delivery.
    m=NS(**{k:v for k,v in d.items() if k!='__class__'})
    return (m,m,d['sample_time_s'],I['force'],I['moment'])
def service():
    return code.RobotStop(snapshot()['runtime']['plant']['attachment_from_cuff']['translation'],
                          min(L['joint_velocity_completion_tolerance_rad_s']))
class Backup:
    def __init__(self):
        self.live=service()
        self.work=service().robot
        self.pending=None
    def prepare(self,args,source):
        if self.pending is not None:raise RuntimeError('PENDING')
        if abs(source.step*.00025-args[2])>1e-10:raise ValueError('WRONG_STOP_SOURCE')
        shadow=copy(self.live)
        shadow.robot=self.work
        # Frozen command() reads older arrays but only creates new gains/target;
        # protect them from aliases even in case of future in-place changes.
        for k in ('kp','kd','target','initial_q'):
            x=getattr(shadow,k,None)
            if x is not None:setattr(shadow,k,x.copy())
        cmd=shadow.command(*args)
        self.pending=(source,shadow,tuple(cmd.joint_torque_command_nm))
        return self.pending[2]
    def resolve(self,slot):
        pending,self.pending=self.pending,None
        if pending is None:return False
        source,shadow,tau=pending
        r=slot.last
        if (slot.state!='CONSUMED' or r is None or r is not slot.ticket or r.branch!='STOP' or
            r.src is not source or r.parent!=source.parent or r.step!=source.step+20 or r.tau!=tau):return False
        self.work,self.live=self.live.robot,shadow
        return True
