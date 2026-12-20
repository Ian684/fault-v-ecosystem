"""Replay H2T-1 trace v1 against Spike. Invoke from Windows, with Ubuntu-D installed."""
import hashlib
import json
import re
from pathlib import Path
import subprocess
import tempfile
from dataclasses import fields, replace
from datetime import datetime, timezone
from uuid import uuid4

from h2t_trace_v1 import Event, parse_trace

ROOT = Path(__file__).resolve().parents[1]
HW = 'E:/Codex/Fault_V2_Diamond/fault-v'
PIN = '90032da62ddfd2491d4ccefc83ad03ab84bd78ea'
EX = 'v2/verify/h2t/example/'
SPIKE = '/mnt/e/Codex/fault-v-ecosystem/.tooling'


def git(*args):
    return subprocess.check_output(['git', '-c', 'safe.directory='+HW, '-C', HW, *args])


def blob(path):
    return git('show', PIN+':'+path)


def sources():
    core = 'v2/rtl/v1_zmmul_p/'
    stage = 'v2/rtl/h2t/'
    packages = [core+n+'.sv' for n in ('fault_v_pkg', 'a_stream_pkg')]
    paths = git('ls-tree', '-r', '--name-only', PIN, core).decode().splitlines()
    files = packages + [stage+n+'.sv' for n in ('h2t_csr','h2t_clint')]
    for p in paths:
        if p not in packages and p.endswith('.sv') and not p.endswith('/fault_v_soc.sv'):
            files.append(stage+Path(p).name if Path(p).stem in ('control_fsm','fault_v_cpu') else p)
    return files + ['v2/rtl/'+n+'.sv' for n in (
        'feed/fv2_dot_engine2','state/fv2_ring_chk','bounds/fv2_cert_unit','h2t/fv2_seq',
        'soc/fv2_mem','h2t/fv2_mmio','h2t/fv2_soc')] + ['final/design/macros/model.v','v2/verify/h2t/tb_core.sv']


BUILD = f"""set -eu
src={SPIKE}/spike-lf
build={SPIKE}/spike-build-lf
g++ -std=c++17 -shared -fPIC -I$build -I$src -I$src/riscv -I$src/fesvr -I$src/softfloat -I$src/disasm -I$src/fdt h2t_trace_halt.cc -o halt.so
verilator --version
riscv64-unknown-elf-gcc --version
$build/spike --help 2>&1 | head -1
verilator --binary --timing -j 6 -Wno-fatal --top-module tb_core -f files.txt >build.log 2>&1
obj_dir/Vtb_core >rtl.log
"""


def stage(work):
    paths = sources()
    for p in paths:
        (work/Path(p).name).write_bytes(blob(p))
    (work/'files.txt').write_text(''.join(Path(p).name+'\n' for p in paths), newline='\n')
    (work/'h2t_trace_halt.cc').write_bytes((ROOT/'tests/h2t_trace_halt.cc').read_bytes())
    soc = work/'fv2_soc.sv'
    data = soc.read_bytes()
    for arg in (b"sin_valid = 1'b0", b"sin_data = 32'd0"):
        if data.count(arg) != 1:
            raise ValueError(arg)
        data = data.replace(arg, arg.split()[0])
    soc.write_bytes(data)
    (work/'build.sh').write_text(BUILD, newline='\n')

BASE = 0x80000000
EBREAK = 0x00100073
FAULTS = {'ecall': 11, 'badcsr': 2, 'misload': 4, 'misstore': 6, 'illegal': 2}
TIMERS = {'timer': 150, 'late': 240}


def programs():
    lines = iter(blob(EX+'images.txt').decode().splitlines())
    images = {}
    for header in lines:
        name, size, data, limit = header.split()
        if data != '0' or limit != '3000':
            raise ValueError(header)
        images[name] = [int(next(lines), 16) for _ in range(int(size))]
    # addi -3, addi 7, mul, xor, srai, loop decrement/bne, beq skips poison
    images['alu'] = [0xffd00093, 0x00700113, 0x022081b3, 0x0030c233, 0x4011d293,
                     0xfff10113, 0xfe011ee3, 0x00010463, 0xffffffff, EBREAK]
    # Initialize a full word before subword traffic. SH/LH/LHU at +2 and SB/LBU at +1.
    images['lanes'] = [0x100000b7, 0xff100113, 0x0000a023, 0x00209123, 0x00209183,
                       0x0020d203, 0x002080a3, 0x0010c283, 0x0000a303, EBREAK]
    images['csr'] = [0x05500093] + [
        (0x340 << 20) | (1 << 15) | (f << 12) | (f+1 << 7) | 0x73
        for f in (1, 2, 3, 5, 6, 7)] + [0x34002473, EBREAK]
    images['reset'] = [0x34402573, 0x301025f3, EBREAK]
    # Direct mtvec, enable traps, skip a single fault via mepc and MRET.
    for name, fault in [('ecall', 0x73), ('badcsr', 0x7ff02273),
                        ('misload', 0x0010a203), ('misstore', 0x0020a123)]:
        code = [0x000001b7, 0x20018193, 0x30519073, 0x30046073, 0x7c00f073,
                0x100000b7, 0x00500113, fault, 0x7c00e073, EBREAK]
        images[name] = code + [0x13]*(128-len(code)) + [0x34102273, 0x00420213, 0x34121073, 0x30200073]
    # Second WFI deadline, direct vector and a different handler destination register.
    late = images['timer'].copy()
    late[1], late[8], late[-2] = 0x20018193, 0x0f010113, 0x34402673
    images['late'] = late
    return images


def relocate(code):
    words = code.copy()
    if words[0] == 0x1b7:
        words[0] |= BASE
        words[1] = 0x20018193  # Spike WARL 0x203 -> 0x201 would vector MTI to +0x21c
    for i, word in enumerate(words):
        if word == 0x100000b7:
            words[i] = 0x110000b7  # Spike UART occupies DMEM base
    return words


def prepare(work, images):
    batch = ''
    script = BUILD
    for name, code in images.items():
        batch += f'{name} {len(code)} 0 3000\n' + ''.join(f'{x:08x}\n' for x in code)
        asm = '.text\nstartcode:\n' + ''.join(f'.word 0x{x:08x}\n' for x in relocate(code))
        asm += """.org 0x1000
.globl _start
_start:
  la x31,hang
  csrw mtvec,x31
  j startcode
hang: j hang
"""
        (work/f'{name}.s').write_text(asm, newline='\n')
        budget = (TIMERS[name]+49)//50*5000+5100 if name in TIMERS else 5100 if name in FAULTS else 100
        script += f"""
riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 {name}.s -o {name}.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions={budget} -l --log-commits {name}.elf 2>{name}.spike
"""
    (work/'images.txt').write_text(batch, newline='\n')
    # Preserve Spike's original WARL behavior as a separate finding.
    raw = (work/'timer.s').read_text().replace('0x20018193', '0x20318193')
    (work/'raw.s').write_text(raw, newline='\n')
    script += '\n'.join(line.replace('timer.', 'raw.') for line in script.splitlines() if 'timer.' in line)+'\n'
    (work/'build.sh').write_text(script, newline='\n')


CAUSES = {'trap_illegal_instruction': 2, 'trap_breakpoint': 3, 'trap_load_address_misaligned': 4,
          'trap_store_address_misaligned': 6, 'trap_machine_ecall': 11, 'interrupt #7': 0x80000007}
COMMIT = re.compile(r'core\s+0:\s+(\d) 0x(\w+) \(0x(\w+)\)(.*)')
FETCH = re.compile(r'core\s+0:\s+0x(\w+) \(0x(\w+)\).*')
TRAP = re.compile(r'core\s+0: exception (.+), epc 0x(\w+)')
TVAL = re.compile(r'core\s+0:\s+tval 0x(\w+)')


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def spike_events(log):
    """Pair disassembly with commits or synchronous traps. Require the known boot path."""
    boot = iter([0x1000+i*4 for i in range(5)] + [BASE+0x1000+i*4 for i in range(4)])
    fetch = None
    lines = log.splitlines()
    for i, line in enumerate(lines):
        if i == 0 and line.startswith('warning: tohost and fromhost'):
            continue
        if m := FETCH.fullmatch(line):
            require(fetch is None, line)
            fetch = int(m[1], 16), int(m[2], 16) & 0xffffffff
        elif m := COMMIT.fullmatch(line):
            pc, word = int(m[2], 16), int(m[3], 16)
            require(fetch == (pc, word) and m[1] == '3', line)
            fetch = None
            startup = next(boot, None)
            if startup is not None:
                require(pc == startup, line)
            else:
                yield pc-BASE, word, m[4].split(), None, 0
        elif m := TRAP.fullmatch(line):
            cause, pc = CAUSES[m[1]], int(m[2], 16)
            require(next(boot, None) is None, line)
            if cause >> 31:
                require(fetch is None, line)
                word = 0
            else:
                require(fetch and pc == fetch[0], line)
                word = fetch[1]
            fetch = None
            t = TVAL.fullmatch(lines[i+1]) if i+1 < len(lines) else None
            require(bool(t) == (cause not in (11, 0x80000007)), line)
            yield pc-BASE, word, [], cause, int(t[1], 16) if t else 0
            if cause == 3:
                return
        elif not (TVAL.fullmatch(line) and i and TRAP.fullmatch(lines[i-1])):
            raise ValueError(line)
    raise ValueError('missing terminal breakpoint')


def effects(tokens, word):
    rd = value = addr = rmask = wmask = rdata = wdata = 0
    writes = []
    while tokens:
        key, raw, *tokens = tokens
        v = int(raw, 16)
        if re.fullmatch(r'x[0-9]+', key):
            require(not rd and 1 <= int(key[1:]) <= 31, key)
            rd, value = int(key[1:]), v
        elif key == 'mem':
            require(not (rmask or wmask) and (word & 127) in (3, 35), key)
            if 0x11000000 <= v < 0x11010000:
                v -= 0x1000000
            # Historical H2T-1 trace compares DMEM and CLINT mtimecmp only.
            # Spike's halt-bit extension supplies no sequencer, PLIC or board I/O.
            require(0x10000000 <= v < 0x10004000 or v in (0x02004000, 0x02004004),
                    f'outside trace memory oracle: {v:#x}')
            addr, lane = v & ~3, v & 3
            width = 1 << ((word >> 12) & 3)
            require(width+lane <= 4, v)
            mask = ((1 << width)-1) << lane
            if word & 32:
                wmask, wdata = mask, int(tokens.pop(0), 16) << (8*lane)
            else:
                require(rd, 'load without rd')
                rmask, rdata = mask, (value & ((1 << (8*width))-1)) << (8*lane)
        elif re.fullmatch(r'c\d+_[\w-]+', key):
            csr = int(key[1:].split('_')[0])
            if word == 0x30200073 and csr in (0x310, 0x7a5):
                require(v == 0, key)
                continue
            if csr in (0x305, 0x341):
                v -= BASE
            writes.append((csr, v))
        else:
            raise ValueError(key)
    return rd, value, addr, rmask, wmask, rdata, wdata, tuple(writes)


def reference(name, code, log):
    """Only the generated programs' known address-producing sites are rebased."""
    moved = relocate(code)
    status, halt = 0x1800, 1
    out = []
    entries = []
    for pc, word, tokens, cause, tval in spike_events(log):
        irq = int(cause == 0x80000007)
        require(0 <= pc < len(code)*4 and not pc % 4, pc)
        if irq:
            require(out and out[-1].insn == 0x10500073 and pc == out[-1].pc+4, 'MTI boundary')
            insn = 0
        else:
            require(word == moved[pc//4], f'Spike instruction at {pc:x}')
            insn = code[pc//4]
        rd, value, addr, rm, wm, rdata, wdata, writes = effects(tokens, word)
        if cause is not None:
            entries.append(cause)
            if cause == 3:
                require(halt and insn == EBREAK, 'unexpected breakpoint')
                tval -= BASE
            else:
                require(not halt, 'unexpected halt')
                if cause in (4, 6):
                    tval -= 0x1000000
                # Spike logs the trap tuple, not implicit CSR effects. MPP=M, MPIE=MIE, MIE=0.
                status = 0x1800 | ((status & 8) << 4)
                writes = ((0x341, pc), (0x342, cause), (0x343, tval), (0x300, status))
        elif code[0] == 0x1b7 and pc in (0, 4):
            value -= BASE
            if pc == 4 and insn == 0x20318193:
                value += 3
        elif name in FAULTS and pc in (0x200, 0x204):
            value -= BASE
        elif insn == 0x100000b7 or (name == 'memory' and pc == 4):
            value -= 0x1000000
        elif name == 'reset' and pc == 4:
            require(value == 0x40001100, 'unexpected Spike misa')
            value = 0x40901100  # ADR-0032 interim value, fixed pair only
        elif name == 'reset' and pc == 0:
            require(value == 0x80, 'unexpected reset MTIP')
        out.append(Event(len(out), pc, insn, 3, rd, value, addr, rm, wm, rdata, wdata,
                         int(cause is not None and not irq), 0 if irq else cause or 0,
                         pc if cause is not None else 0, tval, irq, cause if irq else 0, halt, writes))
        for csr, v in writes:
            if csr == 0x300:
                status = v
            if csr == 0x7c0:
                halt = v
    expected = [0x80000007] if name in TIMERS else [FAULTS[name]] if name in FAULTS else []
    require(entries == expected+[3], f'{name}: exceptions {entries}')
    return out


def lanes(mask):
    return sum(255 << (8*i) for i in range(4) if mask >> i & 1)


def compare(trace, expected):
    actual = parse_trace(trace)
    require(len(actual) == len(expected), f'event count {len(actual)} vs {len(expected)}')
    for a, b in zip(actual, expected):
        a = replace(a, rdata=a.rdata & lanes(a.rmask), wdata=a.wdata & lanes(a.wmask))
        for f in fields(Event):
            left, right = getattr(a, f.name), getattr(b, f.name)
            require(left == right, f'event {b.order} {f.name}: RTL {left} vs reference {right}')

def controls(trace, expected, mutations):
    rejected = {}
    for row, column, replacement in mutations:
        lines = trace.splitlines()
        parts = lines[row].split()
        field = fields(Event)[column].name
        require(parts[column] != replacement, 'inert control')
        parts[column] = replacement
        lines[row] = ' '.join(parts)
        try:
            compare('\n'.join(lines), expected)
        except ValueError as exc:
            rejected[f'{row}.{field}={replacement}'] = str(exc)
        else:
            raise ValueError(f'accepted corrupt {field}')
    return rejected


MUTATIONS = {
    'alu': [(1, 1, '00000000'), (1, 2, '00600113'), (1, 4, '3'), (1, 5, '00000006')],
    'memory': [(5, 6, '10000004'), (5, 8, '8'), (5, 10, '00790000'), (6, 9, '12795678')],
    'csr': [(1, 18, '340=00000054')],
    'illegal': [(7, 12, '00000003'), (7, 13, '00000020'), (7, 14, 'fffffffe'),
                (4, 17, '0'), (7, 18, '341=0000001c,342=00000002,343=ffffffff,300=00001800')],
    'timer': [(16, 16, '80000003')],
    'reset': [(0, 5, '00000000'), (1, 5, '40001100')],
}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def audit(folder, images, report):
    require('COMPLETE' in (folder/'rtl.log').read_text(), 'incomplete simulation')
    raw = (folder/'raw.spike').read_text()
    require('c773_mtvec 0x80000201' in raw and 'interrupt #7, epc 0x80000040' in raw
            and '0x8000021c (0x00000000)' in raw, 'unadjusted vector probe changed')
    report['findings'] = {
        'mtvec': '0x203 -> 0x200 RTL vs relocated 0x80000201 Spike. Direct vector requested on Spike.',
        'misa': 'RTL 40901100 (M/U premature), Spike 40001100 (RV32IM M-only privilege)',
        'reset_mip': 'Both 00000080. ADR-0032 immediate MTIP interpretation vs section 3 zero.',
    }
    for name, code in images.items():
        trace = (folder/f'{name}.trace').read_text()
        ref = reference(name, code, (folder/f'{name}.spike').read_text())
        compare(trace, ref)
        case = report['cases'][name] = dict(events=len(ref), retired=sum(not (e.trap or e.irq) for e in ref),
            traps=[e.cause for e in ref if e.trap], irq_epc=[e.epc for e in ref if e.irq],
            stores=sum(bool(e.wmask) for e in ref), csr_writes=sum(len(e.writes) for e in ref))
        if name in ('memory', 'timer', 'illegal'):
            require(trace.encode() == blob(EX+name+'.trace'), name+' example drift')
            case['example_match'] = True
        if name in MUTATIONS:
            case['rejected'] = controls(trace, ref, MUTATIONS[name])


def main():
    run = 'h2t-trace-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+uuid4().hex[:8]
    folder = ROOT/'evidence'/run
    folder.mkdir(parents=True)
    print(run, flush=True)
    report = dict(run_id=run, hardware=PIN, evidence_level='SIM', cases={}, exit=1,
                  policy='docs/adr/0040-h2t-trace-v1.md')
    try:
        report['inputs'] = {p: sha(ROOT/'tests'/p) for p in
                            ('run_h2t_trace.py','h2t_trace_v1.py','h2t_trace_halt.cc')}
        report['spike'] = sha(Path('E:/Codex/fault-v-ecosystem/.tooling/spike-build-lf/spike'))
        require(report['spike'] == '629f3dda2c8782a91f9d78555b2ac58b91e0ecde92caa31ff5172ef2e1e0b1ab',
                'Spike binary changed since k2-h2t-spike-20261212T065847Z-748b9b3d')
        images = programs()
        with tempfile.TemporaryDirectory(dir=ROOT) as scratch:
            work = Path(scratch)
            stage(work)
            prepare(work, images)
            report['compiled_sources'] = {p: sha(work/Path(p).name) for p in sources()}
            cmd = ['wsl', '-d', 'Ubuntu-D', '-u', 'anton', '--exec', 'bash', '-lc', 'bash build.sh']
            report['command'] = cmd
            try:
                with (folder/'tools.log').open('wb') as log:
                    result = subprocess.run(cmd, cwd=work, stdout=log, stderr=subprocess.STDOUT, timeout=600)
                report['simulation_exit'] = result.returncode
                result.check_returncode()
            finally:
                for path in work.iterdir():
                    if path.suffix in ('.s', '.elf', '.txt', '.trace', '.spike', '.log', '.sh'):
                        (folder/path.name).write_bytes(path.read_bytes())
                if (work/'halt.so').exists():
                    report['extension'] = sha(work/'halt.so')
        audit(folder, images, report)
        report['exit'] = 0
    except Exception as exc:
        report['error'] = repr(exc)
        raise
    finally:
        report['sha256'] = {p.name: sha(p) for p in sorted(folder.iterdir())}
        (folder/'receipt.json').write_text(json.dumps(report, indent=2)+'\n', newline='\n')
    print(len(images), 'images,', sum(c['events'] for c in report['cases'].values()), 'events,',
          sum(len(c.get('rejected', {})) for c in report['cases'].values()), 'controls rejected')


if __name__ == '__main__':
    main()
