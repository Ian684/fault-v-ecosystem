"""Cycle-exact v1 ASIC runs with jobs: the CPU, the DMA and the DOT4 engine share one SRAM port.

`v1_cycles` gives the time of a program that starts no job. Here every data access knows its cycle, so a status poll
sees a busy engine for exactly as long as the hardware is busy, and the number of polls is the number on RTL. The rules
follow fault_v_mem_arbiter, fault_v_dma, fault_v_accelerator, fault_v_io and control_fsm at the pinned commit:

- The port takes one request, and the next one three cycles later (request, SRAM, response).
- Waiting requests are granted round robin: after an owner's response the next owner comes first (CPU, DMA, DOT4).
- DMA: read, write, next word. DOT4: read A, read B, one cycle into the pipeline, next word. The sum is written four
  cycles after the last pair entered the pipeline.
"""
from bisect import bisect_right
from collections import Counter

from core import CUSTOM, Machine
from soc import ENGINES, WordBus
from v1_cycles import predict

CPU, DMA, DOT4 = range(3)       # arbiter ports
OWNER = {"dma": DMA, "accelerator": DOT4}
PORT = 3                        # cycles from an accepted request to the next possible one
REQUEST = 7                     # a data request leaves in the seventh cycle of its instruction
TWICE = {"DOT4ACC", "MAC16", "DOT8", "RQNT8"}   # custom instructions with one more cycle

# Network packages compared with pinned RTL; no rule above was fitted to them. The first four agree in the cycle and
# value of every retirement (evidence/v1-timed-rtl-20261222T222454Z-73c72555), the others in the number of retirements
# and the window (evidence/v1-timed-audit-20261222T222943Z-c0f9d5a3).
COMPARED = frozenset({
    "5b15c6c56f877170f58c4892cf4cc3f105e0028a171d872fbfff067ac58e27a9",
    "778f4da05730dff48a235a977a208d47e5f953417fe5b1c7f2d2f2d0cbe32d18",
    "936a6048e875a3162983a7e484e58489b2455c2828f40deb6305a41ec4e8a374",
    "e52db69d0b2406dacff61574d805386241487805cefa9888337d1607b3b9df1e",
    "0d32373b0d94fbe31969f1730e427d8abe28e79cbd09ab548f1a63b572becadb",
    "3ffadf03aeb91cad423e4c68eb63c28ff8f92f68c79d3ec9f1ed40fc2e4e7da7",
    "6904d6471c38d494aed0294d24b603cce34d0fdf2a3ec7a422510116fd0b2a08",
    "7df0729a3cd76a173d72c74d37edf898e6ec1c83d8249bc4347406fcbfa8e151",
})


class Job:
    """A running engine job: the cycle of its next SRAM request and what follows when the port accepts it."""

    def __init__(self, engine, words, cycle):
        self.engine, self.words = engine, words
        self.want, self.phase = cycle, 0
        self.passed = 0         # words that left the read side
        self.counted = 0        # the cycle in which PROGRESS shows the last of them
        self.ends = None        # first cycle in which STATUS reads done

    def accepted(self, cycle):
        if self.phase == 0:
            self.phase, self.want = 1, cycle + PORT
        elif self.phase == 2:
            self.want, self.ends = None, cycle + PORT
        elif self.engine == "dma":
            self.passed += 1
            self.phase, self.want, self.counted = 0, cycle + PORT, cycle + PORT
            if self.passed == self.words:
                self.want, self.ends = None, cycle + PORT
        else:
            pushed = cycle + PORT
            self.passed += 1
            self.phase, self.want, self.counted = 0, pushed + 1, pushed + 4
            if self.passed == self.words:
                self.phase, self.want = 2, pushed + 4

    def progress(self, cycle):
        return self.passed - (cycle < self.counted)


class TimedBus(WordBus):
    def __init__(self, profile, uart_clocks_per_bit=None, trace_jobs=True):
        super().__init__(profile, trace_jobs)
        self.uart_frame = 10 * (uart_clocks_per_bit or profile["boot_protocol"]["uart_clocks_per_bit"]) + 1

    def reset(self):
        super().reset()
        self.now = 0            # cycles through the last retirement
        self.data_phase = 0     # cycles of the current instruction's data access
        self.free = 0           # first cycle in which the port can accept a request
        self.last = DOT4        # owner of the last response: the CPU is first after reset
        self.running = {}
        self.uart_free = 0
        self.marks = []         # (GPIO value, cycle) for every change
        self.port_wait = 0      # CPU cycles lost to an engine that held the port
        self.busy_cycles = dict.fromkeys(ENGINES, 0)
        self.started = {}

    @property
    def uart_tx_idle(self):
        return self.now + REQUEST >= self.uart_free

    def grant(self, limit=None, cpu=None):
        """Accept requests in cycle order: those before `limit`, or until the CPU's request of cycle `cpu` goes in."""
        while True:
            waiting = {OWNER[engine]: job for engine, job in self.running.items() if job.want is not None}
            wants = [job.want for job in waiting.values()]
            if cpu is not None:
                wants.append(cpu)
            if not wants:
                return None
            cycle = max(self.free, min(wants))
            if limit is not None and cycle >= limit:
                return None
            ready = [owner for owner, job in waiting.items() if job.want <= cycle]
            if cpu is not None:                 # settle() has accepted every request before the CPU's
                ready.append(CPU)
            owner = min(ready, key=lambda index: (index - self.last - 1) % 3)
            self.free, self.last = cycle + PORT, owner
            if owner == CPU:
                return cycle
            waiting[owner].accepted(cycle)

    def settle(self):
        """Bring the engines to the cycle of the current data request and return that cycle."""
        cycle = self.now + REQUEST
        if self.running:
            self.grant(limit=cycle)
            for engine, job in list(self.running.items()):
                if job.ends is not None and job.ends <= cycle:
                    del self.running[engine]
                    self.busy_cycles[engine] += job.ends - self.started[engine]
                    self.finish(engine)
                else:
                    self.jobs[engine]["progress"] = job.progress(cycle)
        return cycle

    def poll(self, engine):
        """STATUS stays busy until the engine's own time is over."""

    def start(self, engine):
        super().start(engine)
        if self.jobs[engine]["status"] & 1:
            self.started[engine] = self.now + REQUEST + 1
            self.running[engine] = Job(engine, self.jobs[engine]["count"], self.now + REQUEST + 1)

    def access(self, cycle, addr, size):
        if self.memory.covers(addr, size) or addr == self.mmio["program_status"]:
            accepted = self.grant(cpu=cycle)
            self.port_wait += accepted - cycle
            self.data_phase = accepted - cycle + PORT
        else:
            self.data_phase = 2

    def read(self, addr, size=4):
        cycle = self.settle()
        value = super().read(addr, size)
        self.access(cycle, addr, size)
        return value

    def write(self, addr, value, size=4):
        cycle = self.settle()
        before = self.output.get("gpio_out", 0)
        super().write(addr, value, size)
        self.access(cycle, addr, size)
        if addr == self.mmio["uart_data"]:
            wait = max(0, self.uart_free - cycle)
            self.data_phase += wait
            self.uart_free = cycle + wait + self.uart_frame
        elif addr == self.mmio["gpio_out"] and self.output["gpio_out"] != before:
            self.marks.append((self.output["gpio_out"], cycle))


def fixed_cycles(word):
    """Fetch through retirement without the data access."""
    op = word & 127
    if op == 0x03:
        return 7
    if op == 0x0b:
        return 8 + (CUSTOM[(word >> 12 & 7) + (4 if word >> 25 else 0)] in TWICE)
    return 5 if op == 0x0f else 6


def run(words, bus, *, base=0, max_steps=4096, retire=None):
    """Run to the halt. `retire(cycle, commit)` sees every retirement; returns (retirements, halt)."""
    machine = Machine(words, bus, base)
    cost = {word: fixed_cycles(word) for word in set(machine.words)}
    for count in range(max_steps):
        offset = machine.pc - base
        bus.data_phase = 0
        commit = machine.step()
        if machine.halt is not None:
            return count, machine.halt
        bus.now += cost[machine.words[offset >> 2]] + bus.data_phase
        if retire is not None:
            retire(bus.now, commit)
    raise ValueError("CPU exceeded instruction budget")


class Spent:
    """Cycles per program address between GPIO 1 and GPIO 2: pass `retire` to run()."""

    def __init__(self, bus):
        self.bus, self.cycles = bus, Counter()
        self.last = self.seen = 0
        self.inside = False

    def retire(self, cycle, commit):
        if self.inside:
            self.cycles[commit[0]] += cycle - self.last
        self.last = cycle
        if len(self.bus.marks) != self.seen:
            self.seen = len(self.bus.marks)
            value = self.bus.marks[-1][0]
            self.inside = value == 1 or self.inside and value != 2

    def by_function(self, functions):
        """`functions` maps names to first addresses. The largest share first."""
        starts = sorted((address, name) for name, address in functions.items())
        total = Counter()
        for pc, cycles in self.cycles.items():
            total[starts[bisect_right(starts, (pc, "\x7f")) - 1][1]] += cycles
        return dict(total.most_common())


def report(bus, package_sha256):
    """The `timing` of a finished run."""
    result = {**predict([], bus.mmio, package_sha256), "cycles": bus.now, "gpio_1_to_2_cycles": windows(bus.marks)}
    if package_sha256 in COMPARED:
        result.update(model="accurate", basis="held-out")
    if any(bus.busy_cycles.values()):
        result.update(engine_busy_cycles=bus.busy_cycles, cpu_port_wait_cycles=bus.port_wait)
    if len(bus.uart) > 1:
        result["uart_frame_cycles"] = bus.uart_frame
    return result


def windows(marks):
    """Cycles from each GPIO value 1 to the next value 2."""
    found, start = [], None
    for value, cycle in marks:
        if value == 1:
            start = cycle
        elif value == 2 and start is not None:
            found.append(cycle - start)
            start = None
    return found
