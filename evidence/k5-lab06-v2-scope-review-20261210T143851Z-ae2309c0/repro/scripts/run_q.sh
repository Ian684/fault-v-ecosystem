#!/bin/bash
cd "$(dirname "$0")"
for n in 2 4 6; do ./flow.sh e2_c11_queue_ge$n 36 engine2_formal "-set P 1" fv2_dot_engine2.sv e2_c11_queue_ge$n.sv > out/e2_c11_queue_ge$n.res 2>&1 & done; wait; cat out/e2_c11_queue_ge*.res
