# ADR 0046 — H2T differences in firmware and CPU comparisons

Date: 2026-12-20

Status: proposed

## Scope

This follows CODEX_TASKS A3 and ADRs 0041, 0042 and 0045 for
`fv2-pynq-h2t-k4_62`. Numbering follows hardware `80e8693:v2/spec/h2t_arch.md:52-66`
and `v2/rtl/h2t/README.md:69-94`. Item 9 covers context registers separately.
The target manifest and board receipt k8-v2-h2t-board-20261220T052907Z-034385cb
both pin 80e8693. The shared checkout advanced from cf3e40c to a401978 during
review. It had 21 untracked paths at the second check. Neither live sources
nor board output supplied expected values.

Below, CC means packages/fault-cc, FW means CC/v2_bound_h2t/fw2, OS means
packages/fault-os, SDK means packages/fault-sdk and SIM means packages/fault-sim.
Reachability assumes supported generation, stable configuration arrays, exclusive
sequencer ownership and intact saved contexts. SDK/build_v2.py:51-64,67-110
exposes raw volatile MMIO and checks instruction legality. Arbitrary user C can
issue any of the stores below. SDK/h2t/h2t_hal.c:4-59,105-119 handles interrupts
and traps. The configuration HAL lives in FaultOS.

## Inventory and decision

| §2 item | Can the ecosystem produce it? | Guard or model | File and line evidence |
|---|---|---|---|
| 1 · busy configuration | Raw stores can. FW installs before EPOCH. OS checks idle before install and restore. | With SequencerBus, reject before dispatch in either mode. A plain bus lacks busy status and is excluded from this comparison. | FW/fv2_main.c:146-153, OS/fault_os_seq.c:122-129, OS/fault_os_seq_ctx.c:39-41,66-69,84-92, SIM/h2t.py:255-261, tests/test_h2t_interrupt_sources.py:212-229 |
| 2 · absent CERT ports | Only raw code or explicitly forced CERT firmware. FaultCC refuses the variant. | k4_62 has SEQ_CERT=0. Both stores cause store access fault 7 or halt 7 without dispatch. | contracts/fv2-pynq-h2t-k4_62.target.json:42,187, CC/lower_v2.py:17,76-81, FW/fv2_main.c:98-105,147-149, SIM/h2t.py:256-258, tests/test_h2t_interrupt_sources.py:212-229 |
| 3 · engine RANGE | Bad external tables could pass through the mux. Generated blobs use bounded placement, including co-linked models. | Share preflight across init, the entire context set before any write, and reinstall. Bound ring geometry, weights including stride, bias, source and destination spans. Mask descriptor execution in CPU comparisons. Only an external engine can supply sticky ENGINE/RANGE 4/2 and bus_err. | CC/v2_bound_h2t/fv2c.py:44-79,125-205, CC/colink_v2.py:29-55, OS/fault_os_seq.c:45-110,122, OS/fault_os_seq_ctx.c:49-55,84-85, SIM/h2t.py:162-168, tests/os_seq_host.c:43-71,79-108 |
| 4 · cancel in CERT fallback | No FC2 fallback on this build. Ordinary dense cancellation is reachable. | Masked. Neither CPU oracle implements CERT or its cancellation state. | CC/lower_v2.py:17,78-79, FW/fv2_main.c:258-265, OS/fault_os_seq.c:151-168, examples/v2-os-seq/main.c:183-198, SIM/h2t.py:3-4 |
| 5 · DENSE_BUF after failure or EPOCH | EPOCH followed by FC2 is normal. There is no pending CERT association here. | Mask stale-logit behavior. The CPU model has no logits or association to invalidate. A future CERT model must clear it on failure and EPOCH. | FW/fv2_main.c:153-160,254-265, OS/fault_os_seq.c:25-33, examples/v2-os-seq/main.c:182-195, SIM/h2t.py:3-4 |
| 6 · never-written field | A caller could omit fields or submit an absent entry. Generated records contain all eight packed words for the 19 fields. | Reject partial entries, missing fallback and RUN of an uninstalled ID. Mask layer RAM readback and execution. H2T reset zero does not authorize partial initialization. | CC/v2_bound_h2t/fv2c.py:215-233, FW/fv2_main.c:146, OS/fault_os_seq.c:64-71,92-114,126-143, OS/fault_os_seq_ctx.c:49-65,84-85, tests/os_seq_host.c:53-77 |
| 7 · IRQ flags and acknowledge | Yes in device tests and raw MMIO. FW and OS poll other status words. | Both modes read pending/error bits and acknowledge by writing ones. Simultaneous set wins. | FW/fv2_main.c:51-64, OS/fault_os_seq_ctx.c:6-15, SIM/h2t.py:147-154,266-269,285-305, tests/test_h2t_interrupt_sources.py:46-72,231-247 |
| 8 · new peripherals | Yes. SDK uses CLINT and PLIC, preemption uses CLINT, device tests exercise RX and GPIO. | Route devices in both modes. Interrupt delivery remains disabled in halt mode. Historical trace compares mtimecmp only among these registers. | SDK/h2t/h2t_hal.c:4-59, OS/h2t/preempt_board.S:17-19, SIM/h2t.py:249-254,266-307,525-532, tests/test_h2t_sim.py:153-164,277-286, tests/test_h2t_interrupt_sources.py:231-247 |

## Oracle limits and checks

The seeded Spike workload uses RAM, tohost and an unmapped fault probe
(tests/run_h2t_spike.py:30-32,70-112,191-207,231-232). Its committed memory
effects must stay in RAM or tohost. Historical trace v1 remains pinned to
90032da (tests/run_h2t_trace.py:14-17,75-104,199-218). It admits DMEM and
mtimecmp. tests/h2t_trace_v1.py:6-40 decodes events and tests/h2t_trace_halt.cc:3-25
adds only CSR storage. Neither supplies peripheral semantics. Both comparators
reject unsupported committed accesses instead of counting them as matches
(tests/test_h2t_trace_v1.py:34-46). No comparison here establishes engine behavior.

The host recorder checks literal boundary cases and zero writes on refusal.
tests/test_lower_v2.py:117-130 pins scratch capacity and complete packed output.
74 unit tests passed across test_os_seq, test_lower_v2, test_h2t_sim,
test_h2t_interrupt_sources, test_h2t_trace_v1 and test_h2t_hal. Read-only replay
passed 12 cases from h2t-trace-20261218T041335Z-1ca5b3f1 and 422,096 retirements
plus 39,020 traps from k2-h2t-spike-20261212T065847Z-748b9b3d.

## Remaining work

No new RTL cases or board runs. Existing OS sequencer and INT04 regressions
remain available to check firmware size, timing and context switching on RTL.
Raw MMIO, corrupted saved state and concurrent writers bypass the configuration
contract. A future engine oracle needs independent directed checks for items
3–6 before expanding this comparison scope.
