# K6 · FaultStudio and local showcase

The local showcase and waveform workbench open offline. Playback follows the original XSim capture from CRC rejection through two successful boots. The loopback service checks the original VCD hash and invokes FaultDebug to verify the captured data again. [Showcase](../../packages/fault-studio/dist/showcase.html) · [Waveform workbench](../../packages/fault-studio/dist/index.html)

Automated Edge checks covered desktop and mobile layouts, offline playback, event selection, zoom, play and pause, keyboard seek, local navigation, live waveform verification, a live FaultSim run and 11 rejected local requests. [Browser verification and screenshots](../../evidence/k6-studio-demo-20261204T103507Z-bf7e79f8/receipt.json)

FaultStudio invokes the compiler and SDK for the pinned speech and Paderborn ONNX heads. The browser verified the downloadable C, ELF, map and FVP bytes, output comparison and a real FaultDebug breakpoint, SRAM/register read and single step. Speech matched 22 outputs and Paderborn matched eight. Edge also checked independent CLI parity, unlisted model and artifact rejection, concurrent-build refusal and a real compiler subprocess timeout. [Browser results](../../evidence/k6-studio-compiler-20261204T114114Z-0e7bdc99/receipt.json)

The report panel recomputes the pinned v1 RTL task and profiler results through the CLI and labels H0/H1 PPA as historical. It reports when the hardware checkout is missing and shows the v1 target's arbitrary-firmware capability. General workspace selection, cancellation, all required browser scenarios and approved board preparation and ingestion remain open.
