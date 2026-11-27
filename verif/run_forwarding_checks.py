#!/usr/bin/env python3
"""Directed full-core forwarding regressions. Requires Verilator and a C++ compiler."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = 0x01000000
NOP = 0x13

def addi(rd, rs, imm):
    return ((imm & 4095) << 20) | (rs << 15) | (rd << 7) | 0x13

def add(rd, a, b):
    return (b << 20) | (a << 15) | (rd << 7) | 0x33

def lui(rd, value):
    return (value & 0xfffff000) | (rd << 7) | 0x37

def load(rd, rs, offset=0, kind=2):
    return ((offset & 4095) << 20) | (rs << 15) | (kind << 12) | (rd << 7) | 3

def store(rs, value, offset=0):
    return (((offset >> 5) & 127) << 25) | (value << 20) | (rs << 15) | (2 << 12) | ((offset & 31) << 7) | 0x23

def beq(a, b, offset):
    return (((offset >> 12) & 1) << 31) | (((offset >> 5) & 63) << 25) | (b << 20) | (a << 15) | (((offset >> 1) & 15) << 8) | (((offset >> 11) & 1) << 7) | 0x63

def jal(rd, offset):
    return (((offset >> 20) & 1) << 31) | (((offset >> 1) & 1023) << 21) | (((offset >> 11) & 1) << 20) | (((offset >> 12) & 255) << 12) | (rd << 7) | 0x6f

def jalr(rd, rs):
    return (rs << 15) | (rd << 7) | 0x67

# name, instructions, changed registers, expected stalls, expected redirects
CASES = [
    ('adjacent-both-operands', [addi(5,0,7), add(6,5,5)], {5:7,6:14},0,0),
    ('wb-to-ex', [addi(5,0,9), NOP, add(6,5,5)], {5:9,6:18},0,0),
    ('wb-to-decode', [addi(5,0,11), NOP,NOP,add(6,5,5)], {5:11,6:22},0,0),
    ('newest-writer', [addi(5,0,3),addi(5,5,4),add(6,5,5)], {5:7,6:14},0,0),
    ('lui-forward', [lui(5,0xabcde000),addi(6,5,7)], {5:0xabcde000,6:0xabcde007},0,0),
    ('x0-and-unused-source', [addi(0,0,99),addi(5,0,7),addi(6,0,5)], {5:7,6:5},0,0),
    ('branch-both-sources', [addi(5,0,8),addi(6,0,8),beq(5,6,8),addi(7,0,99),addi(8,0,1)], {5:8,6:8,8:1},0,1),
    ('store-address-and-data', [lui(5,BASE),addi(6,0,42),store(5,6,0x800),load(7,5,0x800)], {5:BASE,6:42,7:42},0,0),
    ('load-use', [lui(5,BASE),load(6,5,0x800),add(7,6,6)], {5:BASE,6:21,7:42},1,0),
    ('load-store', [lui(5,BASE),load(6,5,0x800),store(5,6,0x804),load(7,5,0x804)], {5:BASE,6:21,7:21},0,0),
    ('load-store-address', [lui(5,BASE),addi(7,0,42),load(6,5,0x80c),store(6,7),load(8,6)], {5:BASE,6:BASE+0x800,7:42,8:42},1,0),
    ('load-store-address-and-data', [lui(5,BASE),load(6,5,0x80c),store(6,6),load(7,6)], {5:BASE,6:BASE+0x800,7:BASE+0x800},1,0),
    ('store-zero-after-discarded-write', [lui(5,BASE),addi(0,0,99),store(5,0,0x800),load(6,5,0x800)], {5:BASE},0,0),
    ('store-newest-writer', [lui(5,BASE),addi(6,0,11),addi(6,0,22),store(5,6,0x800),load(7,5,0x800)], {5:BASE,6:22,7:22},0,0),
    ('load-newest-writer', [lui(5,BASE),addi(6,0,99),load(6,5,0x800),addi(7,6,1)], {5:BASE,6:21,7:22},1,0),
    ('signed-load-use', [lui(5,BASE),load(6,5,0x808,0),addi(7,6,1)], {5:BASE,6:0xffffff80,7:0xffffff81},1,0),
    ('load-branch', [lui(5,BASE),load(6,5,0x800),beq(6,6,8),addi(7,0,99),addi(8,0,1)], {5:BASE,6:21,8:1},1,1),
    ('redirect-over-load-hazard', [lui(5,BASE),beq(0,0,12),load(6,5,0x800),add(7,6,6),addi(8,0,1)], {5:BASE,8:1},0,1),
    ('wrong-path-store', [lui(5,BASE),addi(6,0,99),beq(0,0,12),store(5,6,0x800),addi(7,0,99),load(8,5,0x800)], {5:BASE,6:99,8:21},0,1),
    ('load-address', [lui(5,BASE),load(6,5,0x80c),load(7,6)], {5:BASE,6:BASE+0x800,7:21},1,0),
    ('jal-link', [jal(5,8),NOP,addi(6,5,1)], {5:BASE+4,6:BASE+5},0,1),
    ('jalr-base-and-link', [lui(5,BASE),addi(5,5,16),jalr(6,5),addi(7,0,99),addi(8,6,1)], {5:BASE+16,6:BASE+12,8:BASE+13},0,1),
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline', action='store_true', help='Check values, report timing without enforcing forwarding counts')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='forwarding-checks-') as directory:
        tmp = Path(directory)
        command = ['verilator','--binary','--timing','-Wno-fatal','--top-module','forwarding_tb',
                   '--timescale','1ns/1ps','-I'+str(ROOT/'code'),'-DMEM_DEPTH=4096','--Mdir',str(tmp/'obj'),
                   str(ROOT/'verif/forwarding_tb.sv'),*map(str,sorted((ROOT/'code').glob('*.sv')))]
        build = subprocess.run(command, capture_output=True, text=True)
        if build.returncode:
            raise SystemExit(build.stdout+build.stderr)
        print('Build diagnostics:', build.stderr.strip() or 'none')
        for name, program, changes, stalls, flushes in CASES:
            words = [NOP]*1000
            words[:len(program)] = program
            words[0x800//4] = 21
            words[0x808//4] = 0x80
            words[0x80c//4] = BASE+0x800
            registers = [0]*32
            registers[2] = 0x01100000
            for reg, value in changes.items():
                registers[reg] = value
            image, expected = tmp/'program.hex', tmp/'expected.hex'
            image.write_text(''.join(f'{word:08x}\n' for word in words))
            expected.write_text(''.join(f'{word:08x}\n' for word in registers))
            result = subprocess.run([str(tmp/'obj/Vforwarding_tb'),f'+MEM_PATH={image}',f'+EXPECTED={expected}'],capture_output=True,text=True)
            match = re.search(r'PASS stalls=(\d+) flushes=(\d+)',result.stdout)
            if result.returncode or not match:
                raise SystemExit(f'FAIL {name}\n{result.stdout}\n{result.stderr}')
            actual = tuple(map(int,match.groups()))
            if not args.baseline and actual != (stalls,flushes):
                raise SystemExit(f'FAIL {name}: timing {actual}, expected {(stalls,flushes)}')
            print(f'PASS {name}: stalls={actual[0]} flushes={actual[1]}')
        print(f'{len(CASES)} cases passed' + (' (baseline values only)' if args.baseline else ' (values and timing)'))

if __name__ == '__main__':
    main()
