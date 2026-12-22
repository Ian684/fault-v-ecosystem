# ADR 0048: LAB04 pilot on ECG, and synthesis of the simulated cores

Date: 2026-12-22. Status: development evidence. LAB04 stays PARTIAL. The registration needs the hardware session and the owner's approval.

## Context

ADR 0038 requires at least 30 independent paired units for an external-core comparison that is not "limited". Only the ECG domain of hardware ADR-0037 has them (30 patients). Nobody had run B3, B4 or B5 on it. A registration has to fix, before the run, how many hops each cell uses, and it needs to know that the cores are exact and how long the run takes.

## Decision

1. `tests/run_lab04_ecg.py` runs both frozen ECG models on B3, B4 and B5 at hop 32, 64, 128 and 256. It imports the staging, firmware edits and trace checks of ADR 0038 unchanged. It adds the models, the number of hops per cell and a stack monitor.
2. Input is seeded noise and the PTB-XL tune fold (fold 9), checked against the hash in the hardware's gate manifest. Fold 10 is the test fold. The script has no path to it.
3. The number of hops per cell is the largest that links in 16 KiB of data memory on all three cores. The script shows that one more hop does not link.
4. Class and logits of every hop are compared with `packages/fault-lab/int8_reference.py`, recomputed over the whole prefix. Six changes per trace have to be rejected.
5. `tests/run_lab04_synth.py` synthesizes the three cores with the parameters that the simulated testbenches set, read from the staged files.
6. `docs/coordination/LAB04_REGISTRATION_INPUT.md` is the proposal for the registration. `tests/lab04_registered.py` now takes the registered number of hops and uses the same hop indices on both sides.

## Result

- `lab04-ecg-pilot-20261222T081335Z-b7487064`: 48 simulations, 2,688 hops, 0 mismatches, 288 changed traces rejected. At least 700 bytes of stack stay free. Hop 32 and 64 leave at least 40 warm hops for both models. Hop 128 and 256 do not.
- On `ecg5_gap` at hop 32, CV32E40P with Xpulp needs 23,153 cycles. The frozen B10 records need 23,130. That cell is expected to end as NO_CLAIM.
- `lab04-synth-20261222T084021Z-d3a1bc31`: B3 2,684 LUT, B4 1,483 LUT, B5 6,877 LUT. B5 misses the 20 ns clock by 1.55 ns in the synthesis estimate. The earlier runs `k5-external-synth-*` used other parameters than the simulation (no fast multiplier and no barrel shifter for B4, no Xpulp for B5). They stay as the record of those configurations.

## Limits

- Development data only. The pilot and the B10 records use different ECG records, so their ratio is a planning number.
- The size of the effect is now known before the registration. The proposal says so.
- The receipt does not hash `tests/lab04_ecg_build.sh`. The commit that adds the evidence pins it.
- Simulated B3 cycles are slow to produce: up to 293 seconds for one stream. A build with `-O3` gave the identical log 2.2 times faster (checked once, not used for the evidence).

## Reproduction

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_lab04_ecg.py
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_lab04_ecg.py --verify evidence/lab04-ecg-pilot-20261222T081335Z-b7487064
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_lab04_synth.py --vivado D:/Xilinx/Vivado/2022.2/bin
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_lab04_synth.py --verify evidence/lab04-synth-20261222T084021Z-d3a1bc31
```

The pilot takes about 16 minutes with four processes, the synthesis about 6.
