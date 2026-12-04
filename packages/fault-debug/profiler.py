"""Summarize observed v1 RTL counters without mixing timing denominators."""
from hashlib import sha256
import json


def summarize(receipt_path):
    run = json.loads(receipt_path.read_bytes())
    if run.get("exit") != 0 or not run.get("rtl_observations"):
        raise ValueError("profiler requires a successful RTL run receipt")
    log = receipt_path.parent / "rtl/xsim.stdout"
    expected = run["files_sha256"]["rtl/xsim.stdout"]
    boots = [{"terminals": [], "markers": [],
              "traffic": {"dma_reads": 0, "dma_writes": 0, "dot4_reads": 0, "dot4_writes": 0}}
             for _ in run["rtl_observations"]]
    event_names = {"FV_DMA_READ": "dma_reads", "FV_DMA_WRITE": "dma_writes",
                   "FV_ACC_READ": "dot4_reads", "FV_ACC_WRITE": "dot4_writes"}
    h = sha256()
    completions = 0
    with log.open("rb") as stream:
        while raw := stream.readline(1 << 20):
            if not raw.endswith(b"\n"):
                raise ValueError("oversized or truncated RTL log line")
            h.update(raw)
            if not raw.startswith(b"FV_"):
                continue
            word, *fields = raw.decode("ascii").split()
            if word == "FV_SOC_DONE":
                completions += 1
            elif word in event_names or word in ("FV_TIMING", "FV_FINAL"):
                index = int(fields[0])
                if not 0 <= index < len(boots):
                    raise ValueError("RTL boot index outside receipt")
                boot = boots[index]
                if word in event_names:
                    boot["traffic"][event_names[word]] += 1
                elif word == "FV_TIMING":
                    boot["markers"].append(tuple(map(int, fields[1:])))
                else:
                    boot["terminals"].append(int(fields[-1]))
    if h.hexdigest() != expected or completions != 1:
        raise ValueError("RTL log hash or completion marker differs from the receipt")

    observations = []
    for boot, oracle in zip(boots, run["rtl_observations"], strict=True):
        if boot["terminals"] != [oracle["retirements"]]:
            raise ValueError("RTL retired count differs from the receipt")
        traffic = boot["traffic"]
        for prefix, expected_rows in (("dma", oracle["dma"]), ("dot4", oracle["accelerator"])):
            for verb in ("read", "write"):
                if traffic[f"{prefix}_{verb}s"] != sum(row[0] == verb for row in expected_rows):
                    raise ValueError("RTL traffic count differs from the receipt")
        markers = boot["markers"]
        cycles = None
        if markers:
            if [mark for mark, _ in markers] != [1, 2]:
                raise ValueError("profiler requires a single matched interval per boot")
            cycles = markers[1][1] - markers[0][1]
            if cycles <= 0 or run.get("kernel_cycles") != [cycles]:
                raise ValueError("RTL cycles differ from the receipt")
        observations.append({"retired_full_firmware": boot["terminals"][0],
                             "marker_interval_cycles": cycles,
                             "word_transactions_full_firmware": traffic,
                             "transaction_bytes_full_firmware": {key: 4 * value for key, value in traffic.items()},
                             "cpi": None, "mac_active_utilization": None})
    return {"source": "v1_rtl_simulation", "run_id": run["run_id"], "hardware_commit": run["hardware_commit"],
            "raw_log_sha256": expected, "scope": run.get("scope"), "boots": observations,
            "denominators": {"retired": "full firmware", "cycles": "GPIO 1 to 2 when present",
                             "cpi": "requires retired count and cycles over the same interval",
                             "mac_active_utilization": "requires active cycles in the intended interval"}}
