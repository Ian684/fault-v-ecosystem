# ADR 0026: H2T functional model in FaultSim, checked against Spike

Status: Accepted (2026-12-12). Pre-silicon preparation; it changes no target, manifest or acceptance row.

## Context

The hardware side plans H2T, a trap-capable successor of H2: M/U modes, PMP, CLINT, PLIC, divide
(`v2/spec/h2t_arch.md`, hardware repo, v0.2.1 at f384000; DRAFT, no RTL yet). Its spec §9 asks for a software
reference model that the RTL tests will use, and a Spike comparison. The ecosystem review of v0.1 found a blocker
(ebreak ending every program could not be restarted) and five smaller items. v0.2 fixed them. v0.2.1 then fixed
three points the ecosystem raised during this work:
- halt-mode `fault_addr` follows H2 (0 for illegal/ecall/ebreak), not mtval;
- a PLIC claim honours the threshold;
- a PMP cfg write with R=0, W=1 stores W=0.

## Decision

1. `packages/fault-sim/h2t.py` (`H2TMachine`) models spec v0.2.1 on top of `core.Machine` (H2):
   - M/U modes and the §3 CSRs, with the WARL rules exactly as written;
   - `mfvhalt` (HALT_ON_TRAP = 1 at reset), every §4 exception with its mtval, and mret;
   - wfi with TW, MEI > MSI > MTI;
   - CLINT, PLIC (level sources, claim/complete), PMP (16 entries, TOR/NA4/NAPOT, lock, MPRV) and divide.
2. Halt mode is defined as "behave exactly as H2". `tests/test_h2t_sim.py` runs every H2 ISA case (`isa_cases.cases()`)
   on both models and requires identical retirements, halt tuple and memory, with no CSR written. 18 directed tests
   give the spec's values for traps, privilege, PMP, interrupts, PLIC, wfi, CSR rules and divide.
3. `tests/run_h2t_spike.py` compares the model with the pinned Spike 5d6a5a45 (`--isa=rv32im_zicsr_zicntr
   --priv=mu`; current Spike needs Zicntr named). The workload is a seeded random RV32IM + Zicsr program that switches
   between M and U, takes every reachable synchronous exception and runs under a static PMP layout. Spike runs it for
   60 passes and stops at `tohost`. Compared per event:
   - retirements: pc, instruction, privilege, rd write, memory access, every CSR value Spike logs;
   - traps: cause, epc, tval.
4. Masked or not exercised, per spec §9 and because the spec takes a different legal choice than Spike:
   - masked: cycle/time/mip, interrupts and wfi timing;
   - legal choices not exercised: MPP 01/10 writes (spec keeps the old value, Spike writes U), extra mcounteren bits,
     mcause WLRL bits;
   - Spike only: `tcontrol` (Spike's trigger module);
   - `fence.i` (Spike 5d6a5a45 executes it without Zifencei in `--isa`; H2T makes it illegal, and the H2 case covers it);
   - misa and the ids (they differ by definition).
   These are tested only by the unit tests.

## Evidence

| Check | Receipt |
| --- | --- |
| Spike differential: 422,096 retirements (58,927 in U), 39,020 traps over causes 0, 2-8 and 11, 128,706 CSR values, exit 0 | `k2-h2t-spike-20261212T060536Z-be8e11c1` |
| Mutants: 4 against the unit tests, 3 against the differential (on the saved trace); all caught after one test was strengthened | `k2-h2t-mutations-20261212` |
| Failed attempts kept (generator bugs: wrong auipc encoding, read-only CSRs written; Spike instret limit, missing tval line) | the nine other `k2-h2t-spike-20261212T*` folders |

## Limits

- It is a model of a DRAFT spec. Nothing here is evidence about H2T hardware, which does not exist yet.
- The H2T memory map is not exercised against Spike. The workload sits at 0x8000_0000 because Spike's debug module and
  bootrom occupy the H2T IMEM addresses. CLINT and PLIC are covered by the unit tests only.
- Instruction fetch access faults (cause 1) and interrupts are covered by unit tests, not by the differential.
- When H2T becomes a manifest (hardware H5), this model must be re-pinned to that frozen spec. The model is the
  oracle for the RTL tests, so the RTL must not be used to correct it. A divergence goes back to the spec.

## Independent review (2026-12-12)

Codex gpt-6.2-sol (an AI tool, read-only) reviewed the model against spec v0.2.2
(`evidence/k5-h2t-review-codex-20261212/REVIEW.md`). Fixed after it, with new tests and two mutants caught:
- a stalled `wfi` now retires before the interrupt it wakes for, so the trap saves mepc = wfi + 4;
- mcycle, minstret and mtime wrap at 64 bits, and MTIP compares the wrapped value;
- a write to mcycle is what the next instruction reads, as for minstret;
- the CPU fetches only from IMEM (0..0x4000), giving cause 1 elsewhere. The Spike differential turns this off
  with `enforce_map=False`, because its image sits at 0x8000_0000. It was re-run after the fixes and still passes
  (`k2-h2t-spike-20261212T063905Z-c77306d3`).

Not fixed; these are limits of a functional model of a draft spec:
- data accesses outside CLINT/PLIC go to the bus the caller supplies;
- no device wait states or cycle timing, so the latency bound C_job + D_max + 3 cannot be checked here;
- no trap-mode debug outputs (§8).
The spec ambiguities the review lists were sent to the hardware session for v0.3.

## v0.3 alignment

The functional model follows hardware draft `7923f5b` (previous draft `3b8adbd`). For reset, §6.2 sets
`mtimecmp = 0` and MTIP = 1. This takes precedence over the all-ones reset value still listed in §6.1.
Section 3 adds the legal zero-valued `menvcfg` and `menvcfgh` CSRs. Section 8 debug outputs latch the last
trap independently of software writes to `mcause`. Interrupts report the high bit in `trap_cause`, with zero
`halt_cause` and `fault_addr`.

Sections 2 and 4 keep IMEM-only fetch and route halt-mode data accesses through the H2 bus. In trap mode,
CLINT/PLIC reject narrow or misaligned accesses with cause 5 or 7, and sequencer width and register direction
are checked before dispatch. The 1.0 job windows still delegate to the H2 bus. Directed tests cover these rules,
the level-sensitive PLIC gateway (§6.2), and PMP's lowest-numbered any-byte match (§7).

The full suite ran 133 tests with 16 skipped. Directed assertions caught 14 of 14 in-memory mutants across
all eight alignment items. The Spike differential exited 0 after comparing 422,096 retirements and 39,020 traps.
[Spike receipt](../../evidence/k2-h2t-spike-20261212T064721Z-a1411c92/receipt.json)

The read-only hardware checkpoint separately records HEAD `2b12b59` and nine untracked paths.
[Checkpoint receipt](../../evidence/handoff-20261212T064506Z-209e904c/receipt.json)

## Interrupt sources

The model uses H2T v0.3.1 (`f8e4b24`, §§2, 6.2–6.3 and 8). Sources 1 and 8 follow the sequencer IRQ flags, source 2
follows the wrapped sequencer's sticky status error, and sources 5–7 follow TX idle, RX valid and synchronized GPIO
change flags. The PLIC samples live levels and masks claimed sources through completion. The local flags use explicit
write-one-to-clear with set priority in a simultaneous device event. RX reads retain the byte, and writes pop it.

`SequencerBus` delegates H2 requests and recognizes a successful command that completes on its write. A busy device
reports completion explicitly. The model accepts explicit engine bus-error events because the existing H2 buses have
no 2.0 sequencer and the exact rejection condition is deferred to H2T-3. The optional `source_level(id)` hook supplies
stream source levels and can supply sequencer error or TX idle when the attached bus lacks those signals. The H2
stream bus exposes input consumption and captures result writes. The draft defers the IRQ signal definitions for both
stream sources to H2T-3. GPIO samples and received bytes are inputs to the functional model. Trap mode exposes the
H2T registers, while halt mode delegates accesses to the H2 bus.

The Spike run compares the trap/CSR/PMP workload with interrupts masked. Directed tests check the interrupt rules.
[Spike receipt](../../evidence/k2-h2t-spike-20261212T065847Z-748b9b3d/receipt.json)

v0.3.2 (hardware 5e39a8f) §8 adds UART RX overrun: a byte arriving while the holding register is full is dropped,
the held byte is kept and status bit 3 is set; the pop clears it. Modelled in `InterruptDevices.receive_uart`, with a
directed test and three mutants caught (`evidence/k2-h2t-uart-overrun-20261212`).
