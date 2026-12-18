#!/usr/bin/env bash
set -eu -o pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg MPLCONFIGDIR="$PWD/env/mpl" OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 OMP_NUM_THREADS=1 PHYS_CPU=10
export TMPDIR="$PWD/env" XDG_CACHE_HOME="$PWD/env/cache" PILOT41_FAST=1 BAT_DATA="$PWD/raw" P5_ARM=C3 P44_PERIOD_MS=50 P43_DATA="$PWD/raw"
unset P44_ID_ON P43_PROVIDER P5_ENGINE P5_SERVICE P44_SEARCH P5_FIXED_GRID BAT_VOLUME
py=/home/research/envs/adaptive-online-rl-v1/bin/python
variant=$1
tag=$2
mode=$3
shift 3
[[ "$tag" =~ ^[A-Za-z0-9_]+$ && "$variant" =~ ^[A-Za-z0-9_]+$ ]]
exec 9>>logs/session.lock
flock -n 9 || exit 73
src="$PWD/$variant"
[[ "$variant" != A ]] || src="$PWD/baseline"
export PYTHONPATH="$src:$PWD/../BAT-3C.9:$PWD/../BAT-3C.8:$PWD/../BAT-3C.7:$PWD/../BAT-3C.6:$PWD/../BAT-3C.5:$PWD/../BAT-3C.4"
root="$(cat results/run_root.txt)"
export CL_RUN="$root/$tag"
test -d "$root"
test "$(df -BM --output=avail "$root" | tail -1 | tr -dc '0-9')" -gt 2400
test "$(df -BM --output=avail . | tail -1 | tr -dc '0-9')" -gt 2400
if test -e "raw/$tag"; then echo "existing raw"; exit 70; fi
entry=cadence
if [[ "$variant" != A ]]; then entry=controller; fi
case "$mode" in
 inventory) args=(20 12 9 10 science);;
 science) args=(20 3000 9 10 science mirror oracle);;
 diagnostic|enforce) args=(20 3000 9 10 "$mode");;
 fault) args=(20 12 9 10 science "$@"); entry=faults;;
 *) exit 64;;
esac
actual="$src/$entry.py"
if [[ "$variant" == A && "$mode" == fault ]]; then
    actual="$PWD/archive/fault_sources/abort_check.py"
    entry=abort_check
fi
test -f "$actual"
[[ "$variant" == final || "$variant" == spin || "$variant" == traced || "$variant" == spintrace ]]
mkdir "$CL_RUN"
cp "$src"/*.cpp "$CL_RUN/"
sha256sum "$src"/*.py "$src"/*.cpp > "$CL_RUN/source.sha256"
printf '%s %s %s %s cpu=15,23,10\n' "$variant" "$tag" "$entry" "${args[*]}" > "$CL_RUN/arguments"
printf '%s ' "$(date -Ins)" >>logs/index.log
cat "$CL_RUN/arguments" | tee -a logs/index.log
trap 's=$?; echo "$s" > "$CL_RUN/exit"; echo "$(date -Ins) $tag $s" >>logs/index.log' EXIT
command=("$actual")
if [[ "$mode" == inventory ]]; then command=("$PWD/tools/discover.py" "$actual"); fi
"$py" -B scripts/observe.py "$py" -B -u "$src/localpin.py" "${command[@]}" "${args[@]}" cpu=15,23,10 2>&1 | tee "$CL_RUN/log"
