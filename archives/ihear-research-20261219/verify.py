"""Offline checks for the public iHEAR snapshot. Requires only Python 3.10+."""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
P1 = ROOT / "BAT-4B.2-P1"
B1 = ROOT / "BAT-4B.1"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify():
    items = (ROOT / "SHA256SUMS").read_text(encoding="utf8").splitlines()
    for item in items:
        expected, name = item.split("  ", 1)
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT) and digest(path) == expected, name)

    def files(folder):
        return {f.name: digest(f) for f in folder.iterdir() if f.is_file()}

    require(files(B1 / "final") == files(P1 / "final"), "control source")
    a, b = files(P1 / "final"), files(P1 / "spin")
    require(a.keys() == b.keys() and {k for k in b if b[k] != a[k]} == {"lane.cpp"}, "spin delta")
    old = b"if(due && a->count==19 && i>19-1) {"
    new = b"if(due && a->count==19 && a->remaining==20 && i>=15) {"
    lane = (P1 / "final/lane.cpp").read_bytes()
    require(lane.count(old) == 1 and lane.replace(old, new) == (P1 / "spin/lane.cpp").read_bytes(), "predicate")

    startup = [read(ROOT / "validation" / (s + ".json")) for s in ("A", "final", "spin")]
    require(all(r["exit"] == 0 and r["rows"] == 41200 and r["prefix_byte_equal"] for r in startup), "startup")
    require(len({r["sha256"] for r in startup}) == 1, "startup prefix")
    ref = read(ROOT / "validation/offline.json")
    table = rows(P1 / "tables/verification.csv")
    full = [r for r in table if r["fields"] == "47"]
    require(len(full) == 33 and len(table) == 58, "sample counts")
    require(all(r["closed"] == r["exact_prefix"] == "True" for r in table), "prefix")
    require(all(r["sha"] == ref["ca1_sha"] and int(r["n"]) == 88840 for r in full), "session")
    require({r["tag"] for r in table if r["passed"] == "18"} == {"scienceA", "scienceB"}, "scores")

    scores = [r for r in rows(B1 / "tables/scores.csv") if r["tag"] in ("a01", "final01") and r["stage"] == "TASK"]
    require(len(scores) == 2 and all(r["passed"] == "18" and abs(float(r["JF"]) - 854.4376752720724) < 1e-8 for r in scores), "B1 TASK")
    for arm, expected in (("A", (35536, 86, 68, 51, 0)), ("B", (35536, 58, 24, 2, 3))):
        def selected(name):
            return [r for r in rows(P1 / "tables" / name) if r["series"] == "ab" and r["arm"] == arm]
        # TASK is already the sum of OUTBOUND, HOLD and RETURN.
        diag = [r for r in selected("phases.csv") if r["mode"] == "diagnostic" and r["phase"] != "TASK"]
        strict = selected("strict.csv")
        require(len({r["tag"] for r in diag}) == len(strict) == 8, arm)
        sums = tuple(sum(int(r[key]) for r in diag) for key in ("n", "late", "heads", "P19"))
        count = sum(int(r["complete"]) for r in strict)
        require(sums + (count,) == expected, (arm, sums, count))
        print(arm, "windows, late, onsets, P19-only", sums, "strict", count, "/ 8")

    neural = ROOT / "BL2-N"
    spec = read(neural / "protocol/frozen.json")
    for policy in [*spec["selection"].values(), spec["high"]]:
        require(digest(neural / policy["weights"]) == policy["hash"], "actor hash")
    panel = {r["arm"]: r for r in rows(neural / "analysis/panel.csv") if r["split"] == "test"}
    for arm, count in {"F74021": 5, "H": 5, "B": 12, "R17v": 12}.items():
        require(int(panel[arm]["N"]) == 12 and int(panel[arm]["Q5"]) == count, arm)
    print("OK", len(items), "hashes, 58 saved sessions, 4 policies")


if __name__ == "__main__":
    verify()
