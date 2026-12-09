EECS 4201 final verification and demonstration

This source candidate is based on 62d673d plus the final legacy-test compatibility
cleanup. No RTL was changed. The full fourteen-suite local command passed.
The source archive and verification summary record hashes rather than pretending
that uncommitted changes have a new Git commit ID.

Simulation, from the project root on Mac or Crimson:
    python3 verif/run_stage4_checks.py --include-studies

Short demonstration:
    python3 verif/run_stage4_checks.py --suite forwarding
    python3 verif/run_tournament_benchmarks.py

Structural synthesis on Crimson:
    librelane
    python3 finalization/run_synthesis_structure.py

The new synthesis launcher needs the Slang-enabled Yosys environment. It creates
a fresh results directory, retains the full 1 MiB RAM as memory cells, checks
structure and explicitly rejects latch cells. It also verifies that main RAM
contains 262,144 words of 32 bits. A successful structural run is not a mapped
area report, timing closure, or a routed frequency measurement. The launcher was
syntax checked locally; an actual Crimson run is still needed for this launcher.

Keep the synthesis summary.json and console.log, all simulation results, the
GitHub check, and the exact final main commit with the hand-in record.

The original synthesis/synthesis.ys expands the entire RAM into logic. Do not
start that resource-heavy flow during the five-minute presentation. Historical
1 KiB area/timing experiments do not describe the final full-size implementation.

Historical verif/lh6-checks/apply_fixes.py and changes.diff apply to an older core.
Do not run that installer on this integrated design. Use run_checks.py instead.

The Stage 5 rubric weights oral knowledge at 60% and presentation at 40%.
Rehearse the five-slide deck and demo in five minutes. Each member should be able
to explain unfamiliar RTL, stall/flush priority, prediction metadata and recovery.

Before actual submission, confirm team names and student IDs, the latest main
commit after the cleanup is merged, a green workflow for that exact revision,
the required upload location/files and the submission receipt. The supplied
marking rubrics do not specify upload packaging or the DOMjudge Perf formula.
