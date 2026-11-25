#!/usr/bin/env python3
"""Compare static not-taken with gshare on deterministic synthetic workloads.

Copies RTL into temporary directories. Only the copied gshare index-width
constant is changed. A testbench-only override disables prediction for the
baseline; this compares simulation cycles, not hardware area or clock period.
GHR width and PHT index width vary together in the current implementation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from run_forwarding_checks import BASE, NOP, addi, beq, load, lui

ROOT = Path(__file__).resolve().parents[1]
DATA_OFFSET = 0x600


def run(command, cwd, timeout=180):
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True,
                                text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f'Host timeout: {command[0]}') from exc
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)
    return result


def patterns(count):
    # True means the measured conditional branch is actually taken.
    rng = 0x4201beef
    random_outcomes = []
    for _ in range(count):
        rng ^= (rng << 13) & 0xffffffff
        rng ^= rng >> 17
        rng ^= (rng << 5) & 0xffffffff
        rng &= 0xffffffff
        random_outcomes.append(bool(rng & 1))
    return {
        'always-taken': [True] * count,
        'always-not-taken': [False] * count,
        'alternating': [i % 2 == 0 for i in range(count)],
        'two-taken-two-not': [i % 4 < 2 for i in range(count)],
        'mostly-taken': [i % 32 != 31 for i in range(count)],
        'deterministic-random': random_outcomes,
    }


def program_image(outcomes):
    count = len(outcomes)
    # The load and pointer increment precede the measured BEQ at PC BASE+24.
    # Each iteration also executes one BNE controlling the loop.
    program = [lui(5, BASE), addi(5, 5, DATA_OFFSET), addi(6, 0, count),
               addi(7, 0, 0), load(8, 5), addi(5, 5, 4),
               beq(8, 0, 8), addi(7, 7, 1), addi(6, 6, -1),
               beq(6, 0, -20) | (1 << 12), addi(3, 0, 1), 0x73]
    words = [NOP] * 1000
    words[:len(program)] = program
    values = [0 if taken else 1 for taken in outcomes]
    start = DATA_OFFSET // 4
    words[start:start+count] = values
    expected = [0] * 32
    expected[2] = 0x01100000
    expected[3] = 1
    expected[5] = BASE + DATA_OFFSET + 4 * count
    expected[7] = sum(values)
    expected[8] = values[-1]
    return words, expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--widths', type=int, nargs='+', default=[6, 7, 8])
    parser.add_argument('--iterations', type=int, default=256)
    parser.add_argument('--output', type=Path, help='Save configuration and measurements as JSON')
    args = parser.parse_args()
    if not 2 <= args.iterations <= 512:
        parser.error('--iterations must be between 2 and 512')
    widths = sorted(set(args.widths))
    if not widths or any(width < 2 or width > 12 for width in widths):
        parser.error('--widths must be between 2 and 12')
    sources = sorted((ROOT/'code').glob('*'))
    digest = hashlib.sha256()
    for path in sources:
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    verilator_version = run(['verilator', '--version'], ROOT).stdout.strip()
    rows = []
    expected_lookup = {}
    workloads = patterns(args.iterations)
    with tempfile.TemporaryDirectory(prefix='branch-benchmarks-') as directory:
        temp = Path(directory)
        for number, width in enumerate(widths):
            work = temp / str(width)
            work.mkdir()
            shutil.copytree(ROOT/'code', work/'code')
            core = work/'code/rv_core.sv'
            text, replacements = re.subn(
                r'localparam\s+int\s+GSHARE_INDEX_WIDTH\s*=\s*\d+\s*;',
                f'localparam int GSHARE_INDEX_WIDTH = {width};', core.read_text())
            if replacements != 1:
                raise SystemExit('Expected one GSHARE_INDEX_WIDTH localparam; review the runner for this RTL revision')
            core.write_text(text)
            shutil.copyfile(ROOT/'verif/branch_benchmark_tb.sv', work/'branch_benchmark_tb.sv')
            build = run(['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
                         '--top-module', 'branch_benchmark_tb', '-Icode', '-DMEM_DEPTH=4096',
                         '--Mdir', 'obj', 'branch_benchmark_tb.sv',
                         *[str(p.relative_to(work)) for p in sorted((work/'code').glob('*.sv'))]], work)
            print(f'Build diagnostics, width {width}: ' + (build.stderr.strip() or 'none'), flush=True)
            # One disabled run is enough: the unused table size cannot steer Fetch.
            modes = ['disabled', 'gshare'] if number == 0 else ['gshare']
            for mode in modes:
                for name, outcomes in workloads.items():
                    words, expected = program_image(outcomes)
                    (work/'program.hex').write_text(''.join(f'{x:08x}\n' for x in words))
                    (work/'expected.hex').write_text(''.join(f'{x:08x}\n' for x in expected))
                    command = [str(work/'obj/Vbranch_benchmark_tb'),
                               '+MEM_PATH=program.hex', '+EXPECTED=expected.hex',
                               f'+BRANCHES={2*len(outcomes)}',
                               f'+TAKEN={sum(outcomes)+len(outcomes)-1}',
                               f'+PATTERN_BRANCHES={len(outcomes)}']
                    if mode == 'disabled':
                        command.append('+PREDICTION_OFF')
                    result = run(command, work, timeout=30)
                    match = re.search(r'^RESULT (.+)$', result.stdout, re.M)
                    if not match or 'BRANCH BENCHMARK PASS' not in result.stdout:
                        raise SystemExit(result.stdout + result.stderr)
                    metrics = {key:int(value) for key,value in re.findall(r'(\w+)=(\d+)',match.group(1))}
                    if mode == 'disabled':
                        if metrics['direction_misses'] != sum(outcomes)+len(outcomes)-1 or metrics['pattern_misses'] != sum(outcomes):
                            raise SystemExit('Disabled baseline did not behave as static not-taken')
                        expected_lookup[name] = metrics['cycles']
                    elif name not in expected_lookup:
                        raise SystemExit('Missing baseline measurement')
                    metrics.update(mode=mode, index_width=width, entries=1 << width,
                                   workload=name, baseline_cycles=expected_lookup[name])
                    rows.append(metrics)
                    accuracy = 100*(1-metrics['direction_misses']/metrics['branches'])
                    reduction = 100*(1-metrics['cycles']/metrics['baseline_cycles'])
                    label = 'static-NT' if mode == 'disabled' else f'gshare-{1 << width}'
                    print(f"PASS {label} {name}: cycles={metrics['cycles']} branches={metrics['branches']} misses={metrics['direction_misses']} pattern_misses={metrics['pattern_misses']}/{metrics['pattern_branches']} accuracy={accuracy:.2f}% cycle_reduction={reduction:.2f}%", flush=True)
    report = {'iterations':args.iterations, 'index_widths':widths,
              'rtl_sha256':digest.hexdigest(), 'verilator_version':verilator_version,
              'simulation_memory_bytes':4096,
              'notes':['Synthetic workloads; each run starts from reset.',
                       'All conditional branches include both the pattern branch and loop branch.',
                       'pattern_misses counts only the data-pattern branch.',
                       'GHR width and PHT index width vary together.',
                       'Synthetic programs use 4096-byte simulated RAM in all configurations; hardware configuration is unchanged.',
                       'Disabled prediction uses a testbench override; these are cycle comparisons, not area or timing results.'],
              'results':rows}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        print(f'Saved {args.output}', flush=True)
    print(f'{len(rows)} branch benchmark runs passed', flush=True)


if __name__ == '__main__':
    main()
