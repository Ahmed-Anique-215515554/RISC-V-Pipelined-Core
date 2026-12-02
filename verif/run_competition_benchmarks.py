#!/usr/bin/env python3
"""Validate supplied competition binaries and compare four prediction modes.

This is a reproducible local performance evaluation, not the unpublished
DOMjudge Perf scoring formula. The original archive bytes are preserved.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile

from rv32i_reference import BASE, MEMORY_BYTES, execute, verify_elf_image
from run_tournament_benchmarks import MODES, NOP, addi, beq, load, lui, run, store
from run_negative_branch_benchmark import fingerprint

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT/'verif/tests/competition'
PROGRAMS = ('BubbleSort', 'CheckVowel', 'Fibonacci', 'SimpleAdd', 'SimpleIf',
            'SumArray', 'Swap', 'SwapShift', 'fact-short', 'gcd')
RETURN = 0x00008067


def reference_self_checks():
    paths = sorted((ROOT/'verif/tests/insn-bmarks').glob('*.x'))
    if len(paths) != 38:
        raise ValueError('Expected the existing 38 ISA self-check images')
    for path in paths:
        image = b''.join(int(word, 16).to_bytes(4, 'little') for word in path.read_text().split())
        result = execute(image, termination='ecall')
        if result.registers[3] != 1:
            raise ValueError('Reference failed the ISA self-check '+path.stem)
    print('PASS reference ISA self-checks: 38/38', flush=True)
    return len(paths)


def read_programs(archive, selected):
    provenance = json.loads((INPUTS/'provenance.json').read_text())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != provenance['archive_sha256']:
        raise ValueError('Competition archive differs from the supplied original')
    cases = []
    with zipfile.ZipFile(archive) as z:
        for item in provenance['files']:
            data = z.read('full-bmarks/'+item['path'])
            if len(data) != item['size'] or hashlib.sha256(data).hexdigest() != item['sha256']:
                raise ValueError('Archive member changed: '+item['path'])
        for name in selected:
            image = z.read(f'full-bmarks/{name}.bin')
            elf = z.read(f'full-bmarks/{name}.elf')
            verify_elf_image(elf, image)
            words = z.read(f'full-bmarks/{name}.x').decode().split()
            if b''.join(int(word, 16).to_bytes(4, 'little') for word in words) != image:
                raise ValueError('Provided hex and binary images disagree: '+name)
            expected = execute(image)
            if expected.registers[10] != 1 or len(expected.trace) > 20000:
                raise ValueError('Original program failed or exceeded the trace limit: '+name)
            if name == 'SimpleAdd' and len(expected.trace) != 34:
                raise ValueError('SimpleAdd disagrees with the hand-counted 34-instruction trace')
            cases.append({'name': name, 'image': image, 'reference': expected,
                          'image_sha256': hashlib.sha256(image).hexdigest(),
                          'elf_sha256': hashlib.sha256(elf).hexdigest()})
            print(f'REFERENCE {name}: retired={len(expected.trace)} '
                  f"branches={expected.counts['branches']} a0=1", flush=True)
    return digest, cases


def calibration_cases():
    cases = [
        ('terminal-return', [addi(10, 0, 1), RETURN], 2, 0, 0),
        ('real-nop', [addi(10, 0, 1), NOP, RETURN], 3, 0, 0),
        ('load-use', [lui(5, BASE), load(6, 5, 0x600), addi(7, 6, 1),
                      addi(10, 0, 1), RETURN], 5, 1, 0),
        ('load-store-wm', [lui(5, BASE), load(6, 5, 0x600), store(5, 6, 0x604),
                           load(7, 5, 0x604), addi(10, 0, 1), RETURN], 6, 0, 0),
        ('wrong-path-return', [addi(5, 0, 7), beq(0, 0, 12), RETURN,
                               addi(7, 0, 99), addi(10, 0, 1), RETURN], 4, 0, 1),
        ('load-branch-stall-flush', [lui(5, BASE), load(6, 5, 0x600), beq(6, 6, 12),
                                    RETURN, addi(7, 0, 99), addi(10, 0, 1), RETURN], 5, 1, 1),
    ]
    for name, code, retired, stalls, recoveries in cases:
        words = [0] * 1000
        words[:len(code)] = code
        words[0x600//4] = 21
        image = b''.join(word.to_bytes(4, 'little') for word in words)
        expected = execute(image)
        if len(expected.trace) != retired:
            raise ValueError('Calibration instruction count mismatch: '+name)
        yield {'name': name, 'image': image, 'reference': expected}, {
            'retired_instructions': retired, 'cycles': retired+3+stalls+2*recoveries,
            'stalls': stalls, 'stall_bubble_cycles': stalls,
            'flush_cycles': recoveries+1, 'flush_bubble_cycles': 2*recoveries,
            'fill_bubble_cycles': 3, 'terminal_return_redirects': 1,
        }


def prepare(case, work):
    work.mkdir()
    image, expected = case['image'], case['reference']
    if len(image) > 4000:
        raise ValueError('Image exceeds the unchanged 1000-word simulation loader')
    padded = image + bytes(4000-len(image))
    (work/'program.hex').write_text(''.join(f'{word:08x}\n' for word in
        (int.from_bytes(padded[i:i+4], 'little') for i in range(0, len(padded), 4))))
    (work/'trace.hex').write_text(''.join(f'{word:032x}\n' for word in expected.trace))
    (work/'registers.hex').write_text(''.join(f'{word:08x}\n' for word in expected.registers))
    (work/'memory.hex').write_text(''.join(f'{word:08x}\n' for word in
        (int.from_bytes(expected.memory[i:i+4], 'little') for i in range(0, MEMORY_BYTES, 4))))
    return work


def build(work, index_width, history_bits, btb_entries):
    obj = work/'obj'
    result = run(['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
                  '--top-module', 'competition_benchmark_tb', '-I'+str(ROOT/'code'),
                  '-DMEM_DEPTH=1048576', '--Mdir', str(obj),
                  f'-GGSHARE_INDEX_WIDTH={index_width}', f'-GGSHARE_HISTORY_WIDTH={history_bits}',
                  f'-GBTB_ENTRIES={btb_entries}', str(ROOT/'verif/competition_benchmark_tb.sv'),
                  *map(str, sorted((ROOT/'code').glob('*.sv')))], work)
    print('Build diagnostics: '+(result.stderr.strip() or 'none'), flush=True)
    return obj/'Vcompetition_benchmark_tb'


def simulate(binary, work, case, mode, configuration):
    ref = case['reference']
    command = [str(binary), '+MEM_PATH=program.hex', '+TRACE=trace.hex',
               '+REGISTERS=registers.hex', '+MEMORY=memory.hex', f'+MODE={mode}',
               f'+RETIRED={len(ref.trace)}', f'+STOP_PC={ref.stop_pc:08x}',
               *[f'+{key.upper()}={value}' for key, value in ref.counts.items()]]
    result = run(command, work, timeout=60)
    config = re.search(r'^CONFIG (.+)$', result.stdout, re.M)
    measured = re.search(r'^RESULT (.+)$', result.stdout, re.M)
    if not config or not measured or 'COMPETITION BENCHMARK PASS' not in result.stdout:
        raise ValueError(result.stdout+result.stderr)
    parse = lambda match: {key: int(value) for key, value in re.findall(r'(\w+)=(\d+)', match.group(1))}
    if parse(config) != configuration:
        raise ValueError('Measured configuration differs from the requested configuration')
    metrics = parse(measured)
    metrics['cpi'] = metrics['cycles']/metrics['retired_instructions']
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, default=INPUTS/'full-bmarks.zip')
    parser.add_argument('--test', action='append', choices=PROGRAMS, help='Select programs; default is all ten')
    parser.add_argument('--mode', choices=MODES, help='Select one mode; default is all four')
    parser.add_argument('--gshare-index-width', type=int, choices=(6, 7, 8), default=8)
    parser.add_argument('--history-bits', type=int, default=8)
    parser.add_argument('--btb-entries', type=int, choices=(64, 128, 256), default=256)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.history_bits <= args.gshare_index_width:
        parser.error('history bits must be between one and the gshare index width')
    selected = list(dict.fromkeys(args.test)) if args.test else list(PROGRAMS)
    modes = [MODES.index(args.mode)] if args.mode else list(range(4))
    reference_checks = reference_self_checks()
    archive_sha256, cases = read_programs(args.archive, selected)
    config = {'gshare_index_width': args.gshare_index_width,
              'gshare_entries': 1 << args.gshare_index_width, 'ghr_bits': args.history_bits,
              'bimodal_entries': 256, 'btb_entries': args.btb_entries,
              'chooser_entries': 64, 'memory_bytes': MEMORY_BYTES}
    rows, calibrations, baselines = [], [], {}
    with tempfile.TemporaryDirectory(prefix='competition-benchmarks-') as directory:
        work = Path(directory)
        binary = build(work, args.gshare_index_width, args.history_bits, args.btb_entries)
        for case, expected in calibration_cases():
            metrics = simulate(binary, prepare(case, work/case['name']), case, 0, config)
            for key, value in expected.items():
                if metrics[key] != value:
                    raise ValueError(f'Calibration {case["name"]}: {key}={metrics[key]}, expected {value}')
            calibrations.append({'case': case['name'], 'expected': expected, 'measured': metrics})
        print(f'PASS {len(calibrations)} hand-counted performance calibrations', flush=True)
        for case in cases:
            case_work = prepare(case, work/case['name'])
            # Always measure static NT so even a selected single mode has a baseline.
            for mode in sorted(set([0]+modes)):
                metrics = simulate(binary, case_work, case, mode, config)
                if mode == 0:
                    if metrics['direction_misses'] != case['reference'].counts['taken']:
                        raise ValueError('Static NT control changed direction')
                    baselines[case['name']] = metrics.copy()
                baseline = baselines[case['name']]
                if (metrics['stalls'] != baseline['stalls'] or
                    metrics['retired_instructions'] != baseline['retired_instructions'] or
                    metrics['jal_recoveries'] != baseline['jal_recoveries'] or
                    metrics['jalr_recoveries'] != baseline['jalr_recoveries'] or
                    metrics['cycles']-baseline['cycles'] !=
                    2*(metrics['conditional_recoveries']-baseline['conditional_recoveries'])):
                    raise ValueError('Modes differ in non-conditional-branch work or cycle accounting')
                metrics.update(mode=MODES[mode], workload=case['name'],
                               baseline_cycles=baseline['cycles'], image_sha256=case['image_sha256'])
                metrics['cycle_reduction_pct'] = 100*(1-metrics['cycles']/baseline['cycles'])
                metrics['direction_accuracy_pct'] = 100*(1-metrics['direction_misses']/metrics['branches'])
                rows.append(metrics)
                print(f"PASS {MODES[mode]} {case['name']}: cycles={metrics['cycles']} "
                      f"retired={metrics['retired_instructions']} CPI={metrics['cpi']:.4f} "
                      f"stalls={metrics['stalls']} flush_bubbles={metrics['flush_bubble_cycles']} "
                      f"conditional_recoveries={metrics['conditional_recoveries']} "
                      f"cycle_reduction={metrics['cycle_reduction_pct']:.2f}%", flush=True)
    baseline_cycles = sum(row['cycles'] for row in rows if row['mode']==MODES[0])
    summaries = []
    for label in MODES:
        chosen = [row for row in rows if row['mode']==label]
        if not chosen: continue
        summary = {'mode': label}
        for key in ('cycles', 'retired_instructions', 'stalls', 'stall_bubble_cycles',
                    'flush_cycles', 'flush_bubble_cycles', 'fill_bubble_cycles',
                    'branches', 'taken', 'direction_misses', 'conditional_recoveries',
                    'jal', 'jal_recoveries', 'jalr', 'jalr_recoveries',
                    'terminal_return_redirects', 'btb_misses', 'loads', 'stores'):
            summary[key] = sum(row[key] for row in chosen)
        summary['cpi'] = summary['cycles']/summary['retired_instructions']
        summary['cycle_reduction_pct'] = 100*(1-summary['cycles']/baseline_cycles)
        summaries.append(summary)
        print(f"TOTAL {label}: cycles={summary['cycles']} retired={summary['retired_instructions']} "
              f"CPI={summary['cpi']:.4f} stalls={summary['stalls']} "
              f"flush_bubbles={summary['flush_bubble_cycles']} "
              f"cycle_reduction={summary['cycle_reduction_pct']:.2f}%", flush=True)
    report = {
        'measurement_schema_version': 1, 'configuration': config,
        'source_archive_sha256': archive_sha256,
        'rtl_sha256': fingerprint(sorted(path for path in (ROOT/'code').glob('*') if path.is_file())),
        'benchmark_sha256': fingerprint([ROOT/'verif'/name for name in (
            'competition_benchmark_tb.sv', 'rv32i_reference.py', 'run_competition_benchmarks.py',
            'run_forwarding_checks.py')]),
        'verilator_version': run(['verilator', '--version'], ROOT).stdout.strip(),
        'reference_isa_checks': reference_checks, 'counter_checks': calibrations,
        'comparison_count': len(rows),
        'programs': [{'name': c['name'], 'image_sha256': c['image_sha256'], 'elf_sha256': c['elf_sha256'],
                      'retired_instructions': len(c['reference'].trace),
                      'stop_pc': f"0x{c['reference'].stop_pc:08x}", 'counts': c['reference'].counts}
                     for c in cases],
        'notes': [
            'Original professor-provided .bin files are used unchanged; ELF load segments and .x words must match their bytes.',
            'The archive lacks pass_fail.h and build instructions; no C recompilation or new compiler settings are used.',
            'Entry is main at 0x01000000, x1=0, x2=0x01100000; RAM is 1 MiB and each run begins from reset.',
            'All four modes use identical MX/WX/WM forwarding, RAM and predictor structures. Only conditional direction selection changes.',
            'Each retiring instruction PC, instruction word and register result is checked against a sequential RV32I model; all final registers and the entire RAM are compared.',
            'CPI counts valid instructions entering Writeback, including the final main return; the window includes three pipeline-fill cycles.',
            'The final return redirects to zero; its two younger flush bubbles fall outside this window. flush_cycles includes that redirect; flush_bubble_cycles counts only lost slots inside the window.',
            'cycles = retired instructions + fill bubbles + stall bubbles + flush bubbles; flush bubbles = 2 * (flush_cycles - terminal_return_redirects).',
            'Calls and returns retain their normal EX-stage recovery. Their counts/recoveries are reported separately from conditional branches.',
            'Aggregated CPI is summed cycles divided by summed instructions. This local convention has not been confirmed as the DOMjudge Perf scoring formula.',
            'Simulation cycles do not establish final area, clock frequency or synthesis timing.',
        ],
        'summary': summaries, 'results': rows,
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        print(f'Saved {args.output}', flush=True)
    print(f'{len(rows)} competition-program comparisons and {len(calibrations)} counter checks passed', flush=True)


if __name__ == '__main__':
    main()
