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


# Held-out packages: every retirement edge matched pinned v1 RTL on both boots with the rules above unchanged
# (evidence/o01-holdout-20261213-01, receipt sha256 cadd05f7a0ba2790...; ADR 0034). Rules were not refit on them.
HOLDOUT_RECEIPT_SHA256 = "cadd05f7a0ba27906d11cbbd0065985fd8afd96c8aeca61fb05e9e25f5676f74"
VALIDATED = frozenset({
    "1f10ee352c7ce4a319cfd43ff1f60ee9b68aad9a8074b09648184158fb182d64",
    "30dc7278965a8ddd6e445807ef84ab1ad84a5841ca37f921dce19447f7722894",
    "35602e76bda32172d57c067681048c301868696e426efa877e320f0ab273305b",
    "3b304a744a3203948d0a15b529dffbcd0a563282788897d56f91e8201ef271d8",
    "40e02ad9916e377a6447f8bd989bf651b746e9eaf74e01578d0cc8d34d1156ff",
    "47f7b5d5dc18465f0f7eef86e774836d278f57edd7aae3c02b5922b4ba229699",
    "5099f847b34dd43d24a5b3fa95eda5cecf1d2d85493eb97eb1abf9c94e433185",
    "519348042d1382cd2bca55f436533f33fbe6522734e1386a11e5f93947ef1430",
    "5ccf588e64f34d07bc1b2fac592ae84e16f7b23c9611bac5beddb77fe861a6ef",
    "ae23b91abe215304b0ee8d9e2319b4015ed6f88f07a2d2e3a822ab2e37520151",
    "b05982adc812cdaf76083cf9930a998691cc8821e60e4794dba17bd8ae5f01af",
    "b19243862c761effd44f8cbb5d1a17ee9ad9866a44ded08de7e54c3fc2f340a3",
    "bea3e35c236fc63bbf44ea3e2538f165e0ba37704e4e0cbb8c5a24843ec43240",
    "d3f354e0ba5a3ebb4203b462bd39f1d0fa056857b7a17ddbef509b0d27fb1d42",
    "eb11cbcf1309e43c471b0f730711042724b78561b0c5127e597d911ad2218a06",
    "eda774dfc79a173bef3dbb8ac7fc68abe2ca3b8c754ef5dc00e3a2739ee49295",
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
    return {"model": "accurate" if package_sha256 in FROZEN | VALIDATED else "estimated",
            "basis": "derived" if package_sha256 in FROZEN else "held-out" if package_sha256 in VALIDATED else None,
            "scope": "fv1-asic-core first fetch through last retirement inclusive, excluding halt",
            "cycles": cycles, "gpio_1_to_2_cycles": windows}
