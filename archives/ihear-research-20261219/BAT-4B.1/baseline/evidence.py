"""Store new large simulations on the dedicated evidence disk, without links or relocation."""
from pathlib import Path
import os,sys,shutil,json,re,hashlib
base=Path('D:/CodexResearchEvidence' if os.name=='nt' else '/data/evidence')/'iHEAR_BAT_ClosedLoop_20261216'
local=Path(__file__).resolve().parent/'runs'
def source_for(tag):
    if not re.fullmatch('[a-zA-Z0-9_]+',tag):raise ValueError(tag)
    d=local/tag
    if not (d/'volume.json').exists():return d
    z=json.loads((d/'volume.json').read_text())
    if z!=dict(volume=base.name,tag=tag):raise ValueError(z)
    p=base/tag
    if p.resolve()!=base.resolve()/tag or not (p/'arguments').exists():raise FileNotFoundError(p)
    return p

def copy_summary(folder,source):
    keep={'arguments','log','exit','front.csv','latency.csv','plans.csv','clock.csv',
          'prefix_jobs.csv','score.json','stops.csv','edge_checks.json','exposure.csv','dwell.csv'}
    records=[]
    for f in sorted(source.rglob('*')):
        if not f.is_file():continue
        assert not f.is_symlink()
        size=f.stat().st_size
        copy=f.parent==source and (f.name in keep or (size<90000 and f.suffix in ('.json','.csv')))
        if copy and not (folder/f.name).exists():shutil.copyfile(f,folder/f.name)
        records.append((f.relative_to(source).as_posix(),size,hashlib.sha256(f.read_bytes()).hexdigest(),copy))
    (folder/'inventory.json').write_text(json.dumps(records))

def main(stage,tag):
    assert os.name=='posix' and re.fullmatch('[a-zA-Z0-9_]+',tag)
    folder=local/tag;source=base/tag
    assert folder.resolve()==local/tag and folder.is_dir() and base.parent.resolve()==base.parent
    if stage=='create':
        assert not list(folder.iterdir())
        assert base.parent.is_dir() and base.resolve()==base
        assert shutil.disk_usage(base.parent).free>15*1024**3
        base.mkdir(exist_ok=True)
        source.mkdir()
        (folder/'volume.json').write_text(json.dumps(dict(volume=base.name,tag=tag)))
    else:
        assert stage=='close' and source==source_for(tag)
        copy_summary(folder,source)
if __name__=='__main__':main(*sys.argv[1:])
