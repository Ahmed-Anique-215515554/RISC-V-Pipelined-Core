#!/usr/bin/env python3
"""Build and run standalone ALU checks and focused single-cycle core programs."""
import argparse,json,os,shutil,subprocess,tempfile
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('--project',type=Path,default=Path.cwd())
parser.add_argument('--verilator',default=os.environ.get('VERILATOR','verilator'))
args=parser.parse_args()
root=args.project.resolve(); here=Path(__file__).resolve().parent
compiler=shutil.which(args.verilator)
if not compiler: raise SystemExit('Verilator not found: '+args.verilator)
code=root/'code'
logs=Path(tempfile.mkdtemp(prefix='mahdiar-lh6-checks-'))
print('Build and simulation logs:',logs,flush=True)
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
except (ImportError,ValueError): pass
def build(top,files):
    obj=logs/top
    cmd=[compiler,'--binary','--timing','--timescale','1ns/1ps','-Wno-fatal',
         '-DMEM_DEPTH=4096','-I'+str(code),'--top-module',top,'--Mdir',str(obj)]+[str(f) for f in files]
    with (logs/(top+'-build.log')).open('w') as out:
        r=subprocess.run(cmd,stdout=out,stderr=subprocess.STDOUT)
    if r.returncode: raise SystemExit('Build failed. See '+str(logs/(top+'-build.log')))
    return obj/('V'+top)
alu=build('alu_tb',[here/'alu_tb.sv',code/'execute.sv',code/'branch_control.sv'])
r=subprocess.run([str(alu)],capture_output=True,text=True,timeout=30)
(logs/'alu-run.log').write_text(r.stdout+r.stderr)
print(r.stdout,flush=True)
alu_ok=r.returncode==0
core=build('core_tb',[here/'core_tb.sv']+sorted(code.glob('*.sv')))
cases=json.loads((here/'cases.json').read_text()); failures=0
for case in cases:
    try:
        r=subprocess.run([str(core),'+MEM_PATH='+str(here/case['path']),'+EXPECTED='+case['expected']],capture_output=True,text=True,timeout=10)
        output=r.stdout+r.stderr; passed=r.returncode==0
    except subprocess.TimeoutExpired:
        output='Host timeout'; passed=False
    (logs/(case['name']+'.log')).write_text(output)
    print(('PASS ' if passed else 'FAIL ')+case['name'],flush=True)
    failures+=not passed
print(f'Core programs: {len(cases)-failures}/{len(cases)} passed.')
print('These are focused regression tests, not the complete course benchmark suite.')
raise SystemExit(0 if alu_ok and failures==0 else 1)
