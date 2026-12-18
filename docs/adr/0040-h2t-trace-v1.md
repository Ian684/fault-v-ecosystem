# ADR 0040 — H2T-1 trace v1 against Spike

2026-12-18. For owner review. This local SIM result leaves the H2 identity lock,
target manifests, hardware ABI and acceptance rows unchanged.

## Scope and decision

Use hardware Git object `90032da62ddfd2491d4ccefc83ad03ab84bd78ea` for the
stage-1 boundary. The later reported `b8d579a` includes stage-2 changes. No
working files or current branch state are inputs. The authorities at this pin
are `v2/docs/research/ADR/ADR-0032-h2t1-core.md` (v1 grammar),
`v2/spec/h2t_arch.md` §9 and `v2/verify/h2t/RESULTS_H2T1.md` (limits).

Run `python -B tests/run_h2t_trace.py` from this checkout with the designated
Windows Python and Ubuntu-D. The runner stages the source order from hardware
run_soc.py and run.py via git show, then builds tb_core with Verilator 5.020.
Only the scratch fv2_soc.sv drops the unsupported input defaults on sin_valid
and sin_data. tb_core connects both to zero explicitly. The receipt hashes the
compiled inputs. Compiler warnings remain in build.log. The external images
are the pinned words plus nine directed programs. GCC links the relocated
words into Spike ELFs. The original three RTL traces also match the example
files. Those files are a separate reproduction check. Spike supplies the
architectural reference independently of the RTL and the ecosystem H2T model.

## Comparison rules and complete exclusions

* Spike uses `--isa=rv32im_zicsr --priv=m -l --log-commits`. The binary
  hash must equal the prior k2-h2t-spike-20261212T065847Z-748b9b3d build.
  The hashed extension implements one storage bit at 0x7c0, reset to one.
  It installs the CSR at registration because this build registers command-line
  extensions after reset. Check its pre-edge state and each logged write.
* Consume five boot ROM and four wrapper retirements at fixed PCs. The wrapper
  sets a safe default trap vector and jumps to the image. Compare through
  the first terminal EBREAK inclusive, including cause, EPC and breakpoint
  tval. A halt has no trap CSR writes on H2T. Spike execution beyond that
  boundary is out of scope. Require exact event counts and trap sequences.
* Subtract 0x80000000 from code pointers and 0x01000000 from relocated
  DMEM addresses (Spike UART at 0x10000000). Check each instruction against
  the relocated image and the RTL against the original. Rebase the two LUI
  forms, their pointer arithmetic, mtvec, mepc, handler x4, EPC and only
  address-valued tvals at the relevant sites. For the original illegal word
  0xffffffff Spike disassembles a longer encoding. Use the low 32 instruction
  bits and check the full RV32 tval.
* The example writes 0x203 to mtvec. H2T resolves this to direct 0x200.
  Spike retains mode 1. The separate raw.s probe preserves the low bits and
  **diverges** to 0x8000021c on MTI, then traps on an illegal instruction
  (raw.spike). For timer and illegal only, request 0x80000200 on Spike by
  changing the ADDI immediate from 0x203 to 0x200. Undo that exact delta on
  x3. Compare the resolved mtvec write. No other WARL bits are masked.
* Compare enabled memory bytes only. Derive load bytes from Spike rd and
  store bytes from its memory log. Check direction, aligned address and mask
  using the instruction width and effective address. All tested loads have
  a nonzero destination. CLINT mtimecmp transactions are included.
* Compare explicit CSR writes and MRET mstatus. Spike's extra MRET mstatush
  and tcontrol log entries are excluded only when zero. Spike does not emit
  implicit entry CSR writes in the commit log. Construct mepc, mcause and
  mtval from its trap tuple and independently apply M-mode mstatus stacking
  (MPP=M, MPIE takes MIE, MIE clears). This checks the v1 write list and
  order, without claiming a direct Spike observation of all four writes.
* WFI deadlines are 150 and 240 RTL ticks. Ignore elapsed cycles, idle time
  and absolute interrupt time. Require WFI retirement, then an MTI entry
  with cause 0x80000007 and EPC equal to WFI PC + 4 on both sides. Resume
  at the first handler instruction and check through MRET and halt. No
  instructions may be skipped for alignment. No free-running counter,
  mtime or pending-level transition comparison. Both actual mip reads
  (reset and post-clear) are checked. No PLIC or latency claim.

## Findings for the owner

The reset probe requires **exactly** RTL misa 0x40901100 and Spike 0x40001100.
This is an explicit exception to rd equality. H2T-1 advertises U and full M
before U mode and division are implemented. Spike is configured M-mode only
and implements RV32IM. The observed XOR also includes X. The read cannot
establish implemented capabilities. Keep the interim encoding question open.

Both first mip reads return 0x80. The RTL bench also asserts reset mtime and
mtimecmp are zero with MTIP asserted. This agrees with immediate pending
under §§6.1 and 9 and conflicts with the §3 zero entry. Owner interpretation
remains open. The differential does not resolve this contract ambiguity.

## Result

[Run receipt](../../evidence/h2t-trace-20261218T035901Z-c8889751/receipt.json)
records exit 0 under the rules above. Twelve images cover 151 retirements,
17 synchronous exceptions including 12 terminal breakpoints, and two MTIs.
The checker compared nine stores and 76 CSR writes including derived entries.
Seventeen one-field mutations were rejected. The additional programs cover
ALU, multiply, taken and untaken branches, subword loads and stores, six CSR
forms, reset reads, M ECALL, an absent CSR, misaligned LW and SW, and a second
timer deadline. This directed sample does not close the broader verification
gaps listed in RESULTS_H2T1.md.

## Integration note (Claude, 2026-12-18)

Drafted by Codex (gpt-6.3-astra, an AI tool) as ADR 0037 and renumbered at merge because four drafts took the same number. Evidence written before the merge still names the draft path. Claude reran the audit before merging; see the rerun evidence id in docs/coordination/HANDOFF.md.
