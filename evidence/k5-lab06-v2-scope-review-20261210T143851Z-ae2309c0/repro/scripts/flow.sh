#!/bin/bash
# sby-equivalent flow (sby not installed): yosys -> AIGER -> yosys-abc bmc3 (same engine as the archived .sby: abc bmc3)
# usage: flow.sh <job> <depth> <top> "<chparam args>" <files...>
set -u
job=$1; depth=$2; top=$3; chp=$4; shift 4
cd "$(dirname "$0")"; mkdir -p out; o=out/$job
reads=""; for f in "$@"; do reads="$reads read_verilog -sv -formal src/$f;"; done
cp=""; [ -n "$chp" ] && cp="chparam $chp $top;"
s=$(date +%s)
yosys -q -l $o.yosys.log -p "$reads $cp prep -top $top; hierarchy -smtcheck; async2sync; chformal -assume -early; formalff -clk2ff -ff2anyinit; setundef -undriven -anyseq; opt_clean; flatten; setattr -unset keep; delete -output; opt -full; memory_map; opt -fast; techmap; opt -fast; dffunmap; abc -g AND -fast; opt_clean; stat; write_aiger -I -B -zinit -no-startoffset -map $o.aim $o.aig" > /dev/null 2>&1
yrc=$?
yosys-abc -c "read_aiger $o.aig; fold; strash; bmc3 -F $depth -v" > $o.abc.log 2>&1
arc=$?
res=$(grep -aE 'No output asserted|was asserted in frame' $o.abc.log | tail -1)
case "$res" in *"No output asserted"*) v=PASS;; *"was asserted"*) v=FAIL;; *) v=ERROR;; esac
echo "$job depth=$depth yosys_rc=$yrc abc_rc=$arc verdict=$v secs=$(( $(date +%s)-s )) :: $res"
