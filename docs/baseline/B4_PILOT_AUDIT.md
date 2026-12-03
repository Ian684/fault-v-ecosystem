# B4 pilot raw-log audit

The ecosystem recomputed window counts, cycle differences, steady medians, returned labels, halt status and bad accesses from two completed GAP streaming RTL logs. Both matched the supplied labels for all 16 windows. The audit rechecks reported RTL outputs against the supplied oracle labels. No new core run or independently computed labels are claimed.

| B4 pilot firmware | Cold cycles | Steady median cycles | Matched classes |
| --- | ---: | ---: | ---: |
| Initial C | 12,271,312 | 1,765,186 | 16/16 |
| Matched-structure plain C, streaming | 5,174,100 | 608,113 | 16/16 |

The newer number belongs to the GAP pilot at hop 128. The other configurations and the primary speech assessment at hop 256 are tracked separately. Raw logs identify the ROM and DMEM filenames. The audit records current file hashes separately because these logs lack run-time hash binding. The same reported model basename appears in more than one candidate export. Formal comparison requires the exact model, inputs, ELF/ROM/DMEM, compiler flags and run configuration.

Matching the C structure reduces a firmware confound. A cross-core comparison must also account for memory latency, core configuration and cycle boundaries. If wrapper processes are run concurrently, isolate their working directories or serialize them. The current wrapper writes a shared `pico_args.txt` read at testbench startup. These two raw logs named the expected ROM/DMEM files.

Receipt and local copies of the audited logs and summaries: `evidence/b4-audit-20261203T110648Z-25034ed7/receipt.json`.

The later read-only audit verified GAP full recomputation at 5,169,145 steady cycles and the flat seed 2 pilot stream at 927,113 steady cycles. Both matched 16/16 supplied labels at hop 128. Flat seed 2 is distinct from the frozen speech flat seed 1 model and its 256-sample hop. [GAP audit](../../evidence/b4-audit-20261203T114323Z-5ab5e2a8/receipt.json) · [Flat audit](../../evidence/b4-audit-20261203T114323Z-620003b0/receipt.json)

The subsequent flat seed 2 full-recomputation log also matches 16/16 supplied labels and has a steady median of 5,412,468 cycles at hop 128. [Flat recomputation audit](../../evidence/b4-audit-20261203T131224Z-def42b46/receipt.json)
