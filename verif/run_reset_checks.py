#!/usr/bin/env python3
"""Check reset during a pending store, restart, and RAM retention."""
from pathlib import Path
import tempfile
from run_forwarding_checks import BASE, NOP, addi, load, lui, store
from run_gshare_checks import ROOT, build, run


def main():
    with tempfile.TemporaryDirectory(prefix='reset-checks-') as directory:
        tmp = Path(directory)
        binary = build(tmp, 'reset_tb', [ROOT/'verif/reset_tb.sv',
                       *sorted((ROOT/'code').glob('*.sv'))])
        words = [NOP] * 1000
        program = [lui(5, BASE), addi(6, 0, 99), store(5, 6, 0x400),
                   load(7, 5, 0x400), addi(8, 7, 1)]
        words[:len(program)] = program
        words[0x400//4] = 21
        image = tmp/'program.hex'
        image.write_text(''.join(f'{word:08x}\n' for word in words))
        print(run([str(binary), f'+MEM_PATH={image}']).stdout.strip())


if __name__ == '__main__':
    main()
