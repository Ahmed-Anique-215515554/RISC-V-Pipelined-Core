# EECS-4201-project

This is the starter code for YorkU's EECS 4201 course project that progressively builds a fully-pipelined 5-staged in-order RISC-V core that supports the RV32I instruction set.
SystemVerilog is the hardware descriptive language (HDL) used to implement the core.

## Project structure
There are three main directories: `code`, `verif` and `synthesis`.
The `code` directory houses the main hardware logic design, the `verif` holds the build scripts and sample tests to verify and simulate your design, and the `synthesis` holds the synthesis scripts and cell library.

## Code structure
The following files are present in the `code` directory:
- `rv_core.sv`: This is the top level design that instantiates all the logic modules. The top level design is called `rv_core`
- `fetch.sv`: Implements the fetch stage logic
- `decode.sv`: Implements the decode stage logic
- `igen.sv`: Implements the immediate value generator logic
- `control.sv`: Implements the control path.
- `branch_control.sv`: Implements the branching control path
- `execute.sv`: Implements the execute stage (ALU implementation)
- `memory.sv`: Top level memory stage that instantiates `memory_controller` and `main_memory`
- `memory_controller.sv`: Implements the memory controller logic that interfaces with the main memory
- `main_memory.sv`: Implements the memory module
- `register_file.sv`: Implements the register file data path component
- `writeback.sv`: Implements the writeback stage
- `stall_flush_logic.sv`: Implements the stall and flush logic

## Synthesis
You will synthesis your design using a 130nm library provided by Skywater + Google. To run the synthesis, in a terminal on the EA machine, invoke the librelane suite of EDA tools by executing `librelane`. This will open a nix-shell. After that invoke `yosys synthesis/synthesis.ys`. yosys will run a series of hardware optimizations and do a technology mapping against the 130nm library and generate a report. 

## Getting started
Note that the below steps assume a linux environment with ModelSim or Verilator installed.

### Step 0: Setup your workstation
You will need a workstation (duh) to do the project. You may either use your personal computer or use one of the linux remote machines [EA machines](https://remotelab.eecs.yorku.ca/#/) provided by the department. We will use  [Verilator](https://verilator.org/) to build and simulate the design and use [gtkwave](https://gtkwave.sourceforge.net/) to view the VCD waveforms. Both of these are available on the EA machines.

The below steps have been tested on a EA linux machine provided by the department and on a personal linux workstation. If you would like to develop on a windows system, then you will have to develop your own scripts and methodologies to load and test your designs.

### Step 1: Get the starter code
------------------------------------

### Step 2: Check your environment
------------------------------------

Open a terminal and execute the following:
- `verilator --version` : This should return a string displaying the verilator version
- `gtkwave --version`: This should return a string displaying the gtkwave version

### Step 3: Compiling the code
------------------------------------
- In the current directory, invoke the following command to build your hardware model using verilator: `make compile-tb -C verif/`.
  This will compile your hardware design and output any syntax or hardware design bugs. Pay close attention to the errors.
  I recommend to use `make compile-tb WARN=1 -C verif/` and pay close attention to the warnings.

- Once the design is compiled, you can invoke the following command to run the sample testbench using `make tb-template_tb -C verif/`
- You can also run your design on a test benchmark by invoking the following command: `make run -C verif/ TEST_DIR=test-bmarks TEST=test1`.
  If you want to run all the benchmarks in a directory, do not include the `TEST` command line argument

## Step 4: Testing the code


### Complete Stage 4 verification

Run `python3 verif/run_stage4_checks.py` to execute twelve suites: PHT, bimodal and
chooser components, LH6 ALU/core checks, BTB, gshare, forwarding, pipeline programs, reset, all supplied
instruction benchmarks, the default tournament benchmarks, the negative case and the ten competition programs.
Use `python3 verif/run_stage4_checks.py --include-studies` to include both size
sweeps as well, for fourteen suites in total. The negative benchmark must demonstrate
the expected slowdown; ordinary architectural checks remain mandatory.

Each run creates a fresh folder below `../stage4-verification-results/`. It saves
one log per suite, benchmark JSON files and `summary.json`, including the source
fingerprint, Git revision when available, tool versions, exit codes and timings.
Existing results are preserved. The command stops on the first failure, timeout
or interruption, exits nonzero, and marks remaining suites as `not_run`.
Simulation and compile processes share the per-suite time limit (900 seconds by
default); timed-out process groups are stopped.

Options:

- `--list` prints the selected suites without running them.
- `--suite direction-components` runs just the bimodal/chooser tests; repeat
  `--suite` to select more suites.
- `--output-dir PATH` chooses the parent folder for new result folders.
- `--timeout-seconds N` changes the maximum time per suite.

The component tests can also be run directly with
`python3 verif/run_direction_predictor_checks.py`. They verify both successful
simulation completion and the testbench's pass marker.

The GitHub workflow in `.github/workflows/stage4-verification.yml` runs all fourteen
suites on pull requests into `main`, pushes to `main`, and manual dispatch. It
builds the fixed Verilator 5.050 release and uploads logs and JSON measurements
on success or failure. References: [Verilator installation](https://verilator.org/guide/latest/install.html),
[GitHub workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax).
A local pass does not establish that the hosted workflow has run successfully;
check its result in GitHub after pushing the workflow.

These commands cover simulation correctness and synthetic performance. Crimson
synthesis/latch checks and full-size technology mapping/timing remain separate checks. Competition benchmark results use the documented local
measurement window; the DOMjudge Perf scoring formula is unconfirmed.

### LH6 focused regression checks

Run `python3 verif/lh6-checks/run_checks.py` for 46 ALU cases and the original
35 directed programs. These checks use the integrated ALU's separate branch
comparison ports and wait for valid ECALL completion in Writeback. The historical
single-cycle installer in that directory is separate from the runner. The `lh6`
suite is included in the complete Stage 4 command and GitHub workflow.

### Supplied pipeline regression programs

Run `python3 verif/run_pipeline_checks.py --all` or
`make -C verif run-all TEST_DIR=pipeline_tests`.
For one program, use `make -C verif run TEST_DIR=pipeline_tests TEST=load-use-stall`.
The runner uses `verif/pipeline_expectations.json` to check all registers and
specified RAM words after an accepted ECALL reaches Writeback. Each program has
its own expected results; these tests do not use `x1 == 1` as a universal marker.

### Integrated predictor performance comparisons

Run `python3 verif/run_tournament_benchmarks.py --output tournament-results.json`.
The runner first validates the counters with five hand-counted programs, then
compares static not-taken, bimodal, gshare, and tournament prediction on six
identical workloads. The same MX/WX/WM forwarding and BTB are used in every mode.

CPI is cycles divided by valid instructions entering Writeback, including real
NOPs and the final ECALL. Squashed instructions and inserted bubbles are excluded
from the instruction count. The measurement includes three pipeline-fill cycles
per run; aggregate CPI uses summed cycles divided by summed instructions.
`stalls` and `flush_cycles` count asserted control-signal cycles, while
`stall_bubble_cycles` and `flush_bubble_cycles` count lost Writeback instruction
slots. These programs verify two flush bubbles per recovery and check that
instructions, fill, stall bubbles, and flush bubbles account for every cycle.
JSON results include the configuration, source fingerprints, counter checks,
and measurements. These synthetic comparisons use 4 KiB simulated RAM and do
not establish hardware clock speed, mapped area, or competition-suite results.

### Supplied competition-program evaluation

Run `python3 verif/run_competition_benchmarks.py --output competition-results.json`.
The professor-provided [competition source archive](https://eclass.yorku.ca/mod/resource/view.php?id=4566921)
(`full-bmarks.zip`) is preserved in
`verif/tests/competition/`, with SHA-256 provenance for its seventy original
files. The runner verifies the archive, ELF loadable bytes and supplied hex images
before using the ten prebuilt binaries unchanged. Recompilation is unnecessary;
the archive does not include the `pass_fail.h` header referenced by the C sources.

Each program is compared in static NT, bimodal, gshare and native tournament
modes with identical MX/WX/WM forwarding, predictors and the full 1 MiB simulated
RAM. A sequential RV32I reference first passes the 38 supplied ISA self-checks,
then produces a trace and expected state for each program. The testbench checks
every retiring PC/instruction/register result, all final registers and the entire
RAM, and requires the original program's return value `a0 == 1`.

The measurement starts on the first active edge after reset and ends when the
final return from `main` enters Writeback. It includes that return instruction
and three fill cycles. The final return redirects to zero, but its younger flush
bubbles occur after the measurement ends. Therefore `flush_cycles` includes one
terminal redirect per program, while `flush_bubble_cycles` excludes its two
out-of-window bubbles. Six hand-counted calibrations check this boundary, real
NOP retirement, load stalls, WM forwarding and wrong-path return squashing.

Conditional recoveries, JAL/JALR recoveries and load/store counts are separate.
The runner verifies identical instruction/stall/call/return work between modes
and checks that cycle differences equal twice the change in conditional
recoveries. Aggregate CPI is summed cycles divided by summed instructions.
**This is a documented local evaluation of the supplied programs; the email does
not define the DOMjudge Perf formula or its start/stop convention.**

`--test NAME` and `--mode MODE` select subsets (static NT is always included as
the baseline). `--gshare-index-width`, `--history-bits` and `--btb-entries` allow
controlled studies; defaults remain PHT256/H8/BTB256, bimodal256 and chooser64.
The original synthetic positive, negative and size-study results stay separate.

### Negative branch-prediction benchmark

Run `python3 verif/run_negative_branch_benchmark.py --require-slowdown --output negative-branch-results.json`.
This separate stress program uses a fixed xorshift32 input (seed `0x4201beef`,
nominal taken probability 3/8), 64 unrolled pattern-branch sites, and eight loop
iterations. Each mode executes the same 512 pattern branches and eight loop
branches from reset. Unrolling limits the predictable loop's contribution so
additional false-taken predictions can outweigh the recoveries avoided on taken
branches. This is a deliberate negative case, not a representative workload or
a claim of the absolute worst case. It leaves the original six-workload totals
separate and directly comparable with earlier reports.

The runner checks all registers, expected instruction/branch counts, and cycle
accounting, and reports effective false-taken and false-not-taken recoveries.
It verifies that extra cycles equal twice the change in recoveries. JSON output
includes the seed, exact outcome bits, program-image hash, source fingerprints,
configuration and all four modes. Positive `cycle_slowdown_pct` means worse than
static not-taken. `--require-slowdown` fails if tournament is not slower, while
ordinary correctness checks remain mandatory in every run. `--seed` can replay
other inputs, whose performance effect must be measured separately.

### Independent gshare table-size and history-length evaluation

The core exposes `GSHARE_INDEX_WIDTH` and `GSHARE_HISTORY_WIDTH`; the gshare
module exposes `INDEX_WIDTH` and `HISTORY_WIDTH`. Defaults remain eight/eight,
giving 256 PHT entries and an eight-bit GHR. Supported history lengths are
one through the index width. Shorter histories are zero-extended into the XOR;
the prediction-time index still travels through the pipeline for training.

Run `python3 verif/run_gshare_checks.py` for eight reference-model configurations
including history wraparound, zero-extension, saved-index training, reset, and
disabled updates, followed by the existing predictor pipeline tests.
Run `python3 verif/run_predictor_size_sweep.py --output predictor-size-results.json`
for two controlled comparisons:

- 64, 128, and 256 entries with history fixed at four bits.
- Two, four, and eight history bits with table size fixed at 256 entries.

Five unique configurations each run five counter checks and all four prediction
modes on the six original workloads plus the negative workload: 140 comparisons
and 25 counter checks. All inputs are generated once and replayed unchanged.
Bimodal/BTB entries stay at 256 and chooser entries at 64. Static not-taken and
bimodal results must remain identical across the gshare configurations.
Positive-suite totals and negative-case results are reported separately.
Gshare storage bits include PHT counters and the GHR, excluding pipeline metadata
and other predictors; they do not measure mapped area or clock speed. The runner
records results without changing the default hardware configuration.


### BTB capacity and direct-mapped replacement evaluation

The core exposes `BTB_ENTRIES`, defaulting to 256. Use a power of two with at
least two entries and one tag bit. The existing policy is direct mapped: each
PC index has one slot, and a resolved taken conditional branch overwrites that
slot's valid bit, tag and target. There is no choice of victim among ways and
therefore no LRU state. This evaluation retains that policy and hardware default.

Run `python3 verif/run_btb_checks.py` for the original seven tests, independent
reference checks at 64/128/256 entries (2,916 total steps), and rejection of an
invalid 96-entry configuration. Checks cover every slot, same-index tag
replacement, target updates, independent lookup/update PCs, disabled writes and
reset priority.

Run `python3 verif/run_btb_size_sweep.py --output btb-size-results.json` to compare
64/128/256 BTB entries with gshare fixed at 256 entries/eight history bits,
bimodal at 256 and chooser at 64. MX/WX/WM forwarding remains enabled. Each size
runs five counter checks and all four prediction modes on the six positive
programs, the existing negative program and four branch-pair layouts: 132
comparisons and 15 counter checks. Positive, negative and collision-stress
results remain separate. Inputs are identical across configurations and modes.

The pair layouts separate two repeatedly taken branch PCs by 64/256/512/1024
bytes. A pair collides when its separation in words is a multiple of BTB entries.
The runner checks hand-counted misses and replacements for this geometry; the
full-core monitor also checks every Fetch lookup and taken-branch update against
an independent model storing complete aligned PCs and targets. Static NT
performance must stay unchanged across BTB sizes.

A BTB miss is counted for any resolved conditional branch, even if direction
was not-taken. An **empty miss** has an invalid slot at lookup; a **conflict miss**
has a valid slot containing another PC. These labels do not distinguish capacity
misses using a fully associative reference. A **target-miss recovery** requires
actual taken, raw direction predicted taken, and a BTB miss; recoveries caused
by a raw not-taken prediction are counted separately. Replacement counts refer
to taken-branch updates that overwrite another PC.

Storage cost includes valid/tag/32-bit-target bits only: 3,648/7,168/14,080 bits
for 64/128/256 entries. It excludes pipeline metadata and logic and does not
measure mapped area or timing. These synthetic layouts demonstrate collision
sensitivity; they do not select a universally best capacity or establish
competition-suite performance.

------------------------------------
- You **must** write your own testbenches (TB) to test your design. A sample TB is available for you to extend in `verif/template_tb.sv`.
- I strongly suggest first checking your logic using custom TBs and corresponding waveforms using gtkwave and then running the sample benchmarks in `verif/tests`
- On running a benchmark in `verif/tests`, one of three outputs are possible:
     - `Test Passed`: Your design successfully passed the test
     - `Test Failed`: Your design failed the test
     - `Simulation TIMEOUT`: Your test took a long time to execute on the hardware

- For the `Test Failed` and `Simulation TIMEOUT` cases, you can open the waveforms located in the `Sim` directory using `gtkwave Sim/<name of .vcd file>`.

### Step 5: Submitting code to eclass
------------------------------------
- After you have verified your design, zip up the `code/` directory and submit on eclass.

### Acknowledgements
------------------------------------
Many thanks to the Fall 2025 students of EECS 4201 who caught bugs and suggested improvements to this project (Hussein, Salwan, Abdulbasit, Minhyeok, Areeba, Nitant, Anthony, Vikram, Steven, Cheuk, Clarence, Patrick, Dylan, Aadi, Paavan, Harman, Arnav, Salim, Salman, Manya, Artin, Yousif, Anagha, Kiet, Colin, Kaibin, Jackie, Quardin, Mavra, Kosy, Kanwarpartap, Paramkumar, Mateo, Taha, Sara, Abdullah, Ariana, and Erwin).

