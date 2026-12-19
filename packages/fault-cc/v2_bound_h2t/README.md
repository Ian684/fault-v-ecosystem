# Bound 2.0 compiler and firmware for fv2-pynq-h2t-k4_62 (do not edit)

Exact bytes of `v2/tools/fv2c.py` at hardware commit `80e8693` (the second target's `hardware_commit`) and of
`v2/runtime/fw2/{build.sh,crt0.S,link.ld,fv2_main.c}`, which are byte-equal to the k4_75 set in `../v2_bound/`.
`fv v2 compile` picks the vendored set whose every file matches the target manifest's `bound_files` and refuses
when none does (ADR 0041). Update only together with a new locked manifest.
