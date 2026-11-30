#!/usr/bin/env python3
"""Compare static NT, bimodal, gshare and tournament on identical branch patterns.

Uses the integrated core's current table sizes and BTB. A testbench override
selects the direction for the first three modes; tournament uses native wiring.
All components remain present and train in every mode. CPI counts instructions
entering Writeback, including real NOPs and the terminal ECALL, and excludes
bubbles and squashed instructions. These are simulation measurements, not
hardware area, power or timing results.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from run_forwarding_checks import BASE, NOP, addi, beq, load, lui, store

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


def expected_registers(changes):
    expected = [0] * 32
    expected[2] = 0x01100000
    for index, value in changes.items():
        expected[index] = value
    return expected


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
    expected = expected_registers({
        3: 1, 5: BASE + DATA_OFFSET + 4 * count,
        7: sum(values), 8: values[-1],
    })
    return words, expected


def counter_validation_cases():
    # Independent hand-counted instruction traces. The taken-branch cases must
    # squash an early ECALL, and the load cases distinguish stall and WM behavior.
    cases = [
        ('straight-line-with-nop',
         [addi(5, 0, 7), NOP, addi(6, 5, 2), addi(3, 0, 1), 0x73],
         {3: 1, 5: 7, 6: 9}, 5, 0, 0, 0),
        ('load-use',
         [lui(5, BASE), load(6, 5, DATA_OFFSET), addi(7, 6, 1),
          addi(3, 0, 1), 0x73],
         {3: 1, 5: BASE, 6: 21, 7: 22}, 5, 1, 0, 0),
        ('load-store-wm',
         [lui(5, BASE), load(6, 5, DATA_OFFSET),
          store(5, 6, DATA_OFFSET + 4), load(7, 5, DATA_OFFSET + 4),
          addi(3, 0, 1), 0x73],
         {3: 1, 5: BASE, 6: 21, 7: 21}, 6, 0, 0, 0),
        ('taken-branch-wrong-path-ecall',
         [addi(5, 0, 7), beq(0, 0, 12), 0x73, addi(7, 0, 99),
          addi(3, 0, 1), 0x73],
         {3: 1, 5: 7}, 4, 0, 1, 1),
        ('load-branch-stall-and-flush',
         [lui(5, BASE), load(6, 5, DATA_OFFSET), beq(6, 6, 12),
          0x73, addi(7, 0, 99), addi(3, 0, 1), 0x73],
         {3: 1, 5: BASE, 6: 21}, 5, 1, 1, 1),
    ]
    for name, program, changes, retired, stalls, branches, taken in cases:
        words = [NOP] * 1000
        words[:len(program)] = program
        words[DATA_OFFSET // 4] = 21
        expected_metrics = {
            'retired_instructions': retired,
            'cycles': retired + 3 + stalls + 2 * taken,
            'stalls': stalls,
            'stall_bubble_cycles': stalls,
            'redirects': taken,
            'flush_cycles': taken,
            'flush_bubble_cycles': 2 * taken,
            'fill_bubble_cycles': 3,
        }
        yield (name, words, expected_registers(changes), branches, taken,
               expected_metrics)


def simulate(binary, work, words, expected, mode, branches, taken,
             pattern_branches, retired, extra_args=()):
    (work/'program.hex').write_text(''.join(f'{x:08x}\n' for x in words))
    (work/'expected.hex').write_text(''.join(f'{x:08x}\n' for x in expected))
    result = run([str(binary), '+MEM_PATH=program.hex', '+EXPECTED=expected.hex',
                  f'+MODE={mode}', f'+BRANCHES={branches}', f'+TAKEN={taken}',
                  f'+PATTERN_BRANCHES={pattern_branches}', f'+RETIRED={retired}',
                  *extra_args],
                 work, timeout=30)
    match = re.search(r'^RESULT (.+)$', result.stdout, re.M)
    config_match = re.search(r'^CONFIG (.+)$', result.stdout, re.M)
    if not match or not config_match or 'TOURNAMENT BENCHMARK PASS' not in result.stdout:
        raise SystemExit(result.stdout + result.stderr)
    actual_config = {key: int(value) for key, value in
                     re.findall(r'(\w+)=(\d+)', config_match.group(1))}
    metrics = {key: int(value) for key, value in
               re.findall(r'(\w+)=(\d+)', match.group(1))}
    metrics['cpi'] = metrics['cycles'] / metrics['retired_instructions']
    return actual_config, metrics


def build_binary(work, gshare_index_width=None, gshare_history_width=None, btb_entries=None):
    obj = work/'obj'
    parameters = []
    if gshare_index_width is not None:
        parameters.append(f'-GGSHARE_INDEX_WIDTH={gshare_index_width}')
    if gshare_history_width is not None:
        parameters.append(f'-GGSHARE_HISTORY_WIDTH={gshare_history_width}')
    if btb_entries is not None:
        parameters.append(f'-GBTB_ENTRIES={btb_entries}')
    build = run(['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
                 '--top-module', 'tournament_benchmark_tb', '-I'+str(ROOT/'code'),
                 '-DMEM_DEPTH=4096', '--Mdir', str(obj), *parameters,
                 str(ROOT/'verif/tournament_benchmark_tb.sv'),
                 *map(str, sorted((ROOT/'code').glob('*.sv')))], work)
    print('Build diagnostics: ' + (build.stderr.strip() or 'none'), flush=True)
    return obj/'Vtournament_benchmark_tb'


def check_configuration(actual, expected):
    if expected is None:
        print('Configuration: ' + ', '.join(
            f'{key}={value}' for key, value in actual.items()), flush=True)
    elif actual != expected:
        raise SystemExit('Predictor configuration changed between runs')
    return actual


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
    benchmark_digest = hashlib.sha256()
    for name in ('tournament_benchmark_tb.sv', 'run_tournament_benchmarks.py',
                 'run_forwarding_checks.py'):
        benchmark_digest.update(name.encode())
        benchmark_digest.update((ROOT/'verif'/name).read_bytes())
    verilator_version = run(['verilator', '--version'], ROOT).stdout.strip()
    rows = []
    counter_checks = []
    baselines = {}
    workloads = patterns(args.iterations)
    with tempfile.TemporaryDirectory(prefix='tournament-benchmarks-') as directory:
        work = Path(directory)
        binary = build_binary(work)
        for name, words, expected, branches, taken, expected_metrics in counter_validation_cases():
            actual_config, metrics = simulate(
                binary, work, words, expected, 0, branches, taken, 0,
                expected_metrics['retired_instructions'])
            config = check_configuration(actual_config, config)
            for key, value in expected_metrics.items():
                if metrics[key] != value:
                    raise SystemExit(f'FAIL counter check {name}: {key}={metrics[key]}, expected {value}')
            counter_checks.append({
                'case': name, 'mode': MODES[0],
                'expected': expected_metrics, 'measured': metrics,
            })
            print(f"PASS counter-check {name}: retired={metrics['retired_instructions']} "
                  f"cycles={metrics['cycles']} stalls={metrics['stalls']} "
                  f"flush_cycles={metrics['flush_cycles']} "
                  f"flush_bubbles={metrics['flush_bubble_cycles']}", flush=True)
        print(f'{len(counter_checks)} performance counter checks passed', flush=True)
        for mode, label in enumerate(MODES):
            for name, outcomes in workloads.items():
                words, expected = program_image(outcomes)
                # Four setup instructions, five per iteration, one extra ADDI
                # for each not-taken pattern branch, and the final ADDI/ECALL.
                expected_retired = 6 + 5 * len(outcomes) + outcomes.count(False)
                actual_config, metrics = simulate(
                    binary, work, words, expected, mode, 2 * len(outcomes),
                    sum(outcomes) + len(outcomes) - 1, len(outcomes),
                    expected_retired)
                config = check_configuration(actual_config, config)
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
                print(f"PASS {label} {name}: cycles={metrics['cycles']} "
                      f"retired={metrics['retired_instructions']} CPI={metrics['cpi']:.4f} "
                      f"stalls={metrics['stalls']} flush_cycles={metrics['flush_cycles']} "
                      f"flush_bubbles={metrics['flush_bubble_cycles']} branches={metrics['branches']} "
                      f"direction_misses={metrics['direction_misses']} recoveries={metrics['recoveries']} "
                      f"pattern_misses={metrics['pattern_misses']}/{metrics['pattern_branches']} "
                      f"accuracy={metrics['direction_accuracy_pct']:.2f}% "
                      f"cycle_reduction={metrics['cycle_reduction_pct']:.2f}%", flush=True)
    summaries = []
    baseline_cycles = sum(row['cycles'] for row in rows if row['mode'] == MODES[0])
    baseline_retired = sum(row['retired_instructions'] for row in rows if row['mode'] == MODES[0])
    for label in MODES:
        selected = [row for row in rows if row['mode'] == label]
        summary = {'mode': label}
        for key in ('cycles', 'retired_instructions', 'stalls', 'stall_bubble_cycles',
                    'flush_cycles', 'flush_bubble_cycles', 'fill_bubble_cycles',
                    'redirects', 'branches', 'direction_misses', 'recoveries',
                    'pattern_branches', 'pattern_misses'):
            summary[key] = sum(row[key] for row in selected)
        if summary['retired_instructions'] != baseline_retired:
            raise SystemExit('Modes did not complete the same instruction count')
        # Ratio of summed cycles/instructions, not an unweighted average of CPIs.
        summary['cpi'] = summary['cycles'] / summary['retired_instructions']
        summary['direction_accuracy_pct'] = 100*(1-summary['direction_misses']/summary['branches'])
        summary['pattern_accuracy_pct'] = 100*(1-summary['pattern_misses']/summary['pattern_branches'])
        summary['cycle_reduction_pct'] = 100*(1-summary['cycles']/baseline_cycles)
        summaries.append(summary)
        print(f"TOTAL {label}: cycles={summary['cycles']} "
              f"retired={summary['retired_instructions']} CPI={summary['cpi']:.4f} "
              f"stalls={summary['stalls']} flush_cycles={summary['flush_cycles']} "
              f"flush_bubbles={summary['flush_bubble_cycles']} "
              f"direction_accuracy={summary['direction_accuracy_pct']:.2f}% "
              f"cycle_reduction={summary['cycle_reduction_pct']:.2f}%", flush=True)
    report = {'measurement_schema_version': 2,
              'iterations': args.iterations, 'configuration': config,
              'rtl_sha256': digest.hexdigest(),
              'benchmark_sha256': benchmark_digest.hexdigest(),
              'verilator_version': verilator_version,
              'simulation_memory_bytes': 4096,
              'notes': [
                  'Synthetic workloads; each process starts from reset, including cold BTB state.',
                  'Each iteration executes one pattern branch and one loop branch.',
                  'CPI = cycles / valid instructions entering Writeback, including NOPs and terminal ECALL.',
                  'Cycle counting starts at the first rising edge after reset and ends when ECALL enters Writeback.',
                  'CPI includes three pipeline-fill cycles per run. Bubbles and squashed instructions are excluded from the instruction count.',
                  'Stalls and flush_cycles count cycles with the corresponding control signal asserted.',
                  'Stall/flush bubble cycles count lost Writeback instruction slots, distinguished from pipeline fill.',
                  'For these programs: cycles = retired_instructions + fill_bubble_cycles + stall_bubble_cycles + flush_bubble_cycles.',
                  'Each recovery creates two flush bubbles. All generated programs have NOPs after the final ECALL.',
                  'Aggregate CPI is total cycles / total retired instructions, not the arithmetic mean of per-run CPI.',
                  'Five hand-counted checks validate NOP counting, load stalls, zero-stall WM forwarding, and wrong-path ECALL squashing.',
                  'Direction mistakes count the selected raw prediction before BTB-hit gating.',
                  'Recovery counts reflect effective next-PC predictions, including missing BTB targets.',
                  'Pattern-only statistics exclude the loop branch.',
                  'All modes retain and train every predictor; only the selected direction changes.',
                  'All modes use the same BTB, table sizes and 4096-byte simulated RAM.',
                  'No RTL is modified; these are simulated cycle comparisons, not area, power or clock-period results.',
              ],
              'counter_checks': counter_checks,
              'summary': summaries, 'results': rows}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        print(f'Saved {args.output}', flush=True)
    print(f'{len(rows)} integrated predictor benchmark runs passed', flush=True)


if __name__ == '__main__':
    main()
