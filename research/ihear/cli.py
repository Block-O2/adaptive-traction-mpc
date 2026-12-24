"""iHEAR | Independent simulations and checks against archived results."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE = HERE / 'phase1'
PROFILES = HERE / 'configs'
RESULTS = Path(os.environ.get('IHEAR_RESULTS', Path.home() / 'ihear-public-results')).expanduser().resolve()
ARMS = ('B16', 'RT7a', 'both')
PEOPLE = ('P00', 'P01', 'P02', 'P03', 'P04')
MANIFEST_SHA = '9c6d343a5c83a39d7bb39515540adc905706639f6d3a26805d351ee7ab6effda'
REFERENCE_SHA = 'a48df2771ee4c9f9466b3b1d51658f9eb43dd9df62c09f9e64e0ec7ade81d01b'


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def store(path, record):
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def resolve_profile(args):
    name = args.config
    path = Path(name).expanduser()
    if '/' not in name and not name.endswith('.json'):
        path = PROFILES / (name + '.json')
    cfg = read(path)
    if not isinstance(cfg, dict) or set(cfg) != {'person', 'controller'}:
        raise ValueError('Expected exactly two keys, controller and person')
    if cfg['controller'] not in ARMS or cfg['person'] not in PEOPLE:
        raise ValueError('Unknown controller or model')
    return dict(controller=args.controller or cfg['controller'], person=args.person or cfg['person'],
                config=path.name, config_sha256=sha(path))


def snapshot(dest):
    manifest = BASE / 'MANIFEST.json'
    if sha(manifest) != MANIFEST_SHA:
        raise ValueError('Public manifest mismatch')
    # Copy only registered inputs. Never link writable data or compiled binaries back to source.
    for name, digest in {**read(manifest), 'MANIFEST.json': MANIFEST_SHA}.items():
        src = BASE / name
        if src.resolve() != src or not src.is_relative_to(BASE) or sha(src) != digest:
            raise ValueError('Unexpected input ' + name)
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)


def process(task, person, work, job):
    log = job / (task + '.log')
    print('Running', task, person if task != 'bl' else '', flush=True)
    with log.open('xb') as stream:
        status = subprocess.run([sys.executable, '-I', '-B', 'run.py', task, person, '--isolate'],
                                cwd=work, stdout=stream, stderr=subprocess.STDOUT)
    if status.returncode:
        print(log.read_text(errors='replace')[-1600:], file=sys.stderr)
        raise RuntimeError(f'{task} failed. See {log}')


def collect(rt, job):
    # Expose outputs with their original names. Always retain failure evidence.
    for sub in ('runs', 'raw', 'replay', 'logs', 'scores'):
        if (rt / sub).is_dir():
            (rt / sub).rename(job / sub)
    for sub in ('results', 'work'):
        for path in (rt / sub).glob('*.json'):
            if path.name != 'audit.json':
                path.rename(job / path.name)


def summarize(job, record):
    print(job)
    print(record['status'], record['task'], record.get('person', ''), record.get('controller', ''))
    for arm, result in record.get('arms', {}).items():
        print(arm, result)
    if 'comparison' in record:
        print('Arm     Steps      Task (s)     Force (N s)     Moment (Nm s)   Arrays/fields')
        for arm, data in record['comparison'].items():
            s = data['measures']
            print(f"{arm:6s} {data['steps']:7d} {s['duration_s']:10.3f} {s['JF_Ns']:14.6f}"
                  f" {s['JM_Nms']:16.6f}    {data['arrays']}/{data['fields']}")
    if 'bl' in record:
        print('Callbacks', ', '.join(record['bl']['callbacks']), '  Actors', ', '.join(record['bl']['actors']))
    if 'error' in record:
        print(record['error'])


def execute(task, cfg):
    if RESULTS.is_relative_to(REPO):
        raise ValueError('Choose IHEAR_RESULTS outside the source tree')
    RESULTS.mkdir(parents=True, exist_ok=True)
    start = dt.datetime.now().astimezone()
    name = start.strftime('%Y%m%d-%H%M%S-%f') + '-' + (cfg['person'] + '-' + cfg['controller'] if cfg else 'bl')
    job = RESULTS / name
    job.mkdir()
    print('Output', job, flush=True)
    record = dict(task=task, status='RUNNING', started=start.isoformat(), **cfg,
                  python=sys.version.split()[0], launcher_sha256=sha(Path(__file__)),
                  phase1_manifest=MANIFEST_SHA, mode='science' if cfg else 'interface')
    store(job / 'summary.json', record)
    person = cfg.get('person', 'P00')
    try:
        with tempfile.TemporaryDirectory(prefix='.work-', dir=job) as tmp:
            work = Path(tmp)
            snapshot(work)
            rt = work / 'engine/rt7a'
            try:
                if task == 'bl':
                    process('bl', person, work, job)
                    data = read(rt / 'results/bl_check.json')
                    record['bl'] = {k:list(data[k]) for k in ('callbacks','actors')}
                else:
                    selected = cfg['controller']
                    record['arms'] = {}
                    for arm in (ARMS[:2] if selected == 'both' else [selected]):
                        process(arm, person, work, job)
                        if arm == 'B16':
                            data = read(rt / 'scores' / f'compute_{person}_B16.json')
                            if not data['valid'] or data['status'] != 'COMPLETE':
                                raise RuntimeError('Original B16 checks did not pass')
                            result = dict(status=data['status'], jf=data['phases']['TASK']['jf'],
                                          jm=data['phases']['TASK']['jm'])
                        else:
                            data = read(rt / 'runs/D2' / ('s' + person) / 'shutdown.json')
                            if data['status'] != 'COMPLETE':
                                raise RuntimeError('RT7a incomplete. See shutdown.json')
                            result = dict(status=data['status'], steps=data['step'])
                        record['arms'][arm] = result
                    if selected == 'both':
                        # The original cross-subject audit reads P00 identity fields only after closing both arms.
                        # Supply the unmodified archival reference only when P00 was not simulated here.
                        ref = rt / 'runs/compute_P00_B16/id.json'
                        if person != 'P00':
                            source = HERE / 'reference/B16_P00_id.json'
                            if sha(source) != REFERENCE_SHA:
                                raise ValueError('P00 identification record mismatch')
                            ref.parent.mkdir()
                            shutil.copyfile(source, ref)
                            record['offline_P00_reference'] = REFERENCE_SHA
                        try:
                            process('score', person, work, job)
                        finally:
                            if person != 'P00':
                                ref.rename(work / 'archived_identity.json')
                                ref.parent.rmdir()
                        report = read(rt / 'results' / ('compare_' + person + '.json'))
                        record['comparison'] = {a:{k:d[k] for k in ('steps','arrays','fields','measures',
                                                  'mismatches','task_deltas')} for a,d in report.items()}
            finally:
                collect(rt, job)
        record['status'] = 'PASS' if task == 'bl' or record.get('comparison') else 'COMPLETE'
    except BaseException as exc:
        record.update(status='FAILED', error=str(exc) or type(exc).__name__)
        raise
    finally:
        record['ended'] = dt.datetime.now().astimezone().isoformat()
        store(job / 'summary.json', record)
    summarize(job, record)


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog='./ihear')
    modes = parser.add_subparsers(dest='task', required=True)
    launch = modes.add_parser('run', help='Run in simulation time. Select both for paired scoring')
    launch.add_argument('--config', default='default', help='default, b16, rt7a or a JSON file')
    launch.add_argument('--person', choices=PEOPLE)
    launch.add_argument('--controller', choices=ARMS)
    launch.add_argument('--dry-run', action='store_true', help='Print the resolved configuration only')
    modes.add_parser('verify', help='Check the public inputs and published results offline')
    modes.add_parser('bl', help='Test policy callbacks and four frozen actors')
    modes.add_parser('list', help='List results')
    modes.add_parser('smoke', help='Build and load both controllers without stepping the plant')
    modes.add_parser('catalog', help='List models and reference measurements')
    show = modes.add_parser('show', help='Show one run (latest by default)')
    show.add_argument('id', nargs='?', default='latest')
    args = parser.parse_args()
    if args.task in ('verify', 'run', 'bl', 'smoke', 'catalog'):
        if sha(BASE / 'MANIFEST.json') != MANIFEST_SHA:
            raise ValueError('Public manifest mismatch')
        if sha(HERE / 'reference/B16_P00_id.json') != REFERENCE_SHA:
            raise ValueError('P00 identification record mismatch')
    if args.task == 'run':
        cfg = resolve_profile(args)
        if args.dry_run:
            print(json.dumps(cfg, indent=2), RESULTS)
        else:
            execute('run', cfg)
    elif args.task == 'bl':
        execute('bl', {})
    elif args.task == 'smoke':
        with tempfile.TemporaryDirectory(prefix='ihear-check-') as temp:
            work = Path(temp)
            snapshot(work)
            for command in ('build', 'smoke'):
                subprocess.run([sys.executable, '-I', '-B', 'run.py', command, '--isolate'],
                               cwd=work, check=True)
    elif args.task == 'verify':
        subprocess.run([sys.executable,'-I','-B','run.py','verify'], cwd=BASE,check=True)
        index = REPO / 'assets/ihear/sha256.json'
        if sha(index) != '723a957eb8a1d97e1267aba5f671bd6b881dc8bb3c52db9e84d410ad43bf3c0d':
            raise ValueError('Presentation manifest mismatch')
        media = read(index)
        for name, digest in media.items():
            p = REPO / 'assets/ihear' / name
            if not p.resolve().is_relative_to(REPO / 'assets/ihear') or sha(p) != digest:
                raise ValueError('Media mismatch ' + name)
        print(len(media), 'presentation files checked')
    elif args.task == 'catalog':
        print('Controllers B16 / RT7a / both    Presets default / b16 / rt7a')
        print('Archived comparison    P00 standard  P01 light  P02 heavy  P03 short  P04 long')
        with (BASE/'evidence/five/task.csv').open(encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                print(r['person'],r['arm'],f"{float(r['duration_s']):.3f} s  {float(r['JF_Ns']):.3f} N·s")
    else:
        jobs = sorted((p.parent for p in RESULTS.glob('*/summary.json') if p.parent.resolve().parent==RESULTS),reverse=True)
        if args.task == 'list':
            print(RESULTS)
            for job in jobs:
                print(job.name, read(job/'summary.json')['status'])
        else:
            job = next((p for p in jobs if args.id in ('latest',p.name)),None)
            if job is None:
                raise ValueError('Run not found. Try ./ihear list')
            summarize(job, read(job/'summary.json'))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as err:
        sys.exit(str(err))
