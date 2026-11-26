#!/usr/bin/env python3
"""Compare static NT, bimodal, gshare and tournament on identical branch patterns.

Uses the integrated core's current table sizes and BTB. A testbench override
selects the direction for the first three modes; tournament uses native wiring.
All components remain present and train in every mode. These are simulated
cycle and accuracy comparisons, not hardware area, power or timing results.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from run_forwarding_checks import BASE, NOP, addi, beq, load, lui

ROOT = Path(__file__).resolve().parents[1]
DATA_OFFSET = 0x600
MODES = ('static-NT', 'bimodal', 'gshare', 'tournament')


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
    # True means the data-dependent BEQ is taken. The BNE loop is counted too.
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
    parser.add_argument('--iterations', type=int, default=256)
    parser.add_argument('--output', type=Path, help='Save configuration and measurements as JSON')
    args = parser.parse_args()
    if not 2 <= args.iterations <= 512:
        parser.error('--iterations must be between 2 and 512')
    config = None
    digest = hashlib.sha256()
    for path in sorted((ROOT/'code').glob('*')):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    verilator_version = run(['verilator', '--version'], ROOT).stdout.strip()
    rows = []
    baselines = {}
    workloads = patterns(args.iterations)
    with tempfile.TemporaryDirectory(prefix='tournament-benchmarks-') as directory:
        work = Path(directory)
        obj = work/'obj'
        build = run(['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
                     '--top-module', 'tournament_benchmark_tb', '-I'+str(ROOT/'code'),
                     '-DMEM_DEPTH=4096', '--Mdir', str(obj),
                     str(ROOT/'verif/tournament_benchmark_tb.sv'),
                     *map(str, sorted((ROOT/'code').glob('*.sv')))], work)
        print('Build diagnostics: ' + (build.stderr.strip() or 'none'), flush=True)
        for mode, label in enumerate(MODES):
            for name, outcomes in workloads.items():
                words, expected = program_image(outcomes)
                (work/'program.hex').write_text(''.join(f'{x:08x}\n' for x in words))
                (work/'expected.hex').write_text(''.join(f'{x:08x}\n' for x in expected))
                result = run([str(obj/'Vtournament_benchmark_tb'),
                              '+MEM_PATH=program.hex', '+EXPECTED=expected.hex', f'+MODE={mode}',
                              f'+BRANCHES={2*len(outcomes)}',
                              f'+TAKEN={sum(outcomes)+len(outcomes)-1}',
                              f'+PATTERN_BRANCHES={len(outcomes)}'], work, timeout=30)
                match = re.search(r'^RESULT (.+)$', result.stdout, re.M)
                config_match = re.search(r'^CONFIG (.+)$', result.stdout, re.M)
                if not match or not config_match or 'TOURNAMENT BENCHMARK PASS' not in result.stdout:
                    raise SystemExit(result.stdout + result.stderr)
                actual_config = {key:int(value) for key,value in re.findall(r'(\w+)=(\d+)', config_match.group(1))}
                if config is None:
                    config = actual_config
                    print('Configuration: ' + ', '.join(f'{key}={value}' for key, value in config.items()), flush=True)
                elif config != actual_config:
                    raise SystemExit('Predictor configuration changed between runs')
                metrics = {key:int(value) for key,value in re.findall(r'(\w+)=(\d+)', match.group(1))}
                if mode == 0:
                    if (metrics['direction_misses'] != sum(outcomes)+len(outcomes)-1 or
                            metrics['pattern_misses'] != sum(outcomes)):
                        raise SystemExit('Disabled baseline did not behave as static not-taken')
                    baselines[name] = metrics['cycles']
                metrics.update(mode=label, workload=name, baseline_cycles=baselines[name])
                metrics['direction_accuracy_pct'] = 100*(1-metrics['direction_misses']/metrics['branches'])
                metrics['pattern_accuracy_pct'] = 100*(1-metrics['pattern_misses']/metrics['pattern_branches'])
                metrics['cycle_reduction_pct'] = 100*(1-metrics['cycles']/metrics['baseline_cycles'])
                rows.append(metrics)
                print(f"PASS {label} {name}: cycles={metrics['cycles']} branches={metrics['branches']} "
                      f"direction_misses={metrics['direction_misses']} recoveries={metrics['recoveries']} "
                      f"pattern_misses={metrics['pattern_misses']}/{metrics['pattern_branches']} "
                      f"accuracy={metrics['direction_accuracy_pct']:.2f}% "
                      f"cycle_reduction={metrics['cycle_reduction_pct']:.2f}%", flush=True)
    summaries = []
    baseline_cycles = sum(row['cycles'] for row in rows if row['mode'] == MODES[0])
    for label in MODES:
        selected = [row for row in rows if row['mode'] == label]
        summary = {'mode':label}
        for key in ('cycles', 'stalls', 'branches', 'direction_misses', 'recoveries',
                    'pattern_branches', 'pattern_misses'):
            summary[key] = sum(row[key] for row in selected)
        summary['direction_accuracy_pct'] = 100*(1-summary['direction_misses']/summary['branches'])
        summary['pattern_accuracy_pct'] = 100*(1-summary['pattern_misses']/summary['pattern_branches'])
        summary['cycle_reduction_pct'] = 100*(1-summary['cycles']/baseline_cycles)
        summaries.append(summary)
        print(f"TOTAL {label}: cycles={summary['cycles']} direction_accuracy={summary['direction_accuracy_pct']:.2f}% "
              f"cycle_reduction={summary['cycle_reduction_pct']:.2f}%", flush=True)
    report = {'iterations':args.iterations, 'configuration':config,
              'rtl_sha256':digest.hexdigest(), 'verilator_version':verilator_version,
              'simulation_memory_bytes':4096,
              'notes':['Synthetic workloads; each process starts from reset, including cold BTB state.',
                       'Each iteration executes one pattern branch and one loop branch.',
                       'Direction mistakes count the selected raw prediction before BTB-hit gating.',
                       'Recovery counts reflect effective next-PC predictions, including missing BTB targets.',
                       'Pattern-only statistics exclude the loop branch.',
                       'All modes retain and train every predictor; only the selected direction changes.',
                       'All modes use the same BTB, table sizes and 4096-byte simulated RAM.',
                       'No RTL is modified; these are simulated cycle comparisons, not area, power or clock-period results.'],
              'summary':summaries, 'results':rows}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        print(f'Saved {args.output}', flush=True)
    print(f'{len(rows)} integrated predictor benchmark runs passed', flush=True)


if __name__ == '__main__':
    main()
