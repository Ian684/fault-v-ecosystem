"""Independent decoder for ADR-0032 trace v1, H2T-1 (M only)."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Event:
    order: int
    pc: int
    insn: int
    priv: int
    rd: int
    value: int
    addr: int
    rmask: int
    wmask: int
    rdata: int
    wdata: int
    trap: int
    cause: int
    epc: int
    tval: int
    irq: int
    irq_cause: int
    mfvhalt: int
    writes: tuple[tuple[int, int], ...]


def parse_trace(text):
    events = []
    for n, line in enumerate(text.splitlines()):
        try:
            e = decode(line)
            if e.order != n:
                raise ValueError('non-contiguous order')
            events.append(e)
        except ValueError as exc:
            raise ValueError(f'line {n+1}: {exc}') from exc
    if not events:
        raise ValueError('empty trace')
    return events


def decode(line):
    fields = line.split()
    if len(fields) != 19:
        raise ValueError('expected 19 fields')
    numbers = []
    for i, s in enumerate(fields[:-1]):
        decimal = i in (0, 4)
        width = 1 if i in (3, 7, 8, 11, 15, 17) else 8
        if not re.fullmatch('[0-9]+' if decimal else f'[0-9a-fA-F]{{{width}}}', s):
            raise ValueError(f'bad field {i+1}: {s}')
        numbers.append(int(s, 10 if decimal else 16))
    writes = []
    if fields[-1] != '-':
        for pair in fields[-1].split(','):
            if not re.fullmatch('[0-9a-fA-F]{3}=[0-9a-fA-F]{8}', pair):
                raise ValueError('bad CSR pair')
            writes.append(tuple(int(x, 16) for x in pair.split('=')))
    e = Event(*numbers, tuple(writes))
    if e.priv != 3 or e.rd > 31 or (not e.rd and e.value) or max(e.trap, e.irq, e.mfvhalt) > 1:
        raise ValueError('privilege, register or flag')
    if (e.addr % 4 or (e.rmask and e.wmask) or (not e.rmask and e.rdata)
            or (not e.wmask and e.wdata) or (not (e.rmask or e.wmask) and e.addr)):
        raise ValueError('memory fields')
    if e.irq:
        if (e.trap or e.insn or e.cause or e.tval or e.mfvhalt or not e.irq_cause >> 31):
            raise ValueError('IRQ encoding')
    elif e.irq_cause or e.cause >> 31 or (not e.trap and (e.cause or e.epc or e.tval)):
        raise ValueError('unused trap fields')
    if e.trap or e.irq:
        if e.rd or e.rmask or e.wmask or e.pc != e.epc or (e.cause == 1 and e.insn):
            raise ValueError('imprecise entry')
        if e.mfvhalt:
            if writes:
                raise ValueError('CSR writes on halt')
        elif (len(writes) != 4 or writes[:3] != [(0x341, e.epc), (0x342, e.cause or e.irq_cause),
                                                (0x343, e.tval)] or writes[3][0] != 0x300):
            raise ValueError('entry CSR list')
    elif len(writes) > 1:
        raise ValueError('extra CSR writes')
    return e
