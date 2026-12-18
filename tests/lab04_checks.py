"""Independent checks for the LAB04 probe and separate frozen, descriptive pairs."""
import json
import re
import statistics
import tarfile
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ports(log):
    result = []
    for line in log.splitlines():
        if line.startswith("PORT"):
            tag, cycle, ns, word = line.split()
            require(tag == "PORT" and re.fullmatch("[0-9a-fA-F]{8}", word), line)
            result.append((int(cycle), int(ns), int(word, 16)))
    return result


def check(events, refs):
    """Compare every write against a full-window oracle, count 10 ns clocks independently."""
    pos = 0
    cycles = []
    prev = (-1, -1)
    for w, ref in enumerate(refs):
        frame = [0xf3000000 | w, 0xf2000000 | w, *ref["logits"], ref["cls"], 0xf4000000 | w]
        packet = events[pos:pos + len(frame)]
        require(len(packet) == len(frame), "short trace")
        for (cycle, ns, word), expected in zip(packet, frame):
            require(word == int(expected) & 0xffffffff, f"word {w}: {word} != {expected}")
            require(cycle > prev[0] and ns > prev[1], "ordering")
            require(ns - packet[0][1] == 10 * (cycle - packet[0][0]), "clock disagreement")
            prev = cycle, ns
        cycles.append(packet[-2][0] - packet[0][0])
        pos += len(frame)
    require([e[2] for e in events[pos:]] == [1], "completion")
    return cycles


def recompute(values):
    import numpy as np
    # Resample indices, retaining both measurements together in each ratio.
    indices = np.random.default_rng(20261203).integers(len(values), size=(2000, len(values)))
    medians = sorted(statistics.median(values[i] for i in row) for row in indices)

    def percentile(p):
        x = p * 1999
        i = int(x)
        return medians[i] + (x-i) * (medians[i+1] - medians[i])
    return statistics.median(values), [percentile(.025), percentile(.975)]


def compare(item, median, ci, n):
    require(item["limited"] is True and item["n_ok"] == item["n_units"] == n
            and item["failed_or_missing"] == [] and item["metric"] == "l2", "unit coverage")
    require(item["median"] == median and item["ci95"] == ci, "statistics")


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise ValueError("negative control escaped " + fn.__name__)


def frozen(reg, order, hashes, summary, archive, cells, cores):
    import hashlib
    workloads = {w["model"]: w for w in reg["workloads"]}
    require(reg["frozen"] and reg["warmup_hops"] == 3 and
            reg["bootstrap"] == {"seed": 20261203, "draws": 2000}, "registration")
    require(set(cores) <= workloads["kws10_primary_flat"]["rejected_capacity"].keys()
            and not set(cores).intersection(workloads["kws10_gap"]["configs"]), "speech scope")
    pins = {name.lstrip("*"): digest for digest, name in
            (line.split() for line in hashes.decode().splitlines())}
    expected = {"_".join(map(str, row)) + ".json" for row in order["order"]}
    require(set(pins) == expected and len(expected) == order["n"] == 1992, "order")
    records = {}
    with tarfile.open(archive) as tar:
        for entry in tar:
            name = Path(entry.name).name
            data = tar.extractfile(entry).read()
            require(name not in records and hashlib.sha256(data).hexdigest() == pins.get(name), name)
            r = json.loads(data)
            require(name == "{config}_{model}_{hop}_{unit}.json".format(**r), "identity")
            records[name] = r
    require(records.keys() == expected, "incomplete archive")
    reported = [p for p in summary["pairs"] if p["base"] in cores and p["cand"] == "B10"]
    require(len(reported) == 30, "pair count")
    result = []
    for model, hop in cells:
        units = sorted(workloads[model]["units"])
        require(len(set(units)) == len(units) == (6 if model.startswith("pu") else 9), "units")
        for core in cores:
            rows = []
            for unit in units:
                suffix = f"_{model}_{hop}_{unit}.json"
                a, b = records[core+suffix], records["B10"+suffix]
                for r in (a, b):
                    require(r["status"] == "OK" and r["exact"] is True and
                            len(r["l2"]) == r["hops_checked"] == r["hops_ok"] > 3
                            and min(r["l2"]) > 0, "failed or missing hops")
                require(a["l2"] == [h["cycles"] for h in a["hops"]] == a["l3"]
                        and a["first_end"] != hop - 1 and b["epoch_at"] is None, "legacy boundary")
                left, right = [statistics.median(r["l2"][3:]) for r in (a, b)]
                rows.append(dict(unit=unit, first_end=a["first_end"], windows=len(a["l2"]),
                                 b10_windows=len(b["l2"]), baseline=left, b10=right, ratio=left/right))
            median, ci = recompute([r["ratio"] for r in rows])
            item, = [p for p in reported if (p["base"], p["model"], p["hop"]) == (core, model, hop)]
            compare(item, median, ci, len(rows))
            for edit in (dict(median=0), dict(ci95=[0, 0]), dict(n_ok=0), dict(limited=False)):
                reject(compare, item | edit, median, ci, len(rows))
            result.append(dict(base=core, model=model, hop=hop, units=rows, median=median, ci95=ci,
                               limited=True, gate_credit=False))
    return result


def traces(folder, cells, cores, reference):
    results = []
    for model, hop in cells:
        refs = reference(model, hop)
        for core in cores:
            log = (folder / f"{core}_{model}_{hop}.log").read_text()
            halt = {"B3": "cause=9", "B4": "trap=1", "B5": "done=1"}[core]
            require("HALT " + halt + " status=1 " in log and "TIMEOUT" not in log and
                    (core == "B3" or "bad_access=0" in log) and "DONE" in log, f"{core} halt")
            events = ports(log)
            cycles = check(events, refs)
            for idx, field in [(0, 2), (1, 0), (2, 1), (2, 2), (len(refs[0]["logits"])+2, 2)]:
                corrupt = events.copy()
                row = list(events[idx])
                row[field] ^= 1
                corrupt[idx] = tuple(row)
                reject(check, corrupt, refs)
            reject(check, events[1:], refs)
            results.append(dict(core=core, model=model, hop=hop, first_end=hop-1,
                                cold=cycles[:3], warm=cycles[3:], median=statistics.median(cycles[3:])))
    return results
