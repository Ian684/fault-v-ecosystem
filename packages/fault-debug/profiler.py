"""Summarize observed v1 RTL counters without mixing timing denominators."""
from bisect import bisect_right
from hashlib import sha256
import json


def summarize(receipt_path):
    run = json.loads(receipt_path.read_bytes())
    if run.get("exit") != 0 or not run.get("rtl_observations"):
        raise ValueError("profiler requires a successful RTL run receipt")
    log = receipt_path.parent / "rtl/xsim.stdout"
    expected = run["files_sha256"]["rtl/xsim.stdout"]
    boots = [{"terminals": [], "markers": [], "profile": [], "retire": [], "dot4_issue": [], "dot4_busy": [],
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
            elif word in event_names or word in ("FV_TIMING", "FV_FINAL", "FV_PROFILE", "FV_PROFILE_EVENT"):
                index = int(fields[0])
                if not 0 <= index < len(boots):
                    raise ValueError("RTL boot index outside receipt")
                boot = boots[index]
                if word in event_names:
                    boot["traffic"][event_names[word]] += 1
                elif word == "FV_TIMING":
                    boot["markers"].append(tuple(map(int, fields[1:])))
                elif word == "FV_PROFILE":
                    boot["profile"].append(tuple(map(int, fields[1:])))
                elif word == "FV_PROFILE_EVENT":
                    cycle, event = fields[1:]
                    event_cycles = boot[event.lower()]
                    cycle = int(cycle)
                    if cycle <= 0 or (event_cycles and cycle <= event_cycles[-1]):
                        raise ValueError("profile events must be ordered and unique within each event type")
                    event_cycles.append(cycle)
                else:
                    boot["terminals"].append(int(fields[-1]))
    if h.hexdigest() != expected or completions != 1:
        raise ValueError("RTL log hash or completion marker differs from the receipt")

    observations = []
    prior_retired = prior_issues = prior_busy = 0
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
        cpi = issue_fraction = None
        measured = {}
        if boot["profile"] or boot["retire"] or boot["dot4_issue"] or boot["dot4_busy"]:
            profile = boot["profile"]
            if (len(profile) != 2 or set(map(len, profile)) not in ({4}, {5}) or [row[:2] for row in profile] != markers
                    or len(boot["retire"]) != boot["terminals"][0] or cycles is None):
                raise ValueError("RTL profile samples differ from timing or terminal retirements")
            retired, issues = ([(bisect_right(boot[key], row[1])) for row in profile]
                               for key in ("retire", "dot4_issue"))
            if (retired != [row[2] - prior_retired for row in profile]
                    or issues != [row[3] - prior_issues for row in profile]):
                raise ValueError("independently counted events differ from cumulative snapshots")
            prior_retired += len(boot["retire"])
            prior_issues += len(boot["dot4_issue"])
            retired_count, issued_count = retired[1] - retired[0], issues[1] - issues[0]
            if not 0 <= retired_count <= cycles or not 0 <= issued_count <= cycles:
                raise ValueError("RTL profile counts exceed interval")
            cpi = cycles / retired_count if retired_count else None
            issue_fraction = issued_count / cycles
            measured = {"marker_interval_retired": retired_count, "marker_interval_dot4_issues": issued_count,
                        "dot4_issue_cycle_fraction": issue_fraction}
            if len(profile[0]) == 5:
                busy = [bisect_right(boot["dot4_busy"], row[1]) for row in profile]
                active = busy[1] - busy[0]
                if busy != [row[4] - prior_busy for row in profile] or not 0 <= active <= cycles:
                    raise ValueError("DOT4 pipeline occupancy differs from its cumulative snapshots")
                prior_busy += len(boot["dot4_busy"])
                measured.update(marker_interval_dot4_occupied_cycles=active,
                                dot4_pipeline_occupied_cycle_fraction=active / cycles)
            elif boot["dot4_busy"]:
                raise ValueError("missing DOT4 occupancy snapshots")
        observations.append({**measured, "retired_full_firmware": boot["terminals"][0],
                             "marker_interval_cycles": cycles,
                             "word_transactions_full_firmware": traffic,
                             "transaction_bytes_full_firmware": {key: 4 * value for key, value in traffic.items()},
                             "cpi": cpi, "mac_active_utilization": None,
                             "fetch_stall_cycles": None, "load_stall_cycles": None,
                             "custom_stall_cycles": None, "state_hits": None,
                             "state_invalidations": None, "bounds_fallbacks": None})
    return {"source": "v1_rtl_simulation", "run_id": run["run_id"], "hardware_commit": run["hardware_commit"],
            "raw_log_sha256": expected, "scope": run.get("scope"), "boots": observations,
            "denominators": {"retired": "full firmware", "cycles": "GPIO 1 to 2 when present",
                             "measurement_boundary": "instrumented GPIO interval; no L0–L4 classification inferred",
                             "traffic": "full firmware; excluded from the GPIO interval ratios",
                             "cpi": "retired count and cycles in the same GPIO interval when captured",
                             "dot4_pipeline_occupied_cycle_fraction": "at least one valid accelerator DOT4 pipeline stage in the same interval",
                             "mac_active_utilization": "unavailable without per-lane physical activity"}}
