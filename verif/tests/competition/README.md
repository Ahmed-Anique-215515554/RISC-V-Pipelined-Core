# Professor-provided competition program archive

`full-bmarks.zip` preserves the exact archive supplied for the EECS 4201
competition source-code release. `provenance.json` records its SHA-256 hash and
the hashes of all 70 original benchmark files. The archive also contains Mac
metadata, which the runner ignores. Source bytes and prebuilt images are not
rewritten or recompiled.

Programs: BubbleSort, CheckVowel, Fibonacci, SimpleAdd, SimpleIf, SumArray, Swap,
SwapShift, fact-short and gcd. Each has C, assembly, disassembly, ELF, binary,
hex and raw representations. The C files reference `pass_fail.h`, which is not
included; the existing prebuilt images are sufficient for this evaluation.

Run from the repository root:

```sh
python3 verif/run_competition_benchmarks.py --output competition-results.json
```

The email provides sources for performance analysis but does not define an
additional Perf program, the judge's score formula, or its CPI measurement
window. Our local window and calling convention are explicit in the root README
and result JSON. We start directly at the supplied ELF entry (`main`), using the
core's normal reset state: `x1=0`, `x2=0x01100000`. Completion is the final return
to zero entering Writeback, with `a0=1`. No startup or ECALL stub is inserted.

A sequential oracle follows the [RV32I specification](https://docs.riscv.org/reference/isa/v20260120/unpriv/rv32.html).
It is tested with all 38 supplied instruction self-check programs. These
measurements are simulation cycle/CPI results, separate from mapped timing and
the DOMjudge machine's wall-clock runtime.
