"""Offline reproducible analysis. Run inside iHEAR-REP-2 with Python 3.10 and numpy 2.2.6."""
from pathlib import Path
import sys,subprocess
def run(script,*args):
    subprocess.run([sys.executable,'-B','research/'+script+'.py',*args],check=True)
if __name__=='__main__':
    names=sys.argv[1:] or ['A01','B01','C01','R03','R05','R30']
    long=[x for x in names if x.startswith('R')]
    for name in names:assert (Path('runs')/name/'exit').read_text().strip()=='0'
    run('verify',*names)
    run('performance',*names)
    run('chronology',*names)
    if long:
        small=[x for x in long if x.startswith(('R03','R05'))]
        if small:run('gate',*small)
        run('choices',*long)
        run('cycles',*long)
    for name in long:
        if name.startswith('R30'):
            if name=='R30':run('chronology','legacy')
            run('tails',name)
            run('reference',name)
            run('figures',name)
