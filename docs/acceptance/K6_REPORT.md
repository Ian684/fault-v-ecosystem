# K6 · FaultStudio and local showcase

The local showcase and waveform workbench open offline. Playback follows the original XSim capture from CRC rejection through two successful boots. The loopback service checks the original VCD hash and invokes FaultDebug to verify the captured data again. [Showcase](../../packages/fault-studio/dist/showcase.html) · [Waveform workbench](../../packages/fault-studio/dist/index.html)

Automated Edge checks covered desktop and mobile layouts, offline playback, event selection, zoom, play and pause, keyboard seek, local navigation, live waveform verification, a live FaultSim run and 11 rejected local requests. [Browser verification and screenshots](../../evidence/k6-studio-demo-20261204T103507Z-bf7e79f8/receipt.json)

K6 remains in progress. The compiler, simulator, device preparation and report workflows still require integration and complete browser scenarios.
