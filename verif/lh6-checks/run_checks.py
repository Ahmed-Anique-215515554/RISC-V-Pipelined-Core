#!/usr/bin/env python3
"""Run current-interface ALU checks and pipelined LH6 core programs.

The historical hardware installer in this folder is separate and is never run.
"""
import argparse
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--verilator', default=os.environ.get('VERILATOR', 'verilator'))
    args = parser.parse_args()
    root, here = args.project.resolve(), Path(__file__).resolve().parent
    compiler = shutil.which(args.verilator)
    if not compiler:
        parser.error('Verilator not found: '+args.verilator)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    logs = Path(tempfile.mkdtemp(prefix='mahdiar-lh6-checks-'))
    print('Build and simulation logs:', logs, flush=True)

    def build(top, files):
        obj = logs/top
        command = [compiler, '--binary', '--timing', '--timescale', '1ns/1ps',
                   '-DMEM_DEPTH=4096', '-I'+str(root/'code'), '--top-module', top,
                   '--Mdir', str(obj), *map(str, files)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
        (logs/f'{top}-build.log').write_text(result.stdout+result.stderr)
        if result.returncode:
            raise SystemExit(f'Build failed: {logs}/{top}-build.log\n{result.stderr}')
        print(f'Build diagnostics, {top}: {result.stderr.strip() or "none"}', flush=True)
        return obj/f'V{top}'

    alu = build('alu_tb', [here/'alu_tb.sv', root/'code/execute.sv', root/'code/branch_control.sv'])
    result = subprocess.run([str(alu)], cwd=logs, capture_output=True, text=True, timeout=30)
    (logs/'alu-run.log').write_text(result.stdout+result.stderr)
    print(result.stdout, end='', flush=True)
    alu_ok = result.returncode == 0 and 'LH6 ALU CHECKS PASS' in result.stdout
    core = build('core_tb', [here/'core_tb.sv', *sorted((root/'code').glob('*.sv'))])
    cases = json.loads((here/'cases.json').read_text())
    failures = 0
    for case in cases:
        try:
            result = subprocess.run([str(core), '+MEM_PATH='+str(here/case['path']),
                                     '+EXPECTED='+case['expected']], cwd=logs,
                                    capture_output=True, text=True, timeout=10)
            output = result.stdout+result.stderr
            passed = result.returncode == 0 and 'LH6 CORE CHECK PASS' in result.stdout
        except subprocess.TimeoutExpired:
            output, passed = 'Host timeout', False
        (logs/f'{case["name"]}.log').write_text(output)
        print(('PASS ' if passed else 'FAIL ')+case['name'], flush=True)
        failures += not passed
    print(f'Core programs: {len(cases)-failures}/{len(cases)} passed.', flush=True)
    print('These are focused regression checks, separate from the complete course benchmarks.', flush=True)
    return 0 if alu_ok and failures == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
