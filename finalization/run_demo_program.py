#!/usr/bin/env python3
"""Run a small bare-metal RV32I C program or flat binary on the final core."""

import argparse
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'verif'))
from run_competition_benchmarks import build, prepare, simulate
from rv32i_reference import BASE, MEMORY_BYTES, execute


LINKER_SCRIPT = '''
OUTPUT_ARCH(riscv)
ENTRY(main)
SECTIONS {
    . = 0x01000000;
    .text : { KEEP(*(.text.startup.main)) KEEP(*(.text.main)) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.* .srodata .srodata.*) }
    .data : { *(.data .data.* .sdata .sdata.*) }
    .bss (NOLOAD) : { *(.bss .bss.* .sbss .sbss.*) *(COMMON) }
}
ASSERT(main == 0x01000000, "main must start at the core reset PC")
'''


def compile_c(source, work, prefix):
    compiler = prefix + 'gcc'
    objcopy = prefix + 'objcopy'
    if not shutil.which(compiler) or not shutil.which(objcopy):
        raise ValueError(f'Need {compiler} and {objcopy}. Use --prefix to select the installed toolchain.')
    script = work/'demo.ld'
    script.write_text(LINKER_SCRIPT)
    elf, image = work/'demo.elf', work/'demo.bin'
    subprocess.run([
        compiler, '-march=rv32i', '-mabi=ilp32', '-mno-relax', '-msmall-data-limit=0',
        '-O1', '-ffreestanding', '-ffunction-sections', '-fno-builtin', '-fno-pic',
        '-fno-pie', '-fno-stack-protector', '-nostdlib', '-static',
        '-Wl,--build-id=none,--no-relax', '-T', str(script), '-o', str(elf), str(source),
    ], check=True)
    entry, = struct.unpack_from('<I', elf.read_bytes(), 24)
    if entry != BASE:
        raise ValueError(f'Wrong ELF entry 0x{entry:08x}')
    subprocess.run([objcopy, '-O', 'binary', str(elf), str(image)], check=True)
    return image.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--source', type=Path, help='Freestanding C file whose main returns 1 on success')
    inputs.add_argument('--image', type=Path, help='Flat little-endian binary linked at 0x01000000')
    parser.add_argument('--prefix', default='riscv64-unknown-elf-', help='Prefix of the GNU cross compiler and objcopy')
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix='eecs4201-demo-program-') as directory:
            work = Path(directory)
            image = compile_c(args.source.resolve(), work, args.prefix) if args.source else args.image.read_bytes()
            if len(image) > 4000:
                raise ValueError('Image exceeds the core simulation loader limit of 4000 bytes')
            image += bytes(-len(image) % 4)
            reference = execute(image, max_instructions=20000)
            if reference.registers[10] != 1:
                raise ValueError(f'Expected main to return 1, reference returned {reference.registers[10]}')
            config = {'gshare_index_width': 8, 'gshare_entries': 256, 'ghr_bits': 8,
                      'bimodal_entries': 256, 'btb_entries': 256, 'chooser_entries': 64,
                      'memory_bytes': MEMORY_BYTES}
            binary = build(work, 8, 8, 256)
            case = {'image': image, 'reference': reference}
            result = simulate(binary, prepare(case, work/'case'), case, 3, config)
            print(f"PASS tournament | cycles={result['cycles']} retired={result['retired_instructions']} "
                  f"CPI={result['cpi']:.4f} a0={result['a0']}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
