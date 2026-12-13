"""Uncontended v1 ASIC timing, from first IMEM acceptance through retirement."""
from core import CUSTOM, signed

# Package identities only. No measured timings are inputs to the predictor.
FROZEN = frozenset({
    "f74a393679d6d11c068310b269ec55c56e549e75aa938924d2c73cbb5b28ad94",
    "364090639551b52c0f62ba96688cda49d33ecf7ff4c2b7dfc658767cb000856e",
    "7d90b163f32fc262e87545b82fc28af3c7772fb88b89fa60a63862e4bd3df97d",
    "1e8402b4b650e503fbf1a24a1c0b66f3d2592540d5afbf87261d330611d4b4c5",
    "f806b4d2733aca03ec12970ba82f841a54a212542b5946c18a816288b3158b97",
})


def timeline(commits, mmio):
    """Yield (retire cycle, changed GPIO value or None) for successful commits."""
    registers = [0] * 32
    cycle = gpio = 0
    tx_used = False
    for _, word, rd, value, written in commits:
        op = word & 127
        marker = None
        cycle += 4  # FETCH request, SRAM delay, response, DECODE
        if op in (3, 0x23):
            load = op == 3
            imm = word >> 20 if load else ((word >> 25) << 5) | ((word >> 7) & 31)
            addr = (registers[word >> 15 & 31] + signed(imm, 12)) & 0xffffffff
            cycle += 2 + int(load)  # address, check, optional load writeback
            # u_dmem WITH_STATUS handles 0x20000000, outside the SoC's io_hit.
            if addr >> 12 != 0x20000 or addr == mmio["program_status"]:
                cycle += 3  # uncontended SRAM request, delay, response
            else:
                cycle += 2  # IO request, registered response
                if addr == mmio["gpio_out"]:
                    if not load:
                        new = registers[word >> 20 & 31] & 15
                        if new != gpio:
                            marker = gpio = new
                elif addr == mmio["uart_data"] and not load and not tx_used:
                    tx_used = True
                else:
                    raise ValueError("cycle model excludes jobs, external input and UART polling/backpressure")
        elif op == 0x0b:
            name = CUSTOM[(word >> 12 & 7) + (4 if word >> 25 else 0)]
            # START, EXEC, RESPONSE, COMMIT plus old-rd read or second execution.
            cycle += 4 + int(name in ("DOT4ACC", "MAC16", "DOT8", "RQNT8"))
        elif op == 0x0f:
            cycle += 1
        else:
            cycle += 2  # execute and commit, including either branch outcome
        if written:
            registers[rd] = value
        yield cycle, marker


def predict(commits, mmio, package_sha256):
    cycles = 0
    start = None
    windows = []
    for cycles, marker in timeline(commits, mmio):
        # GPIO changes one clock before store retirement at both endpoints.
        if marker == 1:
            start = cycles
        elif marker == 2 and start is not None:
            windows.append(cycles - start)
            start = None
    return {"model": "accurate" if package_sha256 in FROZEN else "estimated",
            "scope": "fv1-asic-core first fetch through last retirement inclusive, excluding halt",
            "cycles": cycles, "gpio_1_to_2_cycles": windows}
