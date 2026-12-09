#!/usr/bin/env python3
"""Gshare reference-model checks and directed full-core prediction regressions."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from run_forwarding_checks import BASE, NOP, addi, beq, jal, load, lui, store

ROOT = Path(__file__).resolve().parents[1]

def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)
    return result

def build(tmp, top, sources, width=None, history_width=None):
    suffix = f'-i{width}-h{history_width}' if width is not None else ''
    directory = tmp / (top + suffix)
    command = ['verilator', '--binary', '--timing', '-Wno-fatal', '--top-module', top,
               '--timescale', '1ns/1ps', '-I' + str(ROOT / 'code'), '-DMEM_DEPTH=4096',
               '--Mdir', str(directory)]
    if width:
        command += [f'-GINDEX_WIDTH={width}']
    if history_width is not None:
        command += [f'-GHISTORY_WIDTH={history_width}']
    result = run(command + list(map(str, sources)))
    # Warnings are visible even when Verilator exits successfully.
    print(f'Build diagnostics, {top}' + (f' index {width} history {history_width}' if width else '') + ':',
          result.stderr.strip() or 'none', flush=True)
    return directory / ('V' + top)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', action='append', help='Run only the named pipeline case. Repeat for multiple cases.')
    parser.add_argument('--trace', action='store_true', help='Print the cycle trace for the selected pipeline cases.')
    args = parser.parse_args()
    if args.trace and not args.case:
        parser.error('--trace requires at least one --case')
    with tempfile.TemporaryDirectory(prefix='gshare-checks-') as directory:
        tmp = Path(directory)
        def bne(a, b, offset):
            return beq(a, b, offset) | (1 << 12)
        # name, program, registers, conditional-branch training count,
        # require NT recovery, require correct-taken prediction, load-use stalls.
        # Warm scenarios populate counters and BTB using actual branch execution.
        cases = [
            ('cold-taken-wrong-path-store',
             [lui(5,BASE), addi(6,0,99), beq(0,0,12), store(5,6,0x800),
              beq(0,0,8), load(7,5,0x800)], {5:BASE,6:99,7:21},1,0,0,0),
            ('trained-not-taken-recovery',
             [addi(5,0,3), addi(5,5,-1), bne(5,0,-4), addi(6,0,7), addi(7,0,9)],
             {6:7,7:9},3,1,1,0),
            ('trained-loop-exit',
             [addi(5,0,20), addi(5,5,-1), bne(5,0,-4), addi(6,0,7)],
             {6:7},20,1,1,0),
            ('alternating-branch-history',
             [addi(5,0,16), addi(6,0,0), addi(7,0,0),
              addi(6,6,1) ^ (4 << 12), beq(6,0,8), addi(7,7,1),
              addi(5,5,-1), bne(5,0,-16), addi(8,0,9)],
             {7:8,8:9},32,1,1,0),
            ('load-branch-metadata-hold',
             [lui(5,BASE), addi(6,0,3), store(5,6,0x400),
              load(6,5,0x400), bne(6,0,12), addi(7,0,7), jal(0,16),
              addi(6,6,-1), store(5,6,0x400), jal(0,-24), addi(8,0,9)],
             {5:BASE,7:7,8:9},4,1,1,4),
            ('back-to-back-resolved-branches',
             [addi(5,0,3), beq(0,0,8), addi(6,0,99), bne(5,0,12),
              addi(7,0,7), jal(0,12), addi(5,5,-1), jal(0,-24), addi(8,0,9)],
             {7:7,8:9},8,1,1,0),
            ('recovery-squashes-wrong-path-jump',
             [addi(5,0,3), bne(5,0,12), addi(6,0,7), jal(0,24),
              jal(8,8), addi(9,0,99), addi(5,5,-1), addi(8,0,77),
              jal(0,-28), addi(7,0,9)],
             {6:7,7:9,8:77},4,1,1,0),
        ]
        if args.case:
            unknown = set(args.case) - {case[0] for case in cases}
            if unknown:
                parser.error('unknown case: ' + ', '.join(sorted(unknown)))
            cases = [case for case in cases if case[0] in args.case]
        else:
            for width, history_width in ((6, 6), (8, 8), (6, 1), (6, 4),
                                         (7, 4), (8, 1), (8, 2), (8, 4)):
                binary = build(tmp, 'gshare_tb', [ROOT/'verif/gshare_tb.sv',
                               ROOT/'code/gshare.sv', ROOT/'code/pht.sv'], width, history_width)
                print(run([str(binary)]).stdout.strip())
        binary = build(tmp, 'gshare_pipeline_tb', [ROOT/'verif/gshare_pipeline_tb.sv',
                       *sorted((ROOT/'code').glob('*.sv'))])
        for name, program, changes, trains, nt, correct, stalls in cases:
            words = [NOP] * 1000
            words[:len(program)] = program
            words[0x800//4] = 21
            expected = [0] * 32
            expected[2] = 0x01100000
            for reg, value in changes.items():
                expected[reg] = value
            image, registers = tmp/'program.hex', tmp/'registers.hex'
            image.write_text(''.join(f'{x:08x}\n' for x in words))
            registers.write_text(''.join(f'{x:08x}\n' for x in expected))
            result = run([str(binary), f'+MEM_PATH={image}', f'+EXPECTED={registers}',
                          f'+TRAINS={trains}', f'+NT_RECOVERY={nt}',
                          f'+CORRECT_TAKEN={correct}', f'+STALLS={stalls}',
                          *(['+TRACE_PIPELINE'] if args.trace else [])])
            if args.trace:
                print(f'\nCASE {name}')
                for line in result.stdout.splitlines():
                    if line.startswith('TRACE '):
                        print(line.removeprefix('TRACE '))
            print(name + ': ' + next(line for line in result.stdout.splitlines()
                                    if line.startswith('PASS')))
        print(f'{len(cases)} gshare pipeline cases passed')

if __name__ == '__main__':
    main()
