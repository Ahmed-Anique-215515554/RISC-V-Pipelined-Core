#!/usr/bin/env python3
"""Original BTB tests plus parameterized capacity/replacement reference checks."""
from pathlib import Path
import re
import resource
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def build(work, top, entries=None):
    obj = work/(top + (f'-{entries}' if entries is not None else ''))
    command = ['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
               '--top-module', top, '--Mdir', str(obj)]
    if entries is not None:
        command.append(f'-GENTRIES={entries}')
    command += [str(ROOT/'verif'/f'{top}.sv'), str(ROOT/'code/btb.sv')]
    result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)
    print(f'Build diagnostics, {top}' + (f' entries {entries}' if entries is not None else '') +
          ': ' + (result.stderr.strip() or 'none'), flush=True)
    return obj/('V' + top)


def main():
    # An expected $fatal below must not leave a core dump.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory(prefix='btb-checks-') as directory:
        work = Path(directory)
        binary = build(work, 'btb_tb')
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
        if result.returncode or 'ALL BTB TESTS PASSED' not in result.stdout:
            raise SystemExit(result.stdout + result.stderr)
        print('PASS original BTB: 7/7 tests', flush=True)
        for entries in (64, 128, 256):
            binary = build(work, 'btb_capacity_tb', entries)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
            match = re.search(r'PASS BTB entries=(\d+) index_bits=(\d+) tag_bits=(\d+) steps=(\d+)',
                              result.stdout)
            expected = (entries, entries.bit_length()-1,
                        32-(entries.bit_length()-1)-2, 524+3*entries)
            if result.returncode or not match or tuple(map(int, match.groups())) != expected:
                raise SystemExit(result.stdout + result.stderr)
            print(match.group(0), flush=True)
        binary = build(work, 'btb_capacity_tb', 96)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
        if not result.returncode or 'BTB ENTRIES must be a power of two' not in result.stdout + result.stderr:
            raise SystemExit('Invalid BTB size was not rejected by the parameter guard')
        print('PASS invalid BTB size: 96 entries rejected', flush=True)
    print('7 original BTB tests, 3 capacity/reference configurations and the invalid-size check passed',
          flush=True)


if __name__ == '__main__':
    main()
