from pathlib import Path
import sys
root=Path(__file__).resolve().parent
sys.path.append(str(root.parents[1]/'single_layer_force_mpc_v01_pilot3_1'))
from archive_raw import pack
def archive(folder):
    p=folder/'native/runtime_artifacts.json'
    if p.exists() and (folder/'run.json').is_file():pack(p)
if __name__=='__main__':
    for folder in (root/'controller/runs').iterdir():archive(folder)
