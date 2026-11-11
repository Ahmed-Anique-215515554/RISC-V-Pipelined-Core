#!/usr/bin/env python3
"""Run the supplied instruction benchmarks using ECALL and x3."""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--project",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )

    selection = parser.add_mutually_exclusive_group()

    selection.add_argument(
        "--test",
        help="Benchmark name, for example rv32ui-p-add",
    )

    selection.add_argument(
        "--all",
        action="store_true",
        help="Run every supplied instruction benchmark",
    )

    args = parser.parse_args()

    root = args.project.resolve()
    tests_directory = root / "verif/tests/insn-bmarks"

    if args.all:
        images = sorted(tests_directory.glob("*.x"))
    else:
        test_name = args.test or "rv32ui-p-add"
        images = [tests_directory / f"{test_name}.x"]

    if not images or any(not image.is_file() for image in images):
        raise SystemExit("Requested instruction images were not found")

    programs = {}

    for image in images:
        words = image.read_text().split()

        if not words:
            raise SystemExit(f"Empty image: {image.name}")

        if len(words) > 1000:
            raise SystemExit(
                f"{image.name} exceeds the memory loader's "
                "default LINECOUNT of 1000"
            )

        if any(
            not re.fullmatch(r"[0-9a-fA-F]{8}", word)
            for word in words
        ):
            raise SystemExit(
                f"Invalid hexadecimal word in {image.name}"
            )

        programs[image.stem] = words

    with tempfile.TemporaryDirectory(
        prefix="instruction-benchmarks-"
    ) as directory:
        temporary = Path(directory)

        shutil.copytree(root / "code", temporary / "code")

        bench = Path(__file__).with_name(
            "instruction_benchmark_tb.sv"
        )

        shutil.copyfile(bench, temporary / bench.name)

        sources = [
            str(source.relative_to(temporary))
            for source in sorted(
                (temporary / "code").glob("*.sv")
            )
        ]

        command = [
            "verilator",
            "--binary",
            "--timing",
            "--timescale",
            "1ns/1ps",
            "--top-module",
            "instruction_benchmark_tb",
            "-Icode",
            "-DMEM_DEPTH=1048576",
            "--Mdir",
            "obj",
            bench.name,
            *sources,
        ]

        build = subprocess.run(
            command,
            cwd=temporary,
            capture_output=True,
            text=True,
        )

        if build.returncode:
            raise SystemExit(build.stdout + build.stderr)

        print(
            "Build diagnostics:",
            build.stderr.strip() or "none",
            flush=True,
        )

        failures = []

        for test_name, words in programs.items():
            image = temporary / "program.hex"

            # Fill unused loader entries with NOP instructions.
            padded_words = words + [
                "00000013"
            ] * (1000 - len(words))

            image.write_text("\n".join(padded_words) + "\n")

            try:
                result = subprocess.run(
                    [
                        str(
                            temporary
                            / "obj/Vinstruction_benchmark_tb"
                        ),
                        f"+MEM_PATH={image}",
                    ],
                    cwd=temporary,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                failures.append(test_name)
                print(
                    f"FAIL {test_name}: host timeout",
                    flush=True,
                )
                continue

            metrics = re.search(
                r"RESULT (.+)",
                result.stdout,
            )

            passed = (
                result.returncode == 0
                and "BENCHMARK PASS" in result.stdout
            )

            status = "PASS" if passed else "FAIL"
            details = (
                metrics.group(1)
                if metrics
                else "No completion result"
            )

            print(
                f"{status} {test_name}: {details}",
                flush=True,
            )

            if not passed:
                failures.append(test_name)
                print(result.stdout, result.stderr)

        passed_count = len(programs) - len(failures)

        print(
            f"{passed_count}/{len(programs)} "
            "instruction benchmarks passed"
        )

        if failures:
            raise SystemExit(1)


if __name__ == "__main__":
    main()