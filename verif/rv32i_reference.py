#!/usr/bin/env python3
"""Small sequential RV32I oracle for the supplied bare-metal benchmark images.

Starts at 0x01000000 with x1=0 and x2=0x01100000, matching the core's reset.
Supports aligned RV32I integer/memory/control instructions and optional ECALL
termination for checking the supplied ISA tests. No pipeline/predictor model.
"""
from dataclasses import dataclass
import struct

BASE = 0x01000000
MEMORY_BYTES = 1 << 20
MASK = (1 << 32) - 1


def signed(value, width=32):
    value &= (1 << width)-1
    return value - (1 << width) if value & (1 << (width-1)) else value


@dataclass
class Execution:
    registers: list
    memory: bytearray
    trace: list
    counts: dict
    stop_pc: int


def execute(image, *, termination='return', max_instructions=100000):
    if len(image) > MEMORY_BYTES or len(image) % 4:
        raise ValueError('Image must contain aligned words within the 1 MiB RAM')
    if termination not in ('return', 'ecall'):
        raise ValueError('Unknown termination convention')
    memory = bytearray(MEMORY_BYTES)
    memory[:len(image)] = image
    registers = [0] * 32
    registers[2] = BASE + MEMORY_BYTES
    pc = BASE
    trace = []
    counts = {name: 0 for name in ('branches', 'taken', 'jal', 'jalr', 'loads', 'stores')}

    def index(address, size):
        if address % size or not BASE <= address <= BASE + MEMORY_BYTES - size:
            raise ValueError(f'Unaligned/out-of-range access PC=0x{pc:08x} address=0x{address:08x} size={size}')
        return address-BASE

    for _ in range(max_instructions):
        instruction = int.from_bytes(memory[index(pc, 4):index(pc, 4)+4], 'little')
        opcode = instruction & 0x7f
        rd, funct3 = (instruction >> 7) & 31, (instruction >> 12) & 7
        rs1, rs2, funct7 = (instruction >> 15) & 31, (instruction >> 20) & 31, instruction >> 25
        a, b = registers[rs1], registers[rs2]
        immediate = signed(instruction >> 20, 12)
        next_pc, destination, value = (pc + 4) & MASK, 0, 0
        stop_ecall = False
        if opcode == 0x37:
            destination, value = rd, instruction & 0xfffff000
        elif opcode == 0x17:
            destination, value = rd, pc + (instruction & 0xfffff000)
        elif opcode == 0x6f:
            offset = ((instruction >> 31) << 20 | ((instruction >> 12) & 255) << 12 |
                      ((instruction >> 20) & 1) << 11 | ((instruction >> 21) & 1023) << 1)
            destination, value = rd, pc + 4
            next_pc = (pc + signed(offset, 21)) & MASK
            counts['jal'] += 1
        elif opcode == 0x67 and funct3 == 0:
            destination, value = rd, pc + 4
            next_pc = ((a + immediate) & MASK) & ~1
            counts['jalr'] += 1
        elif opcode == 0x63:
            offset = ((instruction >> 31) << 12 | ((instruction >> 7) & 1) << 11 |
                      ((instruction >> 25) & 63) << 5 | ((instruction >> 8) & 15) << 1)
            outcomes = {0: a == b, 1: a != b, 4: signed(a) < signed(b),
                        5: signed(a) >= signed(b), 6: a < b, 7: a >= b}
            if funct3 not in outcomes:
                raise ValueError('Unsupported branch encoding')
            taken = outcomes[funct3]
            counts['branches'] += 1
            counts['taken'] += int(taken)
            if taken:
                next_pc = (pc + signed(offset, 13)) & MASK
        elif opcode == 0x03:
            sizes = {0: 1, 1: 2, 2: 4, 4: 1, 5: 2}
            if funct3 not in sizes:
                raise ValueError('Unsupported load encoding')
            size = sizes[funct3]
            address = (a + immediate) & MASK
            start = index(address, size)
            value = int.from_bytes(memory[start:start+size], 'little')
            if funct3 in (0, 1):
                value = signed(value, 8*size)
            destination = rd
            counts['loads'] += 1
        elif opcode == 0x23:
            if funct3 not in (0, 1, 2):
                raise ValueError('Unsupported store encoding')
            size = 1 << funct3
            offset = signed(((instruction >> 25) << 5) | ((instruction >> 7) & 31), 12)
            start = index((a + offset) & MASK, size)
            memory[start:start+size] = (b & ((1 << (8*size))-1)).to_bytes(size, 'little')
            counts['stores'] += 1
        elif opcode == 0x13:
            destination = rd
            if funct3 == 0: value = a + immediate
            elif funct3 == 2: value = int(signed(a) < immediate)
            elif funct3 == 3: value = int(a < (immediate & MASK))
            elif funct3 == 4: value = a ^ (immediate & MASK)
            elif funct3 == 6: value = a | (immediate & MASK)
            elif funct3 == 7: value = a & (immediate & MASK)
            elif funct3 == 1 and funct7 == 0: value = a << rs2
            elif funct3 == 5 and funct7 in (0, 0x20): value = (signed(a) if funct7 else a) >> rs2
            else: raise ValueError('Unsupported immediate ALU encoding')
        elif opcode == 0x33:
            destination = rd
            if funct3 == 0 and funct7 in (0, 0x20): value = a-b if funct7 else a+b
            elif funct3 == 5 and funct7 in (0, 0x20): value = (signed(a) if funct7 else a) >> (b & 31)
            elif funct7 == 0:
                if funct3 == 1: value = a << (b & 31)
                elif funct3 == 2: value = int(signed(a) < signed(b))
                elif funct3 == 3: value = int(a < b)
                elif funct3 == 4: value = a ^ b
                elif funct3 == 6: value = a | b
                elif funct3 == 7: value = a & b
                else: raise ValueError('Unsupported register ALU encoding')
            else: raise ValueError('Unsupported register ALU encoding')
        elif opcode == 0x0f and funct3 == 0:
            pass  # Sequential model: FENCE has no outstanding memory operations.
        elif instruction == 0x73 and termination == 'ecall':
            stop_ecall = True
        else:
            raise ValueError(f'Unsupported instruction PC=0x{pc:08x} instruction=0x{instruction:08x}')
        value &= MASK
        if destination:
            registers[destination] = value
        else:
            value = 0
        # PC, instruction, architectural destination and result at Writeback.
        trace.append(pc << 96 | instruction << 64 | destination << 32 | value)
        if stop_ecall or (termination == 'return' and next_pc == 0):
            if termination == 'return' and instruction != 0x00008067:
                raise ValueError('Execution reached zero without a conventional return')
            return Execution(registers, memory, trace, counts, pc)
        pc = next_pc
    raise ValueError(f'Reference exceeded {max_instructions} instructions')


def verify_elf_image(elf, image):
    """Require one RV32 little-endian PT_LOAD identical to the provided .bin."""
    if len(elf) < 52:
        raise ValueError('Truncated ELF header')
    header = struct.unpack_from('<16sHHIIIIIHHHHHH', elf)
    if (header[0][:7] != b'\x7fELF\x01\x01\x01' or header[1] != 2 or
            header[2] != 243 or header[4] != BASE or header[9] != 32 or header[10] != 1):
        raise ValueError('Unexpected executable format/entry/segment layout')
    segment = struct.unpack_from('<8I', elf, header[5])
    kind, offset, virtual, physical, file_size, memory_size, flags, _ = segment
    if (kind != 1 or virtual != BASE or physical != BASE or file_size != len(image) or
            memory_size != len(image) or not flags & 1 or elf[offset:offset+file_size] != image):
        raise ValueError('ELF loadable bytes differ from the supplied binary')
