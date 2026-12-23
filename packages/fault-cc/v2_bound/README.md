# Bound 2.0 compiler and firmware (do not edit)

Exact bytes of `v2/tools/fv2c.py` and `v2/runtime/fw2/{build.sh,crt0.S,link.ld,fv2_main.c}` at hardware commit
`adf656b`, the `hardware_commit` of both 2.0 targets. `fv v2 compile` checks every file against the target
manifest's `bound_files` sha256 before use and refuses on any difference. Update only together with new locked
manifests (ADR 0058).
