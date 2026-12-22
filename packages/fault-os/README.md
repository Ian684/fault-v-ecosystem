# fault-os

FaultOS runs bounded continuations in a single thread on the v1 bare-metal SDK. An instance has four task slots, 128 aligned workspace bytes and a four-message FIFO per task. Callbacks receive a byte workspace and return yield, wait, finish or fail. A dispatch limit counts callback invocations. A callback must return on its own. The reset function drops tasks and queues while retaining task generations so old handles stay invalid. Initialize the scheduler once per cold boot.

Round robin is the default example policy. Priority aging adds a waiting score to the task priority and uses the round-robin cursor to break ties. Sending wakes a waiting receiver. Full queues reject the new message. An explicit wake supports externally serviced events. A trailing canary detects an overwritten workspace guard at dispatch. The shared C stack is reserved by the SDK linker. The scheduler measures logical dispatches. The v1 core has no timer or interrupt, so this scheduler never preempts a callback; the 2.0 H2T target does (below).

`fault_os_job.h` uses the SDK's v1 DMA and DOT4 HAL. A manager holds one job across both engines until completion has been consumed or drained. Source and destination ranges must fit in application DMEM or the separate scratch memory. The driver excludes the shared stack and rejects read/write overlap. Applications keep the leased buffers reserved until the manager releases them. Call service between dispatches for one status poll. Cancelled jobs drain and preserve the cancellation flag for the current owner. A retired owner receives no completion. Initialize the manager once while both engines are idle.

```sh
python -B tests/run_os_v1.py --policy round_robin --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
python -B tests/run_os_v1.py --policy priority_aging --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
python -B tests/run_os_v1.py --jobs --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
```

The dispatch example has three engineering counter tasks. It checks quotas, round-robin order, FIFO backpressure, the workspace guard and stale handles. The job exercise checks raw DMA and DOT4 transactions. The integrated example runs two trained INT8 feature classifiers alone and jointly with a counter task. [Training and RTL receipts](../../docs/adr/0013-v1-cooperative-runtime.md)

Run `fv.py os status`, `fv.py os tasks` or `fv.py os memory` with the path to a completed run receipt for offline inspection. The v1 application uses UART TX for its completion marker. The monitor reads captured results.

The three-mix engineering report includes completed work, throughput per million RTL cycles, logical ready-wait quantiles and code, static RAM and observed stack cost. It uses separate timing and dispatch-trace runs with matching workload identities. [Matched engineering report](../../evidence/k4-os-policy-20261207T115256Z-301608d5/receipt.json)

Build the integrated application without the test harness:

```sh
python -B fv.py os build --target fv1-asic-core --models evidence/k4-os-model-fit-20261204T100125Z-30784f6b/receipt.json --output-dir build/faultos
python -B fv.py sim run build/faultos/firmware.fvp --target fv1-asic-core --max-steps 2000000
```

`--policy` selects `round_robin` or `priority_aging`; `--mix` selects `balanced`, `speech_first` or `bearing_first`. The build recomputes every stored tune logit before writing `models.h`. A completed run halts with UART `I` and program status 1.

## Fault-V 2.0

`fault_os_seq.h` is the job driver of the 2.0 sequencer: one job at a time, one completion per job, cancel, drain and recovery. `fault_os_seq_ctx.h` lets several models share that sequencer by saving and restoring each model's ring state; it needs the context registers of `fv2-pynq-h2t-k4_62` and must not be used on `fv2-pynq-k4_75`. [Two models and one other task on the board](../../docs/adr/0043-v2-int04-o02-h2t-board-ready.md)

`h2t1/preempt.S` and `h2t/preempt_board.S` are the context switch for real timer preemption on H2T. The first runs in the H2T-1 core testbench, the second in the board image. [Preemption](../../docs/adr/0039-o02-h2t1-preemption.md)
