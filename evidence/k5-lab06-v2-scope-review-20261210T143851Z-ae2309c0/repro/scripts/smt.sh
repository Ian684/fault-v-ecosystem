#!/bin/bash
# diagnostic: yosys -> SMT2 -> yosys-smtbmc (z3); prints the failing assertion source location
set -u
job=$1; depth=$2; top=$3; chp=$4; shift 4
cd "$(dirname "$0")"; mkdir -p out; o=out/$job
reads=""; for f in "$@"; do reads="$reads read_verilog -sv -formal src/$f;"; done
cp=""; [ -n "$chp" ] && cp="chparam $chp $top;"
yosys -q -l $o.smt.yosys.log -p "$reads $cp prep -top $top; hierarchy -smtcheck; async2sync; chformal -assume -early; formalff -clk2ff -ff2anyinit; setundef -undriven -anyseq; opt_clean; write_smt2 -wires $o.smt2" >/dev/null 2>&1
timeout 1800 yosys-smtbmc -s z3 -t $depth $o.smt2 > $o.smtbmc.log 2>&1
echo "$job rc=$? :: $(grep -aE 'Assert failed|failed\.|PASSED|FAILED|Status' $o.smtbmc.log | tr '\n' ' ' | cut -c1-400)"
