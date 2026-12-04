# K5 · Debug and evidence

FaultDebug passed 23 directed simulator scripts and seven rejection controls. It replayed ten distinct SDK firmware packages and localized six deliberate trace changes by retirement index and field. The VCD reader passed 15 four-state and malformed-input fixtures, and it verified the CRC and terminal signals in an actual two-boot v1 ASIC capture. [Debug and waveform evidence](../adr/0014-functional-debug-evidence.md)

The RTL profiler matched word traffic for six trained-model scheduling traces and one DMA trace. The capture contains a full-firmware retirement count and, when instrumented, a separately delimited GPIO interval. CPI and MAC utilization stay unknown for these records. A separate upstream G2 profile has a matched interval and a reconciled CPI of 7.296. [Seven RTL traces](../../evidence/k5-debug-profile-20261204T102015Z-c6780755/receipt.json) · [G2 summary audit](../../evidence/k3-g2-profile-20261204T092544Z-339d3a26/receipt.json)

K5 remains in progress. Complete execution-level mutation controls, matching counter coverage, independent core certificates and the remaining FaultLab acceptance.
