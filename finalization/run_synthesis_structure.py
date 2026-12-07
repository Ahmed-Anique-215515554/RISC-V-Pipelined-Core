#!/usr/bin/env python3
"""Check full-size rv_core structure and latches without expanding RAM to flops.

Requires the Crimson Yosys build with its Slang plugin. This is a structural
synthesis demonstration; it does not claim mapped area or timing closure.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path,
                        default=ROOT.parent/'stage4-synthesis-results')
    parser.add_argument('--timeout-seconds', type=int, default=300)
    args = parser.parse_args()
    if args.timeout_seconds < 1:
        parser.error('--timeout-seconds must be positive')
    yosys = shutil.which('yosys')
    if not yosys:
        parser.error('Yosys is unavailable; enter the Crimson librelane environment first')
    parent = args.output_dir.expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='structure-', dir=parent))
    design_path = output/'design.json'
    # Keep source paths relative to ROOT so project paths containing spaces work.
    sources = sorted((ROOT/'code').glob('*.sv'))
    source_args = ' '.join(path.relative_to(ROOT).as_posix() for path in sources)
    script = output/'structure.ys'
    script.write_text(
        'plugin -i slang\n'
        'read_slang --threads 1 -Icode -D MEM_DEPTH=1048576 -D SYNTHESIS '+source_args+'\n'
        'hierarchy -check -top rv_core\n'
        'proc\nflatten\nopt\nmemory -nomap\nopt\ncheck -assert\n'
        'select -assert-none t:$dlatch t:$adlatch t:$dlatchsr t:$_DLATCH_* t:$_DLATCHSR_*\n'
        'stat\nwrite_json '+json.dumps(str(design_path))+'\n')
    identity = hashlib.sha256()
    for path in sorted((ROOT/'code').glob('*')):
        if path.is_file():
            identity.update(path.name.encode()+b'\0'+path.read_bytes()+b'\0')
    report = {
        'started_utc': datetime.now(timezone.utc).isoformat(),
        'rtl_sha256': identity.hexdigest(), 'ram_bytes': 1048576,
        'scope': 'Full-size structural and no-latch check; memories preserved; no mapped area or STA',
        'passed': False,
    }
    summary = output/'summary.json'
    log_path = output/'console.log'
    print('Synthesis results:', output, flush=True)
    with log_path.open('w') as log:
        process = subprocess.Popen([yosys, '-s', str(script)], cwd=ROOT,
                                   stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            status = process.wait(timeout=args.timeout_seconds)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            status = 124 if isinstance(error, subprocess.TimeoutExpired) else 130
    report['yosys_exit_code'] = status
    if status == 0:
        try:
            design = json.loads(design_path.read_text())
            number = lambda value: int(value, 2) if isinstance(value, str) else int(value)
            cells = [cell for module in design['modules'].values()
                     for cell in module.get('cells', {}).values()]
            ram = [cell['parameters'] for cell in cells
                   if cell['type'] == '$mem_v2' and
                   str(cell['parameters'].get('MEMID', '')).endswith('main_memory')]
            geometry = [(number(p['SIZE']), number(p['WIDTH'])) for p in ram]
            if geometry != [(262144, 32)]:
                raise ValueError(f'Expected full 1 MiB main RAM, found {geometry}')
            report.update(passed=True, cells=len(cells),
                          preserved_memory_cells=sum(c['type'] == '$mem_v2' for c in cells),
                          main_memory_words=262144, main_memory_width=32)
        except (KeyError, ValueError, OSError) as error:
            report['error'] = str(error)
            status = 1
    report['finished_utc'] = datetime.now(timezone.utc).isoformat()
    summary.write_text(json.dumps(report, indent=2)+'\n')
    print(log_path.read_text(errors='replace')[-7000:])
    print('PASS full-size structure and latch assertions' if report['passed'] else 'FAIL structural synthesis')
    print('Summary:', summary)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
