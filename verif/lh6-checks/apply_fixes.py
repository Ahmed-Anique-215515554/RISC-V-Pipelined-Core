#!/usr/bin/env python3
"""Apply the reviewed corrections only to the exact uploaded file versions."""
import argparse, hashlib, json
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('--project',type=Path,default=Path.cwd())
args=parser.parse_args()
changes=json.loads(Path(__file__).with_name('fixes.json').read_text())
pending=[]
for change in changes:
    path=args.project/change['file']
    raw=path.read_bytes()
    text=raw.decode().replace('\r\n','\n')
    if text==change['after']:
        print('Already fixed:',change['file']); continue
    if hashlib.sha256(text.encode()).hexdigest()!=change['before_sha256']:
        raise SystemExit('STOP: '+change['file']+' differs from the inspected version. No files changed. Upload the new version for review.')
    output=change['after']
    if b'\r\n' in raw: output=output.replace('\n','\r\n')
    pending.append((path,output.encode()))
for path,data in pending:
    path.write_bytes(data)
    print('Updated:',path)
print('Corrections applied. execute.sv is unchanged. Run run_checks.py next.')
