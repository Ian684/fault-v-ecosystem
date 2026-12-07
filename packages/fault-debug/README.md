# fault-debug

FaultDebug runs scripts against FaultSim firmware and reads captured v1 RTL evidence offline. Breakpoints and watchpoints are simulator features. The script reports the reason for stopping, and memory views return unknown bytes explicitly.

```sh
python -B fv.py debug script app.fvp commands.json --target fv1-asic-core --symbols firmware-symbols.stdout --listing disassembly.stdout
python -B fv.py debug diff run-a.jsonl run-b.jsonl
python -m pip install -r packages/fault-debug/requirements.txt
python -B fv.py debug waveform waveform.vcd --signal tb_soc_dma.gpio_out
python -B fv.py debug profile receipt.json
```

The script format is a JSON array of operations such as `{"op":"break","address":"main"}`, `{"op":"run","limit":1000}`, `{"op":"registers"}`, and `{"op":"memory","address":"0x10000000","size":16}`. Use `step` to advance through a breakpoint. SRAM watchpoints track CPU read or write access. The HDL waveform reader preserves X and Z and emits timestamps in femtoseconds. The profiler labels its measurement intervals and uses null where a denominator is unavailable. [Contracts and receipts](../../docs/adr/0014-functional-debug-evidence.md)
For an archived K4_75 FIFO capture, run `python -B fv.py debug board-profile <receipt.json> --receipt-sha256 <digest>`. The offline profile verifies the board identity, raw capture hash, terminal status, timestamps within each FIFO and the word CRC. The reported FIFO tick span is measured from the first to the last emitted word. CPI and MAC utilization are unavailable in these captures and physical single-step is disabled.
