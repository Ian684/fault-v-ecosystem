#!/bin/bash
# LAB06: engine2 reproduction (archived: e2_bmc_p1/p4 depth 36, mutants depth 20, abc bmc3) + reachability witnesses
cd "$(dirname "$0")"
F=./flow.sh
$F e2_bmc_p1 36 engine2_formal "-set P 1" fv2_dot_engine2.sv engine2_formal.sv > out/e2_p1.res 2>&1 &
$F e2_bmc_p4 36 engine2_formal "-set P 4" fv2_dot_engine2.sv engine2_formal.sv > out/e2_p4.res 2>&1 &
$F mut_noring 20 engine2_formal "-set P 1" mut_noring.sv engine2_formal.sv > out/mut_noring.res 2>&1 &
$F mut_errissue 20 engine2_formal "-set P 1" mut_errissue.sv engine2_formal.sv > out/mut_errissue.res 2>&1 &
for k in e2_c1_p4_antecedent e2_c2_p4_multi_group_raw e2_c3_p4_rq_m5 e2_c4_p9_antecedent e2_c5_p9_wrapjump e2_c6_p7_antecedent e2_c7_p6_antecedent e2_c8_p3_antecedent e2_c9_queue_full; do
  $F $k 36 engine2_formal "-set P 1" fv2_dot_engine2.sv $k.sv > out/$k.res 2>&1 &
done
wait
cat out/e2_p1.res out/e2_p4.res out/mut_noring.res out/mut_errissue.res out/e2_c*.res
