# Board handoff

## Verified research bundle

Claude’s G8 hardware run used the PYNQ-Z2 and the K4_75 bitstream at an observed PL clock of 76.923077 MHz. The archived bundle is `E:\Codex\Fault_V2_Diamond\data\derived\board\bundles\K4_75_speech_test`. It contains the bitstream, HWH, boot images, job manifest and frozen speech stream. The original 30-minute receipt is under `E:\Codex\Fault_V2_Diamond\data\board_runs\g8_stress`. Use `tests/audit_g8_board.py` to verify the exact bundle and stored board output locally. Keep input audio and original board data in their current local storage.

```powershell
../Fault_V2_Diamond/venv/Scripts/python.exe -B tests/audit_g8_board.py --hardware ../Fault_V2_Diamond/fault-v --data ../Fault_V2_Diamond/data
```

The output identifies the hardware commit, individual bundle hashes, model hash, original and stress receipt hashes, elapsed time, reboot segments and counts of distinct and replayed windows. The script verifies the stored board data without connecting to the board or loading an overlay.

## Next ecosystem deployment

A full ecosystem board session still needs an owner-approved v2 target manifest and a matching deployment bundle for the SDK-generated firmware. The G8 speech bundle used Claude’s research firmware. Its successful receipt applies to the shared speech stress test. Scenarios A–C require their own matching artifacts.

For that session, record the board and candidate identity, clock, bitstream and HWH hashes, model and firmware hashes, start and end UTC timestamps, and raw host output. The approved bundle will determine exact programming commands, the output folder, expected device register values and the recovery image. On an identity mismatch, missing terminal record, timeout or repeated MMIO error, retain the logs and stop that deployment before attempting recovery. Return the raw receipt stream, manifest, host log and device output for independent verification.

## Approval needed from the owner

Identify the authoritative v2 source commit and target manifest. The manifest must bind the supported user-firmware loader, ABI, memory map, the matching PYNQ-Z2 bitstream and HWH digests, and the approved recovery method. Name which device and bundle may be used, or designate the board operator who will return the matching raw receipts. The G8 research bundle remains the source for INT06. That bundle alone does not authorize loading another image or establishing ecosystem firmware-to-board compatibility.

After the manifest and programming scope are supplied, verify their identities before preparing the A–C handoff. The handoff can use owner-operated deployment and offline receipt return. Credentials are not part of the receipt.

## Candidate prepared for first Scenario A board run

K4_75 uses the AXI BOOT_ADDR/BOOT_DATA word loader while the PL SoC is held in reset. The existing SDK Scenario A ROM completed two fresh XSim boots with candidate 4, ID 0xF2B00100, halt cause 9 and PSTAT 1. Claude source and original bit/HWH were read only. The previously recorded board address 192.168.2.99 returned both local ICMP probes. The local review ZIP under .tooling/K4_75-scenario-a-board-review-448148d7.zip contains the matching bit/HWH, SDK word image and manifest. SHA-256 is d24646846360845221925560041183ad8a33d06bd4b3c1d03a8eb6249c328646. Authorize loading this specific temporary PL overlay and running this smoke test before programming. [RTL receipt](../../evidence/k8-k4-sdk-boot-20261207T060253Z-448148d7/receipt.json)

The owner approved loading K4_75 for this Scenario A smoke test. The board accepted the pinned SSH host key, but rejected both the default noninteractive identity and the existing board-specific identity for the xilinx account. Nothing was uploaded or programmed. The board runner and four bundle files are staged in .tooling/K4_75-scenario-a-execution. The runner supports a local --check-only mode, verifies all three payload digests, requires --program, and writes a new JSONL receipt. It stops the test SoC after completion or after an error on the identified overlay.

Owner-approved physical Scenario A execution completed through the interactive Windows session. K4_75 at 76.923077 MHz loaded the SDK ROM twice, with halt cause 9 and PSTAT 1 each time. The board clock reported an older calendar date than the Windows host; the raw time stamps are preserved. The selected overlay remains loaded and the runner placed the SoC in reset after the test. [Verified receipt](../../evidence/k8-k4-physical-a-20261207T060841Z-cb5c3eb0/receipt.json)

The separate Scenario A telemetry binary emits the two copied words, DOT4 score and DMA progress through the existing K4 result FIFO. Both XSim boots validated exact words and CRC. It uses the same K4 overlay and a different SDK ROM. The staged runner and manifest are under .tooling/K4_75-scenario-a-telemetry. The staged operation awaits owner approval and interactive SSH login. FIFO output does not observe the external UART waveform or native GPIO pins. [Telemetry XSim receipt](../../evidence/k8-k4-sdk-boot-20261207T061029Z-17bf27e4/receipt.json)

The owner authorized the telemetry run. Both physical boots returned the expected four FIFO words, the XSim cycle stamps and CRC `b27929a1`. Native UART and GPIO pins remain outside this capture. [Verified board receipt](../../evidence/k8-k4-physical-a-20261207T061638Z-3625f0ff/receipt.json)

For the next approved run, use `packages/fault-sdk/run_k4_board_once.sh` from Ubuntu-D with the staged bundle directory, a new receipt directory, the pinned Windows known_hosts file and `--program`. The script opens one noninteractive SSH master for upload, execution and receipt download. It requires a working board account key and preauthorized noninteractive privilege.

- The Scenario B Paderborn GAP bundle has two matching staged K4 RTL boots. It is staged under .tooling/K4_75-scenario-b-pu3-gap and uses the same overlay. Both frozen payload and full results are checked. The Verilator adapter removes two input default expressions from a staging copy because the board wrapper wires both ports explicitly. [K4 RTL receipt](../../evidence/k8-k4-sdk-boot-20261207T062608Z-93459e5f/receipt.json)

- The Paderborn GAP bundle ran twice on PYNQ-Z2 K4_75 after a single shared SSH login and a separate interactive sudo prompt. The board returned all 791 input words consumed each time, correct classification output and CRC. Tar and receipt reads over the shared SSH session were used after multiplexed SFTP failed to transfer files. [Physical receipt](../../evidence/k8-k4-physical-b-20261207T063350Z-0b2fc460/receipt.json)

The speech model subsequently used the same authenticated SSH connection as the bearing model. Each privileged run required its own board sudo authentication. Both domains have two verified physical boots. [Speech physical receipt](../../evidence/k8-k4-physical-b-20261207T063605Z-1ae4f8dd/receipt.json)

Scenario C ran twice through the same shared SSH session, reusing the K4_75 overlay on the PYNQ-Z2. Both standalone and joint inference counts, non-AI dispatch count and CRC were independently verified. This capture covers the normal workload. [Board receipt](../../evidence/k8-k4-physical-c-20261207T064515Z-7c1e97df/receipt.json)

Scenario C recovery completed two physical K4_75 boots. The firmware checks that the conflict delivers exactly one error, the destination sentinel remains intact, DMA drains all 256 words, and DOT4 retry returns 10. Both result words and CRC were independently checked. [Board receipt](../../evidence/k8-k4-physical-c-20261207T064802Z-21ba805b/receipt.json)

The owner requested zero further password prompts. The next-run helper now uses BatchMode for all SSH connections and sudo -n for the board runner. If approved noninteractive privileges are unavailable, it will exit and leave the board workload unexecuted. Existing board and account policy were left intact.

Pass `--prepare` to build and inspect the local transfer archive. The archive takes its runner from the SDK checkout so an older copy inside a staged bundle cannot be selected. The separate owner-approved execution path uses `--program` and uploads the same archive format. The device-side runner holds the exclusive board lock and applies the established boot and runtime deadlines. The local verification rejected a changed copy of the actual bitstream before creating a deployment directory. [Local transfer verification](../../evidence/k1-k4-transport-prepare-20261207T132254Z-a0adfb50/receipt.json)
