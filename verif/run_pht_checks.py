#!/usr/bin/env python3
"""Build and run standalone PHT checks at multiple table sizes."""

from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]

    with tempfile.TemporaryDirectory(
        prefix="eecs4201-pht-"
    ) as directory:
        temporary = Path(directory)

        shutil.copyfile(
            root / "code/pht.sv",
            temporary / "pht.sv",
        )
        shutil.copyfile(
            root / "verif/pht_tb.sv",
            temporary / "pht_tb.sv",
        )

        for width in (6, 8):
            build_directory = f"obj_{width}"

            command = [
                "verilator",
                "--binary",
                "--timing",
                "--timescale",
                "1ns/1ps",
                "--top-module",
                "pht_tb",
                f"-GINDEX_WIDTH={width}",
                "--Mdir",
                build_directory,
                "pht.sv",
                "pht_tb.sv",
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
                f"Build diagnostics, width {width}:",
                build.stderr.strip() or "none",
                flush=True,
            )

            result = subprocess.run(
                [
                    str(
                        temporary
                        / build_directory
                        / "Vpht_tb"
                    )
                ],
                cwd=temporary,
                capture_output=True,
                text=True,
                timeout=60,
            )

            print(result.stdout, end="", flush=True)

            if (
                result.returncode != 0
                or "PASS PHT:" not in result.stdout
            ):
                raise SystemExit(
                    result.stderr or "PHT simulation failed"
                )


if __name__ == "__main__":
    main()