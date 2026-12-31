"""Assemble instructions for the Exp4-Immediate Multisim data path."""

import argparse
import re
import sys
from pathlib import Path

IDLE = 0x00010C8B
IMM_SHIFT = 19
ALU_MASK = 0x0003F000
REGISTER_CLOCKS = {"DR1": 2, "DR2": 4, "GR1": 6, "GR2": 9}
DESTINATION_GATES = {"DR1": 1, "DR2": 3}
GENERAL_SOURCES = {"GR1": 7, "GR2": 10}
ALU_GATE = 11

# Each tuple has the 74LS181 levels (M, S3..S0, CN).
BINARY_ALU = {
    "AND": (1, 0xB, 1),
    "OR": (1, 0xE, 1),
    "XOR": (1, 0x6, 1),
    "XNOR": (1, 0x9, 1),
    "NAND": (1, 0x4, 1),
    "NOR": (1, 0x1, 1),
    "ANDN": (1, 0x7, 1),
    "ORN": (1, 0xD, 1),
    "ANDNA": (1, 0x2, 1),
    "ORNA": (1, 0x8, 1),
    "ADD": (0, 0x9, 1),
    "ADD1": (0, 0x9, 0),
    "SUB": (0, 0x6, 0),
    "SUB1": (0, 0x6, 1),
}
A_ONLY_ALU = {
    "INC": (0, 0x0, 0),
    "DEC": (0, 0xF, 1),
    "SHL": (0, 0xC, 1),
    "SHL1": (0, 0xC, 0),
}
PASS_ALU = {"DR1": (1, 0xF, 1), "DR2": (1, 0xA, 1)}
NOT_ALU = {"DR1": (1, 0x0, 1), "DR2": (1, 0x5, 1)}


def select_alu(controls):
    mode, select, carry_n = controls
    return (IDLE & ~ALU_MASK) | (mode << 17) | (carry_n << 16) | (select << 12)


def register(value, allowed, role):
    if value not in allowed:
        raise ValueError(f"{role}须为 {'、'.join(allowed)}")
    return value


def instruction(line):
    opcode, _, operand_text = line.partition(" ")
    operands = [value.strip() for value in operand_text.split(",")]
    binary = opcode in BINARY_ALU
    if opcode not in ("LOAD", "MOV", "NOT") and not binary and opcode not in A_ONLY_ALU:
        raise ValueError(f"未知指令 {opcode}")
    expected = 3 if binary else 2
    if len(operands) != expected or not all(operands):
        raise ValueError(f"{opcode} 需要 {expected} 个逗号分隔的操作数")
    dest = register(operands[0], REGISTER_CLOCKS, "目标寄存器")
    source = operands[1]
    if opcode == "LOAD":
        if not re.fullmatch(r"0X[0-9A-F]{2}", source):
            raise ValueError("立即数须写成 0x 加两位十六进制数字，例如 0x0A 或 0xD6")
        value = int(source, 16)
        setup, gate = IDLE | (value << IMM_SHIFT), 0
    elif opcode == "MOV":
        register(source, REGISTER_CLOCKS, "源寄存器")
        if source == dest:
            raise ValueError("MOV 的源与目标须不同")
        if source in GENERAL_SOURCES:
            setup, gate = IDLE, GENERAL_SOURCES[source]
        else:
            setup, gate = select_alu(PASS_ALU[source]), ALU_GATE
    elif opcode == "NOT":
        register(source, NOT_ALU, "源寄存器")
        setup, gate = select_alu(NOT_ALU[source]), ALU_GATE
    elif binary:
        if operands[1:] != ["DR1", "DR2"]:
            raise ValueError(f"{opcode} 的两个输入依次为 DR1、DR2")
        setup, gate = select_alu(BINARY_ALU[opcode]), ALU_GATE
    else:
        register(source, ("DR1",), "源寄存器")
        setup, gate = select_alu(A_ONLY_ALU[opcode]), ALU_GATE

    active = setup & ~(1 << gate)
    if dest in DESTINATION_GATES:
        active &= ~(1 << DESTINATION_GATES[dest])
    pulse = active | (1 << REGISTER_CLOCKS[dest])
    return [setup, active, pulse, active, setup]


def assemble(source):
    words = [IDLE]
    for line_no, raw in enumerate(source.splitlines(), 1):
        line = raw.partition(";")[0].strip().upper()
        if not line:
            continue
        fields = line.split(maxsplit=1)
        try:
            sequence = instruction(" ".join(fields))
        except ValueError as exc:
            raise ValueError(f"第 {line_no} 行，{exc}") from exc
        words.extend(sequence)
    if len(words) == 1:
        raise ValueError("汇编文件没有指令")
    return words


def digital_pattern(words):
    final_address = len(words) - 1
    if not 0 <= final_address <= 0xFFFF:
        raise ValueError("控制字数量超出 DP 文件的四位十六进制地址范围")
    data = "\n".join(f"{word:08X}" for word in words)
    return f"Data:\n{data}\nInitial:\n0000\nFinal:\n{final_address:04X}\n"


def main():
    parser = argparse.ArgumentParser(description="汇编实验四程序并生成 Multisim 字发生器控制字")
    parser.add_argument("source", type=Path, help="汇编源文件")
    parser.add_argument("-o", "--output", type=Path, help="字发生器 DP 文件，默认使用 .dp 后缀")
    parser.add_argument("--template", type=Path, help="带立即数输入的 Exp4-Immediate.ms14")
    parser.add_argument("--project", type=Path, help="写入控制字后的 .ms14 输出文件")
    args = parser.parse_args()
    if bool(args.template) != bool(args.project):
        parser.error("--template 与 --project 须一起给出")
    output = args.output or args.source.with_suffix(".dp")
    if output.suffix.lower() != ".dp":
        parser.error("字发生器输出文件须使用 .dp 后缀")
    if output.resolve() in {args.source.resolve(), *(p.resolve() for p in (args.template, args.project) if p)}:
        parser.error("DP 输出须与源文件和电路文件使用不同路径")
    try:
        words = assemble(args.source.read_text(encoding="utf-8-sig"))
        pattern = digital_pattern(words)
        if args.project:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from program_ms14 import program_project

            program_project(args.template, args.project, words)
        output.write_text(pattern, encoding="ascii", newline="\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{args.source.name}，{exc}\n")
    print(f"{len(words)} 个控制字 → {output}")


if __name__ == "__main__":
    main()
