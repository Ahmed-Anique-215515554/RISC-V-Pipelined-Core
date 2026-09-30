# LH6 diagnosis and focused regression checks

Based on the uploaded `rv32-main-check.zip` from main commit 2b06548.

## Findings

The uploaded execute.sv passes all 46 standalone ALU checks. Keep its existing
jump behavior: brtaken_o is true for JAL/JALR because rv_core uses that output to
redirect fetch. Jump targets and JALR bit-zero masking already happen in rv_core.

Four integration issues were reproduced:

1. control.sv selects an immediate as the second branch operand, so the comparator
   sees rs1 versus the branch offset instead of rs1 versus rs2.
2. rv_core.sv feeds that same mux output to store data, storing the offset instead
   of the register value.
3. control.sv recognizes SRA only for R-type instructions; SRAI becomes SRLI.
4. rv_core.sv feeds PC + immediate into fetch even when no branch is taken. Fetch
   adds 4 itself on that path, producing PC + immediate + 4 instead of PC + 4.

Changes are limited to control.sv and rv_core.sv. See changes.diff.

## Results

- Uploaded execute.sv: 46/46 unit checks passed.
- Uploaded core: 14/35 focused programs passed.
- With the four corrections: 35/35 focused programs passed.
- Program tests cover six branch conditions with five operand pairs each, SRAI,
  SRLI, a store/load round trip with a nonzero offset, JAL link/target, and JALR
  link/odd-target masking.

These are directed regression checks, not full RV32I compliance, complete course
benchmarks, or synthesis verification. The core still has the pre-existing
incomplete immediate-generator case/latch warning. The runner uses -Wno-fatal
so existing warnings remain visible in its build logs without blocking these
focused simulations. No source warnings were suppressed or changed by the fixes.
The tests use 4 KiB of simulation RAM; the stack is not used.

## Apply on Mac

Save local experiments before switching to a new branch from the latest main.
From the project root:

    git stash push -m "Save local control experiment before LH6 diagnosis" -- code/control.sv
    git fetch origin
    git switch -c mahdiar-lh6-fix origin/main

Extract this ZIP; if the folder is in Downloads:

    python3 ~/Downloads/lh6-checks/apply_fixes.py --project .
    python3 ~/Downloads/lh6-checks/run_checks.py --project .

The installer validates BOTH files against the inspected contents before writing
anything, accepts already-applied fixes, and preserves existing line endings.
If files differ, it stops: review the newer code instead of bypassing the check.
The runner requires Python 3, Verilator, make, and a C++ compiler. It leaves logs
and compiled binaries in a newly created temporary directory printed at startup.

For tests to be tracked later, copy this folder into verif/lh6-checks and run:

    python3 verif/lh6-checks/run_checks.py --project .

Inspect git diff before committing. The scripts do not commit, push, merge,
restore a stash, or alter execute.sv.
