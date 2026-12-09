#!/usr/bin/env python3
"""Generate comparable 1 KiB Stage 2 and final-core mapping reports."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


BASELINE = '9d56c98'
FINAL = '3209b5a'
LIBRARY = 'synthesis/sky130nm.lib'
ABC_SCRIPT = '+strash;dch;map -B 0.9;topo;stime -c;buffer -c -p;upsize -c;dnsize -c;stime -p'


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.PIPE)


def prepare(repo, revision, work, baseline=False):
    work.mkdir()
    revision = git(repo, 'rev-parse', '--verify', revision+'^{commit}').decode().strip()
    with zipfile.ZipFile(io.BytesIO(git(repo, 'archive', '--format=zip', revision, 'code', 'synthesis'))) as archive:
        archive.extractall(work)
    if baseline:
        # The old revision loads program images at runtime. Remove the same
        # simulation-only operations already guarded by SYNTHESIS in the final RTL.
        ram = work/'code/main_memory.sv'
        rtl = ram.read_text()
        edits = [
            (r'(?ms)^    // Temporary memory for loading program\n.*?(?=^    //---------- Instruction Load)', ''),
            (r'if \(\$isunknown\(pc_i\)\) begin\s+insn_o = \'0;\s+end\s+else if', 'if'),
            (r'\s*\$display\("IMEMORY:[^;]+;', ''),
            (r'if \(\$isunknown\(address\)\) begin\s+data_o = \'0;\s+end\s+else begin', 'begin'),
        ]
        for pattern, replacement in edits:
            rtl, count = re.subn(pattern, replacement, rtl)
            if count != 1:
                raise ValueError('Stage 2 simulation-only RAM code differs from the expected baseline')
        ram.write_text(rtl)
    return revision


def run_logged(command, work, log_name, max_seconds):
    log = work/log_name
    with log.open('w') as output:
        result = subprocess.run(command, cwd=work, stdout=output, stderr=subprocess.STDOUT,
                                timeout=max_seconds)
    if result.returncode:
        raise ValueError(f'{command[0]} exited {result.returncode}. See {log}')
    return log.read_text(errors='replace')


def evaluate(work, revision, timeout_seconds):
    sources = ' '.join(path.relative_to(work).as_posix() for path in sorted((work/'code').glob('*.sv')))
    (work/'abc.constr').write_text('set_driving_cell sky130_fd_sc_hd__buf_1\nset_load 0\n')
    (work/'mapped.ys').write_text(
        'plugin -i slang\n'
        f'read_slang --threads 1 -Icode -D MEM_DEPTH=1024 -D SYNTHESIS {sources}\n'
        'hierarchy -check -top rv_core\n'
        'proc\nopt\nmemory\nopt\nfsm\nopt\ntechmap\nopt\nflatten\nopt\n'
        f'dfflibmap -liberty {LIBRARY}\n'
        f'abc -liberty {LIBRARY} -constr abc.constr -D 10000 -script "{ABC_SCRIPT}"\n'
        'setundef -zero\nwrite_verilog synth.v\n'
        f'stat -liberty {LIBRARY}\n')
    synth = run_logged(['yosys', '-s', 'mapped.ys'], work, 'mapped.log', timeout_seconds)
    if not re.search(r'Mapping memory .*main_memory[^\n]*\n\s+created 256 \$dff cells and 0 static cells of width 32', synth):
        raise ValueError(f'Expected evidence that main RAM maps to 256 x 32 bits. See {work / "mapped.log"}')
    timing = run_logged(['sta', '-exit', 'synthesis/timing.tcl'], work, 'timing.log', timeout_seconds)
    area = re.findall(r'Chip area for module [^:]+:\s*([0-9.]+)', synth)
    period = re.search(r'period_min\s*=\s*([0-9.]+)', timing)
    wns = re.search(r'^wns max\s+(-?[0-9.]+)', timing, re.M)
    path = re.search(r'^Startpoint: (.+)\nEndpoint: (.+)\nPath Group: .*\nPath Type: max', timing, re.M)
    if not area or not period or not wns or not path:
        raise ValueError(f'Area, minimum period, or max path missing. See logs in {work}')
    return {'revision': revision, 'mapped_cell_area_um2': float(area[-1]),
            'minimum_period_ns': float(period[1]), 'wns_ns_at_10ns': float(wns[1]),
            'startpoint': path[1], 'endpoint': path[2]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--latest', default=FINAL, help='Final revision, defaults to recorded PR #16 merge')
    parser.add_argument('--output-dir', type=Path, default=Path.cwd()/'mapped-comparison')
    parser.add_argument('--timeout-seconds', type=int, default=300, help='Time limit per tool run')
    args = parser.parse_args()
    if not shutil.which('yosys') or not shutil.which('sta'):
        parser.error('Run inside the Crimson librelane environment with Yosys/Slang and OpenSTA')
    if args.timeout_seconds < 1:
        parser.error('--timeout-seconds must be positive')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix='matched-1k-', dir=args.output_dir.resolve()))
    print('Reports:', run_dir, flush=True)
    stage2, latest = run_dir/'stage2', run_dir/'latest'
    try:
        revisions = [prepare(args.repo, BASELINE, stage2, True), prepare(args.repo, args.latest, latest)]
        liberty = (latest/LIBRARY).read_bytes()
        if (stage2/LIBRARY).read_bytes() != liberty or (stage2/'synthesis/timing.tcl').read_bytes() != (latest/'synthesis/timing.tcl').read_bytes():
            raise ValueError('Expected identical Liberty files and STA constraints on both revisions')
        results = {}
        for label, work, revision in zip(('stage2', 'latest'), (stage2, latest), revisions):
            print('Mapping', label, revision[:7], flush=True)
            results[label] = evaluate(work, revision, args.timeout_seconds)
            print(json.dumps(results[label], indent=2), flush=True)
        report = {'scope': 'Matched 1 KiB RAM diagnostic with pre-placement timing',
                  'ram_bytes': 1024, 'clock_target_ns': 10,
                  'liberty_sha256': hashlib.sha256(liberty).hexdigest(), **results}
        (run_dir/'comparison.json').write_text(json.dumps(report, indent=2)+'\n')
        print('Comparison:', run_dir/'comparison.json')
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr.decode(errors='replace'))
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        parser.exit(1, f'{error}\nLogs in {run_dir}\n')


if __name__ == '__main__':
    main()
