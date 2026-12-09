#!/usr/bin/env python3
"""Run Stage 4 verification and preserve logs, measurements and source identity.

Default: twelve correctness/component/performance suites. --include-studies also
runs both size sweeps. --suite selects individual suites for focused checks.
Synthesis and reproduction of the DOMjudge Perf score are separate checks.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BASE_SUITES = ('pht', 'direction-components', 'lh6', 'btb', 'gshare', 'forwarding',
               'pipeline', 'reset', 'instructions', 'tournament-benchmarks',
               'negative-benchmark', 'competition-benchmarks')
STUDY_SUITES = ('gshare-size-study', 'btb-size-study')


def commands(output):
    scripts = {
        'pht': ['run_pht_checks.py'],
        'direction-components': ['run_direction_predictor_checks.py'],
        'lh6': ['lh6-checks/run_checks.py'],
        'btb': ['run_btb_checks.py'],
        'gshare': ['run_gshare_checks.py'],
        'forwarding': ['run_forwarding_checks.py'],
        'pipeline': ['run_pipeline_checks.py', '--all'],
        'reset': ['run_reset_checks.py'],
        'instructions': ['run_instruction_benchmarks.py', '--all'],
        'tournament-benchmarks': ['run_tournament_benchmarks.py', '--output', str(output/'tournament.json')],
        'negative-benchmark': ['run_negative_branch_benchmark.py', '--require-slowdown',
                               '--output', str(output/'negative.json')],
        'competition-benchmarks': ['run_competition_benchmarks.py', '--output', str(output/'competition.json')],
        'gshare-size-study': ['run_predictor_size_sweep.py', '--output', str(output/'gshare-sizes.json')],
        'btb-size-study': ['run_btb_size_sweep.py', '--output', str(output/'btb-sizes.json')],
    }
    return {name: [sys.executable, '-u', str(ROOT/'verif'/args[0]), *args[1:]]
            for name, args in scripts.items()}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def source_identity():
    # Hash content and relative filenames, including supplied test inputs. Do
    # not hash generated logs, bytecode or build products.
    paths = set(path for path in (ROOT/'code').rglob('*') if path.is_file())
    paths.update(path for path in (ROOT/'verif').iterdir()
                 if path.is_file() and path.suffix in ('.py', '.sv', '.json'))
    paths.update(path for path in (ROOT/'verif/tests').rglob('*') if path.is_file())
    paths.update(path for path in (ROOT/'verif/lh6-checks').rglob('*')
                 if path.is_file() and path.suffix in ('.py', '.sv', '.json', '.x'))
    workflow = ROOT/'.github/workflows/stage4-verification.yml'
    if workflow.exists():
        paths.add(workflow)
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b'\0')
        digest.update(path.read_bytes() + b'\0')
    revision = None
    tracked_changes = None
    root_check = subprocess.run(['git', 'rev-parse', '--show-toplevel'], cwd=ROOT,
                                capture_output=True, text=True)
    if root_check.returncode == 0 and Path(root_check.stdout.strip()).resolve() == ROOT:
        revision = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT,
                                  capture_output=True, text=True, check=True).stdout.strip()
        tracked_changes = subprocess.run(['git', 'diff', '--quiet', 'HEAD'], cwd=ROOT).returncode != 0
    return {'source_sha256': digest.hexdigest(), 'source_file_count': len(paths),
            'git_revision': revision, 'tracked_changes': tracked_changes}


def stop_process_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def execute_suite(command, log_path, timeout):
    started = time.monotonic()
    status = 'failed'
    with log_path.open('w') as log:
        process = subprocess.Popen(command, cwd=ROOT, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            returncode = process.wait(timeout=timeout)
            status = 'passed' if returncode == 0 else 'failed'
        except subprocess.TimeoutExpired:
            stop_process_group(process)
            log.write(f'\nSuite exceeded {timeout} seconds; process group stopped.\n')
            returncode, status = 124, 'timed_out'
        except KeyboardInterrupt:
            stop_process_group(process)
            log.write('\nVerification interrupted; process group stopped.\n')
            returncode, status = 130, 'interrupted'
    return {'status': status, 'exit_code': returncode,
            'elapsed_seconds': round(time.monotonic()-started, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--include-studies', action='store_true', help='Include the 140/132-comparison size sweeps')
    selection.add_argument('--suite', action='append', choices=BASE_SUITES+STUDY_SUITES,
                           help='Run selected suites only; may be repeated')
    parser.add_argument('--list', action='store_true', help='Print selected suites without running them')
    parser.add_argument('--output-dir', type=Path, default=ROOT.parent/'stage4-verification-results',
                        help='Parent directory for a fresh run folder; existing results are preserved')
    parser.add_argument('--timeout-seconds', type=int, default=900, help='Maximum wall time per suite')
    args = parser.parse_args()
    selected = list(dict.fromkeys(args.suite)) if args.suite else list(
        BASE_SUITES + (STUDY_SUITES if args.include_studies else ()))
    if args.timeout_seconds < 1:
        parser.error('--timeout-seconds must be positive')
    if args.list:
        print('\n'.join(selected))
        return 0
    missing = [tool for tool in ('git', 'verilator', 'make') if not shutil.which(tool)]
    if missing or not (shutil.which('c++') or shutil.which('g++') or shutil.which('clang++')):
        parser.error('Need git, Verilator, make and a C++ compiler on PATH')
    version = subprocess.run(['verilator', '--version'], capture_output=True, text=True, check=True)
    parent = args.output_dir.expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%SZ-'), dir=parent))
    suite_commands = commands(output)
    report = {
        'schema_version': 1, 'started_utc': utc_now(), 'finished_utc': None,
        'python_version': platform.python_version(), 'platform': platform.platform(),
        'verilator_version': version.stdout.strip(), **source_identity(),
        'timeout_seconds_per_suite': args.timeout_seconds,
        'all_passed': False, 'passed_suite_count': 0,
        'selected_suite_count': len(selected),
        'suites': [{'name': name, 'status': 'not_run', 'command': suite_commands[name],
                    'log_file': f'{name}.log'} for name in selected],
        'scope': 'Simulation verification, including supplied competition programs; synthesis and DOMjudge Perf scoring are separate.',
    }
    summary = output/'summary.json'

    def save_report():
        summary.write_text(json.dumps(report, indent=2)+'\n')

    save_report()
    print(f'Results: {output}', flush=True)
    print(f"Tool: {report['verilator_version']}", flush=True)
    for suite in report['suites']:
        print(f"RUN {suite['name']}", flush=True)
        try:
            suite.update(execute_suite(suite['command'], output/suite['log_file'], args.timeout_seconds))
        except OSError as error:
            suite.update(status='failed', exit_code=1, error=str(error))
        if suite['status'] == 'passed':
            report['passed_suite_count'] += 1
            print(f"PASS {suite['name']} ({suite['elapsed_seconds']:.1f}s)", flush=True)
            save_report()
        else:
            report['finished_utc'] = utc_now()
            save_report()
            print(f"FAIL {suite['name']}: {suite['status']}; log={output/suite['log_file']}", flush=True)
            log = output/suite['log_file']
            if log.exists():
                print('\n'.join(log.read_text(errors='replace').splitlines()[-30:]), flush=True)
            print(f'Saved incomplete verification report: {summary}', flush=True)
            return suite['exit_code'] if suite['exit_code'] > 0 else 1
    report['all_passed'] = True
    report['finished_utc'] = utc_now()
    save_report()
    print(f"{report['passed_suite_count']}/{report['selected_suite_count']} Stage 4 suites passed", flush=True)
    print(f'Summary: {summary}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
