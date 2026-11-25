#!/usr/bin/env python3
"""Gshare reference-model checks and directed full-core prediction regressions."""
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

def build(tmp, top, sources, width=None):
    directory = tmp / (top + (str(width) if width else ''))
    command = ['verilator', '--binary', '--timing', '-Wno-fatal', '--top-module', top,
               '--timescale', '1ns/1ps', '-I' + str(ROOT / 'code'), '-DMEM_DEPTH=4096',
               '--Mdir', str(directory)]
    if width:
        command += [f'-GINDEX_WIDTH={width}']
    result = run(command + list(map(str, sources)))
    # Warnings are visible even when Verilator exits successfully.
    print(f'Build diagnostics, {top}' + (f' width {width}' if width else '') + ':',
          result.stderr.strip() or 'none')
    return directory / ('V' + top)

def main():
    with tempfile.TemporaryDirectory(prefix='gshare-checks-') as directory:
        tmp = Path(directory)
        for width in (6, 8):
            binary = build(tmp, 'gshare_tb', [ROOT/'verif/gshare_tb.sv',
                           ROOT/'code/gshare.sv', ROOT/'code/pht.sv'], width)
            print(run([str(binary)]).stdout.strip())
        binary = build(tmp, 'gshare_pipeline_tb', [ROOT/'verif/gshare_pipeline_tb.sv',
                       *sorted((ROOT/'code').glob('*.sv'))])
        def bne(a, b, offset):
            return beq(a, b, offset) | (1 << 12)
        # name, program, registers, training count, seeded taken, NT recovery,
        # correct-taken prediction, load-use stalls
        cases = [
            ('cold-taken-wrong-path-store',
             [lui(5,BASE), addi(6,0,99), beq(0,0,12), store(5,6,0x800),
              beq(0,0,8), load(7,5,0x800)], {5:BASE,6:99,7:21}, 1,0,0,0,0),
            ('trained-not-taken-recovery',
             [bne(0,0,8), addi(5,0,7), addi(6,0,9)], {5:7,6:9},1,1,1,0,0),
            ('trained-loop-exit',
             [addi(5,0,20), addi(5,5,-1), bne(5,0,-4), addi(6,0,7)],
             {6:7},20,1,1,1,0),
            ('cold-loop-learning',
             [addi(5,0,20), addi(5,5,-1), bne(5,0,-4), addi(6,0,7)],
             {6:7},20,0,1,1,0),
            ('load-branch-metadata-hold',
             [lui(5,BASE), load(6,5,0x800), bne(6,6,12), addi(7,0,7), addi(8,0,9)],
             {5:BASE,6:21,7:7,8:9},1,1,1,0,1),
            ('back-to-back-resolved-branches',
             [beq(0,0,8), addi(5,0,99), bne(0,0,8), addi(6,0,9), addi(7,0,11)],
             {6:9,7:11},2,1,1,1,0),
            ('recovery-squashes-wrong-path-jump',
             [bne(0,0,12), addi(5,0,7), jal(0,16), jal(8,8), addi(9,0,99),
              NOP, addi(6,0,9)], {5:7,6:9},1,1,1,0,0),
        ]
        for name, program, changes, trains, seed, nt, correct, stalls in cases:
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
                          f'+TRAINS={trains}', f'+SEED_TAKEN={seed}', f'+NT_RECOVERY={nt}',
                          f'+CORRECT_TAKEN={correct}', f'+STALLS={stalls}'])
            print(name + ': ' + next(line for line in result.stdout.splitlines()
                                    if line.startswith('PASS')))
        print(f'{len(cases)} gshare pipeline cases passed')

if __name__ == '__main__':
    main()
