# LH6 focused ALU and pipeline regression checks

Run from the repository root:

```sh
python3 verif/lh6-checks/run_checks.py
```

The runner resolves the project from its own location by default. An explicit
`--project PATH` can select another checkout with the same interface. It requires
Python 3, Verilator, make and a C++ compiler, and keeps its build/simulation logs
in the temporary directory printed at startup. Compilation warnings are fatal;
both a zero process exit and a completion marker are required for a pass.

## Compatibility with the integrated pipeline

The current ALU has separate `br_rs1_i` and `br_rs2_i` comparison inputs. The
standalone test drives these with the register operands while driving the normal
ALU inputs with PC and offset for branch-target calculation. This verifies that
comparison data and target arithmetic are independent.

`brtaken_o` reports conditional-branch direction. JAL and JALR are recognized
separately by the core's next-PC/recovery logic. The standalone jump checks
therefore expect `brtaken_o == 0` and check the ALU target calculation. The full
core programs retain checks of the architectural JAL/JALR link and target,
including JALR low-bit masking.

The core test waits for an accepted, valid ECALL to reach Writeback before
checking x10. Stalls hold acceptance; flushes squash wrong-path ECALLs. Seeing an
ECALL in Fetch is too early to check the preceding instruction's register result.

Coverage remains 46 standalone ALU cases and the original 35 core programs: six
branch conditions, signed and unsigned operands, immediate shifts, store/load,
JAL and JALR. Program images and expected values are unchanged. Simulation RAM is
4 KiB; these focused programs do not use the stack.

## Historical diagnosis files

`changes.diff`, `fixes.json` and `apply_fixes.py` describe an earlier single-cycle
snapshot from commit `2b06548`. That diagnosis covered branch operand selection,
store data, SRAI decoding and sequential-PC integration. Its guarded installer
is retained as historical evidence and is never invoked by the current runner.
The current pipelined hardware already incorporates subsequent integration and
forwarding work; these regression updates change test code only.
