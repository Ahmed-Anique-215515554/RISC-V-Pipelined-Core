#!/usr/bin/env python3
"""Run the existing bimodal and tournament chooser unit testbenches."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = {
    'bimodal': ('bimodal_tb', 'bimodal.sv', 'ALL BIMODAL TESTS PASSED'),
    'chooser': ('tb_predictor', 'predictor.sv', 'PASS: tournament chooser'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--component', choices=COMPONENTS, help='Run just one component')
    args = parser.parse_args()
    selected = [args.component] if args.component else list(COMPONENTS)
    with tempfile.TemporaryDirectory(prefix='direction-predictor-checks-') as folder:
        for component in selected:
            top, source, marker = COMPONENTS[component]
            obj = Path(folder)/component
            command = ['verilator', '--binary', '--timing', '--timescale', '1ns/1ps',
                       '--top-module', top, '--Mdir', str(obj),
                       str(ROOT/'verif'/f'{top}.sv'), str(ROOT/'code'/source)]
            build = subprocess.run(command, capture_output=True, text=True, timeout=180)
            if build.returncode:
                raise SystemExit(build.stdout + build.stderr)
            print(f'Build diagnostics, {component}: {build.stderr.strip() or "none"}', flush=True)
            result = subprocess.run([str(obj/f'V{top}')], cwd=folder,
                                    capture_output=True, text=True, timeout=30)
            print(result.stdout, end='', flush=True)
            if result.returncode or marker not in result.stdout:
                raise SystemExit(result.stderr or f'{component} simulation failed or did not complete')
    print(f'{len(selected)} direction-predictor component suites passed', flush=True)


if __name__ == '__main__':
    main()
