# Bound 2.0 compiler and firmware (do not edit)

Exact bytes of `v2/tools/fv2c.py` and `v2/runtime/fw2/{build.sh,crt0.S,link.ld,fv2_main.c}` at the locked
hardware commit of `fv2-pynq-k4_75`. `fv v2 compile` checks every file against the manifest's `bound_files`
sha256 before use and refuses on any difference. Update only together with a new locked manifest.
