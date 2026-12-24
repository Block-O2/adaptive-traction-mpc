"""Use the frozen BL0, BL1 and BL1.5 auditors. Never point their writers at old data."""
import sys
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'bl15_v1'))
import seal as a
a.S=a.a.S=a.d.S=P/'scores'
a.R=a.a.R=a.d.R=P/'runs'
if __name__=='__main__':
    for n in sys.argv[1:]:
        assert Path(n).name==n
        out=a.R/n
        if (out/'lossless.json').exists():continue
        if (out/'native/runtime_artifacts.json').exists():a.score(out)
        else:
            a.a.score_run(out)
            assert not a.d.score(n)['verified']
