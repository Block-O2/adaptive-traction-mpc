import sys,inspect,os,json
from pathlib import Path
sys.path.insert(0,str(Path('providers').resolve()))
import lab
from lab import human,geometry,alloc,world,cl
print(human,geometry,alloc.__dict__,alloc.surface_model.__dict__.keys(),world.FLOOR,world.K)
print(type(human),[x for x in dir(human) if not x.startswith('_')])
print(vars(alloc.surface_model).keys())
p=lab.sensor_plant()
print('plant',p.model.opt.integrator,p.model.opt.timestep, p.model.dof_armature,p.model.dof_damping,p.model.dof_frictionloss)
for key,typ in [('human',type(human)),('surface',type(alloc.surface_model)),('alloc',type(alloc)),('envelope',type(world.ENV))]:
    print(key,inspect.getsourcefile(typ))
    Path('evidence/'+key+'.txt').write_text(inspect.getsource(typ))
print('clearance',world.ENV)
for item in ['exact_runtime_reference','terminal_witness','reference_kernel']:
    m=__import__(item)
    print(item,m.__file__)
