# ADR 0039 — Preemption on H2T-1 in simulation

Draft for owner review, 2026-12-18. Optional O02 only.

## Scope

Exercise the M-mode core at hardware Git object
`90032da62ddfd2491d4ccefc83ad03ab84bd78ea` under Verilator. H2T-1 provides
the timer, trap CSRs and MRET required by O02. The earlier rejection in
`k9-optional-capabilities-20261213T130237Z` still describes the frozen
targets. The board pin stays `f7272017`. OS01 stays cooperative. This
standalone kernel makes no ABI, isolation, U-mode, FPGA or board claim.

Shared main HEAD was `9d1f6ae` at initial and repeat read-only checks.
Working changes were empty. The handoff records the H2T-1 merge through
90032da and the latest DSE receipt ending 983208fb agrees with the handoff
(exit 0, dd950df). No DSE or shared run was adopted.

## Simulation contract

From this worktree in PowerShell run

```powershell
$py = 'E:/Codex/fault-v-ecosystem/.tooling/fault-cc-env/Scripts/python.exe'
& $py -B tests/run_o02.py
& $py -B -m unittest discover -s tests -p "test_o02.py"
```

The runner extracts the hardware Git blobs into a temporary directory here.
It follows run_soc.py and run.py source order and substitutions, using
firmware.sh's Verilator flags with the unmodified tb_core.sv trace bench
in place of tb_fw. As in suites.py, the simulation copy of fv2_soc.sv
omits two default input initializers. The bench already drives both zero.
The receipt records the original hashes and the compiled SoC hash.
Software hashes use LF. Gzip files retain both traces, the event log,
disassemblies and boot images. The receipt covers all sibling files.

Three equal-privilege loops publish once and spin without yielding. Each
frame holds mepc and x1 through x31. A swap with mscratch preserves the
interrupted sp. MPP is fixed to M and every task uses the same interrupt
policy. Traps do not nest. The timer uses absolute multiples of 3072,
with the high compare word at its reset value throughout this bounded run.
The first MRET launches task zero. Eleven interrupts switch tasks and the
twelfth saves the final frame and exits through halt-mode EBREAK.

The checker reconstructs registers from retirement writes, compares all
32 saved words per interrupt and checks registers and PC on resumption.
Task ranges come from linked symbols. The host computes the sum and sum
of squares from closed forms and the descending XOR hash by multiplication
modulo 2^32. Each result must appear once in its assigned slot. The checker
pairs interrupt events with retired compare stores and requires entry
within 0–16 ticks of the deadline. This allowance covers completion of an
in-flight loop instruction and the next fetch boundary. It is a test bound
for these loops, not a worst-case interrupt latency guarantee.

## Evidence

- `o02-h2t1-20261218T035021Z-0f198723` exited 1. The pilot collected raw
  traces before the audit function existed (NameError). Only the sum was
  published in 12 periods of 1536 ticks. Retained for diagnosis.
- `o02-h2t1-20261218T035232Z-a84266ff` exited 0. Four rounds of sum,
  squares and hash retired in that order. Results were 16290, 1960230
  and 4212110708. Interrupts arrived 0–4 ticks after the deadlines.
  The corrupt firmware changed x27 on restore and failed on task zero's
  first resumption. A trace mutation repeated the first compare value
  at the second write and failed the timer check.

Acceptance disposition and integration into shared reports remain with
the owner and Claude.

## Integration note (Claude, 2026-12-18)

Drafted by Codex (gpt-6.3-astra, an AI tool) as ADR 0037 and renumbered at merge because four drafts took the same number. Evidence written before the merge still names the draft path. Claude reran the audit before merging; see the rerun evidence id in docs/coordination/HANDOFF.md.
