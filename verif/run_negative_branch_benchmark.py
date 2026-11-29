#!/usr/bin/env python3
"""Replay one fixed branch-prediction stress program in all four prediction modes.

A biased, unpredictable input is spread over 64 unrolled branch sites to reduce
the benefit from an easily predicted loop branch. This is a deliberately
constructed negative case, not a representative workload or a proven global
worst case. Every mode executes identical program bytes and input data.
"""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from run_tournament_benchmarks import (
    BASE, DATA_OFFSET, MODES, NOP, ROOT, addi, beq, build_binary,
    check_configuration, expected_registers, load, lui, run, simulate,
)

PATTERN_BRANCHES = 512
UNROLL = 64
DEFAULT_SEED = 0x4201beef
PATTERN_FIRST_PC = BASE + 24
PATTERN_LAST_PC = PATTERN_FIRST_PC + 16 * (UNROLL - 1)


def outcomes_from_seed(seed):
    # Fixed xorshift32, with nominal taken probability 3/8. No predictor feedback
    # is used to generate or change the input between modes.
    state = seed
    outcomes = []
    for _ in range(PATTERN_BRANCHES):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        state &= 0xffffffff
        outcomes.append((state & 7) < 3)
    return outcomes


def program_image(outcomes):
    if len(outcomes) != PATTERN_BRANCHES:
        raise ValueError(f'Expected {PATTERN_BRANCHES} branch outcomes')
    trips = PATTERN_BRANCHES // UNROLL
    program = [lui(5, BASE), addi(5, 5, DATA_OFFSET),
               addi(6, 0, trips), addi(7, 0, 0)]
    loop_pc = BASE + 4 * len(program)
    for _ in range(UNROLL):
        program.extend([load(8, 5), addi(5, 5, 4),
                        beq(8, 0, 8), addi(7, 7, 1)])
    program.append(addi(6, 6, -1))
    loop_branch_pc = BASE + 4 * len(program)
    program.append(beq(6, 0, loop_pc - loop_branch_pc) | (1 << 12))
    program.extend([addi(3, 0, 1), 0x73])
    if 4 * len(program) > DATA_OFFSET:
        raise ValueError('Code overlaps the input array')
    words = [NOP] * 1000
    words[:len(program)] = program
    values = [0 if taken else 1 for taken in outcomes]
    start = DATA_OFFSET // 4
    words[start:start + len(values)] = values
    expected = expected_registers({
        3: 1, 5: BASE + DATA_OFFSET + 4 * len(values),
        7: sum(values), 8: values[-1],
    })
    # Four setup instructions, three per pattern branch, one additional ADDI
    # for each not-taken pattern branch, two loop instructions per trip, and
    # the final ADDI/ECALL. All prediction modes must retire this same trace.
    retired = 6 + 3 * PATTERN_BRANCHES + sum(values) + 2 * trips
    return words, expected, retired


def fingerprint(paths):
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=lambda value: int(value, 0), default=DEFAULT_SEED)
    parser.add_argument('--output', type=Path, help='Save input identity and all measurements as JSON')
    parser.add_argument('--require-slowdown', action='store_true',
                        help='Require tournament to take more cycles than static NT')
    args = parser.parse_args()
    if not 0 <= args.seed <= 0xffffffff:
        parser.error('--seed must be an unsigned 32-bit integer')

    outcomes = outcomes_from_seed(args.seed)
    words, expected, retired = program_image(outcomes)
    trips = PATTERN_BRANCHES // UNROLL
    image_bytes = ''.join(f'{word:08x}\n' for word in words).encode()
    config, baseline = None, None
    rows = []
    print(f'Workload: biased-unpredictable-unrolled seed={args.seed:#010x} '
          f'pattern_branches={PATTERN_BRANCHES} static_pattern_sites={UNROLL} '
          f'loop_branches={trips} pattern_taken={sum(outcomes)}', flush=True)
    with tempfile.TemporaryDirectory(prefix='negative-branch-benchmark-') as directory:
        work = Path(directory)
        binary = build_binary(work)
        for mode, label in enumerate(MODES):
            actual_config, metrics = simulate(
                binary, work, words, expected, mode, PATTERN_BRANCHES + trips,
                sum(outcomes) + trips - 1, PATTERN_BRANCHES, retired,
                extra_args=(f'+PATTERN_FIRST={PATTERN_FIRST_PC:08x}',
                            f'+PATTERN_LAST={PATTERN_LAST_PC:08x}',
                            '+PATTERN_STRIDE=16'))
            config = check_configuration(actual_config, config)
            if metrics['stalls'] != 0:
                raise SystemExit('Unexpected data-hazard stall in the stress program')
            if mode == 0:
                if (metrics['direction_misses'] != sum(outcomes) + trips - 1 or
                        metrics['pattern_misses'] != sum(outcomes) or
                        metrics['false_taken_recoveries'] != 0 or
                        metrics['pattern_recoveries'] != sum(outcomes)):
                    raise SystemExit('Disabled baseline did not behave as static not-taken')
                baseline = metrics.copy()
            metrics.update(
                mode=label,
                loop_recoveries=metrics['recoveries'] - metrics['pattern_recoveries'],
                extra_cycles=metrics['cycles'] - baseline['cycles'],
                extra_recoveries=metrics['recoveries'] - baseline['recoveries'],
                extra_false_taken_recoveries=(metrics['false_taken_recoveries'] -
                                             baseline['false_taken_recoveries']),
                taken_recoveries_avoided=(baseline['false_not_taken_recoveries'] -
                                         metrics['false_not_taken_recoveries']),
            )
            if (metrics['extra_cycles'] != 2 * metrics['extra_recoveries'] or
                    metrics['extra_recoveries'] !=
                    metrics['extra_false_taken_recoveries'] - metrics['taken_recoveries_avoided']):
                raise SystemExit('Extra-cycle/recovery-cause accounting disagrees')
            metrics['cycle_slowdown_pct'] = 100 * metrics['extra_cycles'] / baseline['cycles']
            metrics['direction_accuracy_pct'] = 100 * (1 - metrics['direction_misses'] / metrics['branches'])
            metrics['pattern_accuracy_pct'] = 100 * (1 - metrics['pattern_misses'] / metrics['pattern_branches'])
            rows.append(metrics)
            print(f"PASS {label}: cycles={metrics['cycles']} "
                  f"retired={metrics['retired_instructions']} CPI={metrics['cpi']:.4f} "
                  f"stalls={metrics['stalls']} branches={metrics['branches']} "
                  f"direction_misses={metrics['direction_misses']} recoveries={metrics['recoveries']} "
                  f"false_taken_recoveries={metrics['false_taken_recoveries']} "
                  f"false_not_taken_recoveries={metrics['false_not_taken_recoveries']} "
                  f"pattern_recoveries={metrics['pattern_recoveries']} "
                  f"loop_recoveries={metrics['loop_recoveries']} "
                  f"flush_bubbles={metrics['flush_bubble_cycles']} "
                  f"cycle_slowdown={metrics['cycle_slowdown_pct']:+.2f}%", flush=True)

    tournament = rows[3]
    negative_demonstrated = tournament['extra_cycles'] > 0
    report = {
        'measurement_schema_version': 2,
        'workload': {
            'name': 'biased-unpredictable-unrolled',
            'seed': args.seed,
            'generator': 'xorshift32 shifts 13,17,5; taken when low three bits < 3',
            'nominal_taken_probability': 3 / 8,
            'pattern_branches': PATTERN_BRANCHES,
            'static_pattern_sites': UNROLL,
            'loop_branches': trips,
            'pattern_taken': sum(outcomes),
            'retired_instructions': retired,
            'pattern_first_pc': PATTERN_FIRST_PC,
            'pattern_last_pc': PATTERN_LAST_PC,
            'pattern_pc_stride': 16,
            'outcome_bits': ''.join('1' if taken else '0' for taken in outcomes),
            'program_image_sha256': hashlib.sha256(image_bytes).hexdigest(),
        },
        'configuration': config,
        'rtl_sha256': fingerprint(sorted(path for path in (ROOT/'code').glob('*') if path.is_file())),
        'benchmark_sha256': fingerprint([
            ROOT/'verif'/name for name in (
                'tournament_benchmark_tb.sv', 'run_tournament_benchmarks.py',
                'run_forwarding_checks.py', 'run_negative_branch_benchmark.py')]),
        'verilator_version': run(['verilator', '--version'], ROOT).stdout.strip(),
        'simulation_memory_bytes': 4096,
        'negative_demonstrated': negative_demonstrated,
        'notes': [
            'Deliberately constructed stress case; not representative or a proven absolute worst case.',
            'The seed is fixed before all four runs. No predictor feedback or per-mode input changes are used.',
            'Unrolling reduces predictable loop branches from one per pattern branch to one per 64 pattern branches.',
            'The default seed is the same seed used for the existing deterministic-random benchmark.',
            'Outcome bit 1 means taken; the corresponding BEQ input word is zero.',
            'Every mode starts from reset and executes the same program bytes and data with the same fully forwarded core and BTB.',
            'Pattern statistics cover all 64 static sites and exclude the loop branch.',
            'CPI includes real NOPs, terminal ECALL and three fill cycles; squashed instructions and bubbles are excluded from the instruction count.',
            'All modes check all 32 registers, instruction/branch counts, pipeline tracking, and cycle accounting.',
            'False-taken/not-taken recoveries use the effective BTB-gated prediction, rather than raw direction alone.',
            'Each recovery loses two instruction slots. Extra cycles are checked against changes in recovery causes.',
            'Positive cycle_slowdown_pct means worse than static NT; negative means an improvement.',
            'These are simulation results; the hardware memory default, technology mapping and timing are unaffected.',
        ],
        'results': rows,
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')
        print(f'Saved {args.output}', flush=True)
    print('4 negative-branch benchmark runs passed (architectural and counter checks)', flush=True)
    print(f"Tournament cycle change versus static-NT: {tournament['cycle_slowdown_pct']:+.2f}%; "
          f"negative case {'DEMONSTRATED' if negative_demonstrated else 'NOT DEMONSTRATED'}",
          flush=True)
    if args.require_slowdown and not negative_demonstrated:
        raise SystemExit('Required slowdown was not demonstrated; do not report this run as a negative case.')


if __name__ == '__main__':
    main()
