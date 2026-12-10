#!/bin/bash
# LAB06: attribute engine mutant kills by isolating assertions (archived replay said P9 line 69, P6 line 65)
cd "$(dirname "$0")"
./flow.sh attr_noring_only_p9 20 engine2_formal "-set P 1" mut_noring.sv h_only_p9.sv > out/attr1.res 2>&1 &
./flow.sh attr_noring_no_p9 20 engine2_formal "-set P 1" mut_noring.sv h_no_p9.sv > out/attr2.res 2>&1 &
./flow.sh attr_errissue_only_p6 20 engine2_formal "-set P 1" mut_errissue.sv h_only_p6.sv > out/attr3.res 2>&1 &
./flow.sh attr_errissue_no_p6 20 engine2_formal "-set P 1" mut_errissue.sv h_no_p6.sv > out/attr4.res 2>&1 &
wait; cat out/attr?.res
