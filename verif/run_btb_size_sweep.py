#!/usr/bin/env python3
"""Compare direct-mapped BTB capacities while holding direction predictors fixed.

Replay six positive programs, the existing negative program, and four branch-pair
layouts at each BTB size. Layouts are identical across sizes and modes. A pair
collides exactly when its separation in words is a multiple of BTB entries.
"""
import argparse
import json
from pathlib import Path
import tempfile

from run_tournament_benchmarks import (
    BASE, MODES, NOP, ROOT, addi, beq, build_binary, counter_validation_cases,
    expected_registers, run, simulate,
)
from run_predictor_size_sweep import (
    SUM_FIELDS, expected_configuration, image_hash, positive_summary, workloads,
)
from run_negative_branch_benchmark import fingerprint

BTB_SIZES = (64, 128, 256)
PAIR_STRIDES = (64, 256, 512, 1024)
PAIR_ITERATIONS = 128
# Static NT never redirects Fetch with the BTB. BTB misses/replacements can
# change with capacity, but its executed program, CPI and recovery counts cannot.
STATIC_FIELDS = (*SUM_FIELDS, 'taken', 'cpi', 'effective_misses',
                 'false_taken_recoveries', 'false_not_taken_recoveries',
                 'direction_not_taken_recoveries', 'target_miss_recoveries')


def capacity_workloads():
    cases = []
    for stride in PAIR_STRIDES:
        first = 32
        second = first + stride
        words = [NOP] * 1000
        words[:4] = [addi(5, 0, PAIR_ITERATIONS), addi(6, 0, 0),
                     addi(7, 0, 0), beq(0, 0, first - 12)]
        words[first//4:first//4+2] = [addi(6, 6, 1), beq(0, 0, stride - 4)]
        words[second//4:second//4+7] = [
            addi(7, 7, 1), beq(0, 0, 8), addi(10, 0, 99),
            addi(5, 5, -1), beq(5, 0, first - (second + 16)) | (1 << 12),
            addi(3, 0, 1), 0x73,
        ]
        cases.append({
            'name': f'branch-pair-stride-{stride}', 'group': 'capacity',
            'words': words,
            'registers': expected_registers({3: 1, 6: PAIR_ITERATIONS, 7: PAIR_ITERATIONS}),
            'branches': 3 * PAIR_ITERATIONS + 1, 'taken': 3 * PAIR_ITERATIONS,
            'pattern_branches': 2 * PAIR_ITERATIONS,
            'pattern_taken': 2 * PAIR_ITERATIONS,
            'retired': 6 * PAIR_ITERATIONS + 6,
            'stride_bytes': stride,
            'extra_args': (f'+PATTERN_FIRST={BASE+first+4:08x}',
                           f'+PATTERN_LAST={BASE+second+4:08x}',
                           f'+PATTERN_STRIDE={stride}'),
            'program_image_sha256': image_hash(words),
        })
    return cases


def configuration(entries):
    result = expected_configuration(8, 8)
    tag_bits = 32 - (entries.bit_length() - 1) - 2
    result.update(btb_entries=entries, btb_tag_bits=tag_bits,
                  btb_state_bits=entries * (1 + tag_bits + 32))
    return result


def checked_simulate(binary, work, expected_config, *args, **kwargs):
    actual, metrics = simulate(binary, work, *args, **kwargs)
    if actual != expected_config:
        raise SystemExit(f'BTB configuration mismatch: expected {expected_config}, got {actual}')
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Save all measurements, inputs and controls as JSON')
    args = parser.parse_args()
    cases = workloads() + capacity_workloads()
    configurations, static_controls, layout_controls = [], {}, {}
    comparisons = counter_count = 0
    with tempfile.TemporaryDirectory(prefix='btb-size-sweep-') as directory:
        for entries in BTB_SIZES:
            expected_config = configuration(entries)
            print(f"BTB {entries}: tag_bits={expected_config['btb_tag_bits']} "
                  f"state_bits={expected_config['btb_state_bits']} policy=direct-mapped-overwrite",
                  flush=True)
            work = Path(directory)/f'btb{entries}'
            work.mkdir()
            binary = build_binary(work, 8, 8, entries)
            counter_checks = []
            for name, words, registers, branches, taken, expected in counter_validation_cases():
                metrics = checked_simulate(binary, work, expected_config, words, registers,
                                           0, branches, taken, 0, expected['retired_instructions'])
                for key, value in expected.items():
                    if metrics[key] != value:
                        raise SystemExit(f'Counter check {name}: {key}={metrics[key]}, expected {value}')
                counter_checks.append({'case': name, 'expected': expected, 'measured': metrics})
                counter_count += 1
            print(f'PASS BTB {entries}: {len(counter_checks)} counter checks', flush=True)
            rows, baselines, replacements = [], {}, {}
            for mode, label in enumerate(MODES):
                for case in cases:
                    metrics = checked_simulate(
                        binary, work, expected_config, case['words'], case['registers'],
                        mode, case['branches'], case['taken'], case['pattern_branches'],
                        case['retired'], extra_args=case['extra_args'])
                    if mode == 0:
                        if (metrics['direction_misses'] != case['taken'] or
                                metrics['pattern_misses'] != case['pattern_taken']):
                            raise SystemExit('Static NT did not predict not-taken')
                        baselines[case['name']] = metrics.copy()
                        signature = {key: metrics[key] for key in STATIC_FIELDS}
                        if case['name'] in static_controls and signature != static_controls[case['name']]:
                            raise SystemExit('Static NT performance changed with BTB size')
                        static_controls.setdefault(case['name'], signature)
                    baseline = baselines[case['name']]
                    if (metrics['retired_instructions'] != case['retired'] or
                            metrics['stalls'] != baseline['stalls'] or
                            metrics['cycles'] - baseline['cycles'] !=
                            2 * (metrics['recoveries'] - baseline['recoveries'])):
                        raise SystemExit('Instruction/stall/recovery accounting changed between modes')
                    replacements.setdefault(case['name'], metrics['btb_replacements'])
                    if metrics['btb_replacements'] != replacements[case['name']]:
                        raise SystemExit('BTB replacement sequence changed between prediction modes')
                    if case['group'] == 'capacity':
                        collide = (case['stride_bytes']//4) % entries == 0
                        expected = {
                            'btb_replacements': 2 * PAIR_ITERATIONS - 1 if collide else 0,
                            'btb_empty_misses': 3 if collide else 4,
                            'btb_conflict_misses': 2 * PAIR_ITERATIONS - 1 if collide else 0,
                        }
                        for key, value in expected.items():
                            if metrics[key] != value:
                                raise SystemExit(f'Layout oracle {entries} {label} {case["name"]}: '
                                                 f'{key}={metrics[key]}, expected {value}')
                        key = case['name'], label, collide
                        if key in layout_controls and metrics != layout_controls[key]:
                            raise SystemExit('Same collision geometry produced different measurements')
                        layout_controls.setdefault(key, metrics.copy())
                    metrics.update(
                        mode=label, workload=case['name'], workload_group=case['group'],
                        program_image_sha256=case['program_image_sha256'],
                        baseline_cycles=baseline['cycles'],
                        extra_cycles=metrics['cycles']-baseline['cycles'],
                        extra_recoveries=metrics['recoveries']-baseline['recoveries'],
                    )
                    metrics['direction_accuracy_pct'] = 100 * (1 - metrics['direction_misses']/metrics['branches'])
                    metrics['pattern_accuracy_pct'] = 100 * (1 - metrics['pattern_misses']/metrics['pattern_branches'])
                    metrics['cycle_reduction_pct'] = 100 * (1 - metrics['cycles']/baseline['cycles'])
                    metrics['cycle_slowdown_pct'] = 100 * metrics['extra_cycles']/baseline['cycles']
                    rows.append(metrics)
                    comparisons += 1
            summaries = [positive_summary(rows, mode) for mode in MODES]
            negative = [row for row in rows if row['workload_group'] == 'negative']
            capacity = [row for row in rows if row['workload_group'] == 'capacity']
            for summary, stress in zip(summaries, negative, strict=True):
                if summary['retired_instructions'] != 8369:
                    raise SystemExit('Positive suite instruction count changed')
                print(f"POSITIVE BTB {entries} {summary['mode']}: cycles={summary['cycles']} "
                      f"CPI={summary['cpi']:.4f} flush_bubbles={summary['flush_bubble_cycles']} "
                      f"cycle_reduction={summary['cycle_reduction_pct']:.2f}%", flush=True)
                print(f"NEGATIVE BTB {entries} {stress['mode']}: cycles={stress['cycles']} "
                      f"CPI={stress['cpi']:.4f} cycle_slowdown={stress['cycle_slowdown_pct']:+.2f}%",
                      flush=True)
            for row in capacity:
                if row['mode'] == 'tournament':
                    print(f"LAYOUT BTB {entries} {row['workload']}: cycles={row['cycles']} "
                          f"CPI={row['cpi']:.4f} replacements={row['btb_replacements']} "
                          f"target_conflict_recoveries={row['target_conflict_recoveries']} "
                          f"flush_bubbles={row['flush_bubble_cycles']}", flush=True)
            configurations.append({
                'configuration': expected_config, 'counter_checks': counter_checks,
                'positive_summary': summaries, 'negative_results': negative,
                'capacity_results': capacity, 'results': rows,
            })
    report = {
        'measurement_schema_version': 3,
        'configuration_count': len(configurations), 'comparison_count': comparisons,
        'counter_check_count': counter_count,
        'replacement_policy': 'direct-mapped: overwrite the indexed entry on a resolved taken conditional branch',
        'fixed_direction_predictors': {key: value for key, value in expected_configuration(8, 8).items()
                                       if not key.startswith('btb_')},
        'simulation_memory_bytes': 4096,
        'verilator_version': run(['verilator', '--version'], ROOT).stdout.strip(),
        'rtl_sha256': fingerprint(sorted(path for path in (ROOT/'code').glob('*') if path.is_file())),
        'benchmark_sha256': fingerprint([ROOT/'verif'/name for name in (
            'tournament_benchmark_tb.sv', 'run_tournament_benchmarks.py',
            'run_predictor_size_sweep.py', 'run_negative_branch_benchmark.py',
            'run_forwarding_checks.py', 'run_btb_size_sweep.py')]),
        'workloads': [{
            'name': case['name'], 'group': case['group'],
            'program_image_sha256': case['program_image_sha256'],
            'branches': case['branches'], 'taken': case['taken'],
            'pattern_branches': case['pattern_branches'],
            'pattern_taken': case['pattern_taken'], 'retired_instructions': case['retired'],
            **({'stride_bytes': case['stride_bytes'], 'iterations': PAIR_ITERATIONS}
               if case['group'] == 'capacity' else {}),
        } for case in cases],
        'notes': [
            'Only BTB capacity changes: 64/128/256 entries. Gshare stays PHT256/H8, bimodal256, chooser64; MX/WX/WM forwarding stays enabled.',
            'Inputs are generated once and replayed identically across sizes and modes; each process starts from reset.',
            'Direct mapping has only one candidate entry per index, so an update replaces that entry; there is no LRU victim selection.',
            'BTB state = entries * (one valid bit + tag bits + 32 target bits). This excludes pipeline metadata and logic and is not mapped area.',
            'The reference model stores full aligned PCs and targets and checks every Fetch lookup and taken-branch update.',
            'BTB miss counts include all resolved conditional branches, regardless of direction or whether the miss caused a recovery.',
            'An empty miss has an invalid slot at lookup; a conflict miss has a valid slot containing another PC. These labels do not implement a fully associative capacity-miss classification.',
            'A target-miss recovery requires actual taken, raw direction predicted taken and a BTB miss; direction-not-taken recoveries are counted separately.',
            'For each pair layout, hand-counted empty/conflict misses and replacements are verified against the address geometry in all four modes.',
            'Static NT performance is checked across sizes; replacement counts are checked across prediction modes.',
            'Six positive programs, the existing negative program and four layout stress programs are reported separately.',
            'No default is selected by this runner. Synthetic collision results do not establish competition performance, area or timing.',
        ],
        'configurations': configurations,
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')
        print(f'Saved {args.output}', flush=True)
    print('CONTROL PASS: static NT performance is size-independent; replacement counts and layout geometry agree.', flush=True)
    print(f'{comparisons} BTB comparisons and {counter_count} counter checks passed '
          f'across {len(configurations)} capacities', flush=True)


if __name__ == '__main__':
    main()
