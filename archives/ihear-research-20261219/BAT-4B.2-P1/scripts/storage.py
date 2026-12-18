from pathlib import Path
B=Path(__file__).resolve().parents[1]
def archive():
    return B/'runs' if (B/'runs').is_dir() else Path((B/'results/run_root.txt').read_text().strip())
R=archive()
