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

