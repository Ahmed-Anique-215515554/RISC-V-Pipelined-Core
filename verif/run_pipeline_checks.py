#!/usr/bin/env python3
"""Run supplied pipeline programs against explicit per-program expected results."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = 0x01000000
MEMORY_BYTES = 1048576


def run(command, timeout=180):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f'Host timeout: {command[0]}') from exc
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--test', help='For example mx-bypass-rs1-alu')
    selection.add_argument('--all', action='store_true', help='Run all programs (default)')
    parser.add_argument('--expectations', type=Path, default=ROOT/'verif/pipeline_expectations.json')
    args = parser.parse_args()
    tests = json.loads(args.expectations.read_text())['tests']
    images = {p.stem:p for p in sorted((ROOT/'verif/tests/pipeline_tests').glob('*.x'))}
    if not images or set(images) != set(tests):
        raise SystemExit('Each pipeline image must have exactly one expectations entry')
    names = [args.test] if args.test else sorted(images)
    if any(name not in images for name in names):
        parser.error('Unknown pipeline test')
    with tempfile.TemporaryDirectory(prefix='pipeline-checks-') as directory:
        temp = Path(directory)
        obj = temp/'obj'
        result = run(['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
                      '-I'+str(ROOT/'code'), f'-DMEM_DEPTH={MEMORY_BYTES}',
                      '--top-module', 'pipeline_tb', '--Mdir', str(obj),
                      str(ROOT/'verif/pipeline_tb.sv'),
                      *map(str, sorted((ROOT/'code').glob('*.sv')))])
        print('Build diagnostics:', result.stderr.strip() or 'none', flush=True)
        for name in names:
            words = images[name].read_text().split()
            if not words or len(words) > 1000 or any(not re.fullmatch(r'[0-9a-fA-F]{8}', word) for word in words):
                raise SystemExit('Invalid pipeline image: '+name)
            program = temp/'program.hex'
            program.write_text('\n'.join(words + ['00000013']*(1000-len(words)))+'\n')
            registers = [0]*32
            registers[2] = BASE + MEMORY_BYTES
            for key, value in tests[name]['registers'].items():
                index = int(key.removeprefix('x'))
                if not 0 <= index < 32 or not 0 <= value <= 0xffffffff:
                    raise SystemExit('Invalid register expectation: '+name)
                registers[index] = value
            expected = temp/'registers.hex'
            expected.write_text(''.join(f'{value:08x}\n' for value in registers))
            memory = tests[name].get('memory', {})
            if len(memory) > 16:
                raise SystemExit('At most 16 memory expectations are supported per test')
            pairs = []
            for key, value in memory.items():
                address = int(key, 0)
                if address % 4 or not BASE <= address <= BASE+MEMORY_BYTES-4 or not 0 <= value <= 0xffffffff:
                    raise SystemExit('Invalid RAM expectation: '+name)
                pairs += [(address-BASE)//4, value]
            memory_file = temp/'memory.hex'
            memory_file.write_text(''.join(f'{value:08x}\n' for value in pairs+[0]*(32-len(pairs))))
            result = run([str(obj/'Vpipeline_tb'), f'+MEM_PATH={program}',
                          f'+EXPECTED={expected}', f'+MEMORY_EXPECTED={memory_file}',
                          f'+MEMORY_COUNT={len(memory)}'], timeout=30)
            match = re.search(r'^PIPELINE PASS (.+)$', result.stdout, re.M)
            if not match:
                raise SystemExit(result.stdout+result.stderr)
            print(f'PASS {name}: {match.group(1)}', flush=True)
        print(f'{len(names)}/{len(names)} pipeline programs passed (registers and specified RAM words)', flush=True)


if __name__ == '__main__':
    main()
