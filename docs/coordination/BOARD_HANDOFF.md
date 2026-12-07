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
