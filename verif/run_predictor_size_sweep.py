#!/usr/bin/env python3
"""Vary gshare table size and history length independently on fixed workloads.

Table-size series: 64/128/256 entries with four history bits.
History-length series: two/four/eight bits with 256 entries.
The other predictor structures and forwarding are held fixed. Positive and
negative workloads remain separate; storage bits are not mapped cell area.
"""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from run_tournament_benchmarks import (
    MODES, ROOT, build_binary, counter_validation_cases, patterns,
    program_image, run, simulate,
)
from run_negative_branch_benchmark import (
    DEFAULT_SEED, PATTERN_BRANCHES, PATTERN_FIRST_PC, PATTERN_LAST_PC, UNROLL,
    fingerprint, outcomes_from_seed, program_image as negative_program_image,
)

CONFIGURATIONS = ((8, 8), (6, 4), (7, 4), (8, 4), (8, 2))
SUM_FIELDS = (
    'cycles', 'retired_instructions', 'stalls', 'stall_bubble_cycles',
    'flush_cycles', 'flush_bubble_cycles', 'fill_bubble_cycles', 'redirects',
    'branches', 'direction_misses', 'recoveries', 'pattern_branches',
    'pattern_misses',
)


def config_name(index_width, history_width):
    return f'pht{1 << index_width}-h{history_width}'


def image_hash(words):
    return hashlib.sha256(''.join(f'{word:08x}\n' for word in words).encode()).hexdigest()


def workloads():
    cases = []
    for name, outcomes in patterns(256).items():
        words, registers = program_image(outcomes)
        cases.append({
            'name': name, 'group': 'positive', 'words': words,
            'registers': registers, 'branches': 2 * len(outcomes),
            'taken': sum(outcomes) + len(outcomes) - 1,
            'pattern_branches': len(outcomes), 'pattern_taken': sum(outcomes),
            'retired': 6 + 5 * len(outcomes) + outcomes.count(False),
            'extra_args': (),
        })
    outcomes = outcomes_from_seed(DEFAULT_SEED)
    words, registers, retired = negative_program_image(outcomes)
    trips = PATTERN_BRANCHES // UNROLL
    cases.append({
        'name': 'biased-unpredictable-unrolled', 'group': 'negative',
        'words': words, 'registers': registers,
        'branches': PATTERN_BRANCHES + trips,
        'taken': sum(outcomes) + trips - 1,
        'pattern_branches': PATTERN_BRANCHES, 'pattern_taken': sum(outcomes),
        'retired': retired,
        'extra_args': (f'+PATTERN_FIRST={PATTERN_FIRST_PC:08x}',
                       f'+PATTERN_LAST={PATTERN_LAST_PC:08x}',
                       '+PATTERN_STRIDE=16'),
    })
    for case in cases:
        case['program_image_sha256'] = image_hash(case['words'])
    return cases


def expected_configuration(index_width, history_width):
    return {
        'gshare_index_width': index_width,
        'gshare_entries': 1 << index_width,
        'ghr_bits': history_width,
        'bimodal_entries': 256, 'btb_entries': 256, 'chooser_entries': 64,
        'gshare_state_bits': 2 * (1 << index_width) + history_width,
        'btb_tag_bits': 22, 'btb_state_bits': 256 * (1 + 22 + 32),
    }


def checked_simulate(binary, work, expected_config, *args, **kwargs):
    actual, metrics = simulate(binary, work, *args, **kwargs)
    if actual != expected_config:
        raise SystemExit(f'Configuration mismatch: expected {expected_config}, got {actual}')
    return metrics


def positive_summary(rows, mode):
    selected = [row for row in rows if row['mode'] == mode and row['workload_group'] == 'positive']
    baseline_cycles = sum(row['cycles'] for row in rows
                          if row['mode'] == MODES[0] and row['workload_group'] == 'positive')
    summary = {'mode': mode}
    for key in SUM_FIELDS:
        summary[key] = sum(row[key] for row in selected)
    summary['cpi'] = summary['cycles'] / summary['retired_instructions']
    summary['direction_accuracy_pct'] = 100 * (1 - summary['direction_misses'] / summary['branches'])
    summary['pattern_accuracy_pct'] = 100 * (1 - summary['pattern_misses'] / summary['pattern_branches'])
    summary['cycle_reduction_pct'] = 100 * (1 - summary['cycles'] / baseline_cycles)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Save configurations and all per-workload measurements as JSON')
    args = parser.parse_args()
    cases = workloads()  # Construct input bytes once, before any configuration/mode runs.
    configurations = []
    controls = {}
    simulation_count = counter_count = 0
    with tempfile.TemporaryDirectory(prefix='predictor-size-sweep-') as directory:
        root_work = Path(directory)
        for index_width, history_width in CONFIGURATIONS:
            name = config_name(index_width, history_width)
            expected_config = expected_configuration(index_width, history_width)
            print(f"SWEEP {name}: entries={expected_config['gshare_entries']} "
                  f"history_bits={history_width} gshare_state_bits={expected_config['gshare_state_bits']}",
                  flush=True)
            work = root_work/name
            work.mkdir()
            binary = build_binary(work, index_width, history_width)
            counter_checks = []
            for check_name, words, registers, branches, taken, expected in counter_validation_cases():
                metrics = checked_simulate(
                    binary, work, expected_config, words, registers, 0,
                    branches, taken, 0, expected['retired_instructions'])
                for key, value in expected.items():
                    if metrics[key] != value:
                        raise SystemExit(f'FAIL {name} counter check {check_name}: {key}={metrics[key]}, expected {value}')
                counter_checks.append({'case': check_name, 'expected': expected, 'measured': metrics})
                counter_count += 1
            print(f'PASS {name}: {len(counter_checks)} performance counter checks', flush=True)
            rows, baselines = [], {}
            for mode, label in enumerate(MODES):
                for case in cases:
                    metrics = checked_simulate(
                        binary, work, expected_config, case['words'], case['registers'],
                        mode, case['branches'], case['taken'], case['pattern_branches'],
                        case['retired'], extra_args=case['extra_args'])
                    if mode == 0:
                        if (metrics['direction_misses'] != case['taken'] or
                                metrics['pattern_misses'] != case['pattern_taken']):
                            raise SystemExit('Static NT control did not predict not-taken')
                        baselines[case['name']] = metrics.copy()
                    baseline = baselines[case['name']]
                    metrics.update(
                        mode=label, workload=case['name'], workload_group=case['group'],
                        program_image_sha256=case['program_image_sha256'],
                        baseline_cycles=baseline['cycles'],
                        loop_recoveries=metrics['recoveries']-metrics['pattern_recoveries'],
                        extra_cycles=metrics['cycles']-baseline['cycles'],
                        extra_recoveries=metrics['recoveries']-baseline['recoveries'],
                        extra_false_taken_recoveries=(metrics['false_taken_recoveries'] -
                                                     baseline['false_taken_recoveries']),
                        taken_recoveries_avoided=(baseline['false_not_taken_recoveries'] -
                                                 metrics['false_not_taken_recoveries']),
                    )
                    metrics['direction_accuracy_pct'] = 100 * (1 - metrics['direction_misses']/metrics['branches'])
                    metrics['pattern_accuracy_pct'] = 100 * (1 - metrics['pattern_misses']/metrics['pattern_branches'])
                    metrics['cycle_reduction_pct'] = 100 * (1 - metrics['cycles']/baseline['cycles'])
                    metrics['cycle_slowdown_pct'] = 100 * metrics['extra_cycles']/baseline['cycles']
                    if (metrics['stalls'] != baseline['stalls'] or
                            metrics['retired_instructions'] != case['retired'] or
                            metrics['extra_cycles'] != 2 * metrics['extra_recoveries']):
                        raise SystemExit('Instruction/stall/recovery accounting changed between modes')
                    # These modes never steer Fetch with gshare. Changing its size
                    # or history must leave every measured result identical.
                    if mode in (0, 1):
                        key = label, case['name']
                        if key in controls and metrics != controls[key]:
                            raise SystemExit(f'{label} control changed with gshare parameters: {name}, {case["name"]}')
                        controls.setdefault(key, metrics.copy())
                    rows.append(metrics)
                    simulation_count += 1
            summaries = [positive_summary(rows, mode) for mode in MODES]
            negative_rows = [row for row in rows if row['workload_group'] == 'negative']
            for summary, negative in zip(summaries, negative_rows, strict=True):
                if summary['retired_instructions'] != 8369:
                    raise SystemExit('Positive suite did not complete the expected instruction count')
                print(f"POSITIVE {name} {summary['mode']}: cycles={summary['cycles']} "
                      f"CPI={summary['cpi']:.4f} misses={summary['direction_misses']} "
                      f"flush_bubbles={summary['flush_bubble_cycles']} "
                      f"cycle_reduction={summary['cycle_reduction_pct']:.2f}%", flush=True)
                print(f"NEGATIVE {name} {negative['mode']}: cycles={negative['cycles']} "
                      f"CPI={negative['cpi']:.4f} recoveries={negative['recoveries']} "
                      f"cycle_slowdown={negative['cycle_slowdown_pct']:+.2f}%", flush=True)
            configurations.append({
                'name': name, 'configuration': expected_config,
                'counter_checks': counter_checks,
                'positive_summary': summaries,
                'negative_results': negative_rows,
                'results': rows,
            })
    by_name = {result['name']: result for result in configurations}
    series = {
        'table_size_with_four_history_bits': ['pht64-h4', 'pht128-h4', 'pht256-h4'],
        'history_length_with_256_entries': ['pht256-h2', 'pht256-h4', 'pht256-h8'],
    }
    print('CONTROL PASS: static-NT and bimodal measurements are identical across all gshare configurations.',
          flush=True)
    for series_name, names in series.items():
        print('SERIES ' + series_name, flush=True)
        for name in names:
            result = by_name[name]
            positive = result['positive_summary'][3]
            negative = result['negative_results'][3]
            print(f"  {name}: state_bits={result['configuration']['gshare_state_bits']} "
                  f"tournament_positive_CPI={positive['cpi']:.4f} "
                  f"tournament_negative_CPI={negative['cpi']:.4f} "
                  f"negative_cycle_change={negative['cycle_slowdown_pct']:+.2f}%", flush=True)
    report = {
        'measurement_schema_version': 2,
        'series': series,
        'configuration_count': len(configurations),
        'comparison_count': simulation_count,
        'counter_check_count': counter_count,
        'rtl_sha256': fingerprint(sorted(path for path in (ROOT/'code').glob('*') if path.is_file())),
        'benchmark_sha256': fingerprint([
            ROOT/'verif'/name for name in (
                'tournament_benchmark_tb.sv', 'run_tournament_benchmarks.py',
                'run_negative_branch_benchmark.py', 'run_forwarding_checks.py',
                'run_predictor_size_sweep.py')]),
        'verilator_version': run(['verilator', '--version'], ROOT).stdout.strip(),
        'simulation_memory_bytes': 4096,
        'workloads': [{
            'name': case['name'], 'group': case['group'],
            'program_image_sha256': case['program_image_sha256'],
            'branches': case['branches'], 'taken': case['taken'],
            'pattern_branches': case['pattern_branches'],
            'pattern_taken': case['pattern_taken'],
            'retired_instructions': case['retired'],
        } for case in cases],
        'notes': [
            'Only gshare index/history widths change. Bimodal/BTB entries stay at 256 and chooser entries at 64.',
            'The table-size series fixes history at four bits; the history-length series fixes table size at 256 entries.',
            'Short histories are zero-extended into the index XOR. Only 1 <= history width <= index width is supported; no folding is used.',
            'Inputs are generated once and replayed byte-for-byte in every configuration and prediction mode.',
            'Every process starts from reset, including cold predictor and BTB state.',
            'CPI includes real NOPs, final ECALL and three fill cycles. Squashed instructions and bubbles are excluded from the instruction count.',
            'Positive-suite CPI is total cycles / total instructions. The negative workload is reported separately.',
            'Gshare state bits = two bits per PHT entry plus GHR bits. Pipeline metadata, combinational logic and other predictors are excluded.',
            'Storage bits are not mapped area, power, or a clock-period measurement.',
            'Static NT and bimodal rows are checked for exact equality across all gshare configurations.',
            'Default 256-entry/eight-bit-history behavior is retained; this runner does not select a new hardware default.',
            'These synthetic results do not establish a universal best configuration or competition-suite performance.',
        ],
        'configurations': configurations,
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')
        print(f'Saved {args.output}', flush=True)
    print(f'{simulation_count} predictor comparisons and {counter_count} counter checks passed '
          f'across {len(configurations)} configurations', flush=True)


if __name__ == '__main__':
    main()
