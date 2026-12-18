"""LAB10: independent G10 integer replay and observed class-interval certificates."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import secrets
import shutil

import numpy as np

from lab10_sim import PIN, RAW, ROOT, CACHE, blob, capture, cells, trace_length, wsl

RUN = "evidence/runs/g10_frozen_20261210T085408Z_e2cd0de/runs/"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def signed(a, width):
    limit = 1 << (width-1)
    require(np.min(a) >= -limit and np.max(a) < limit, f"signed {width} overflow")
    return a


def quant(a, layer):
    # ReLU eliminates negative results. For positive values add half before flooring.
    signed(a, 32)
    m, s = layer["M"], layer["shift"]
    require(0 < m < 32768 and 0 <= s <= 31, "round parameters")
    z = signed(np.maximum(a, 0)*m, 48)
    return np.minimum(127, (z + (2**s)//2) >> s)


def weights(layer):
    w = signed(np.array(layer["weight"], dtype=np.int64), 8)
    b = signed(np.array(layer["bias"], dtype=np.int64), 32)
    # Triangle inequality covers every partial sum, including Pos and box updates.
    signed(abs(b) + 128*abs(w).reshape(len(b), -1).sum(axis=1), 32)
    return w, b


def features(model, x, hop):
    require(x.ndim == 1 and x.dtype.kind == "i", "sensor type")
    a = signed(x.astype(np.int64), 8)[:, None]
    jump = hop
    for layer in model["convs"]:
        w, b = weights(layer)
        k, s = layer["k"], layer["s"]
        require(jump % s == 0, "unaligned hop")
        jump //= s
        padded = np.pad(a, ((k-1, 0), (0, 0)))
        patches = np.lib.stride_tricks.sliding_window_view(padded, k, axis=0)[s-1::s]
        a = quant(patches.reshape(len(patches), -1) @ w[:, :, ::-1].reshape(len(b), -1).T + b, layer)
    # Gather frame-major windows, including each layer's epoch zero history.
    padded = np.pad(a, ((32, 0), (0, 0)))
    windows = padded[np.arange(jump, len(a)+1, jump)[:, None]+np.arange(32)]
    w, b = weights(model["fc1"])
    xmax = windows.max(axis=2)
    pos = np.maximum(w, 0).reshape(16, 32, -1).sum(axis=2)
    require(pos.max() < 65536, "Pos overflow")
    upper = quant(xmax @ pos.T + b, model["fc1"])
    hidden = quant(windows.reshape(len(windows), -1) @ w.T + b, model["fc1"])
    require(np.all(hidden <= upper), "hidden exceeds bound")
    w, b = weights(model["fc2"])
    signed(abs(b) + 127*abs(w).sum(axis=1), 24)
    require(np.all(abs(b) + 127*abs(w).sum(axis=1) < 2**22), "absent class dominance")
    logits = signed(hidden @ w.T + b, 24)
    return xmax, upper, hidden, logits


def box(model, upper, hidden, step):
    require(0 <= step <= 16, "step")
    w, b = weights(model["fc2"])
    fixed = b + w[:, :step] @ hidden[:step]
    tail = w[:, step:]*upper[step:]
    lo = fixed + np.minimum(tail, 0).sum(axis=1)
    hi = fixed + np.maximum(tail, 0).sum(axis=1)
    return signed(np.pad(np.stack([lo, hi], axis=1), ((0, 10-len(b)), (0, 0)),
                         constant_values=-(1 << 22)), 24)


def verdict(bounds, cls):
    signed(bounds, 24)
    require(np.all(bounds[:, 0] <= bounds[:, 1]), "inverted interval")
    return bool(bounds[cls, 0] > np.delete(bounds[:, 1], cls).max())


def check_decision(bounds, logits, cls, accepted):
    require(type(cls) is int and cls == int(logits.argmax()), "class")
    require(accepted is verdict(bounds, cls), "strict verdict")


def check_record(rec, ident, data, samples):
    cfg, key, hop, unit = ident
    require((rec["config"], rec["model"], rec["hop"], rec["unit"]) == ident, "identity")
    require(rec["status"] == "OK" and rec["epoch_at"] is None and rec["stream_samples"] == samples,
            "stream")
    require(rec["rtl_params"] == dict(CPU_REQ_REG=1, CPU_REQ_DEC=1, SEQ_CERT=1, SEQ_CSCHEME=1), "RTL")
    n = len(data[0])
    require(n == rec["hops_checked"] and n > 0, "count")
    for i, (cls, step, cert, logit) in enumerate(zip(rec["cls"], rec["cert_steps"], rec["certified"],
                                                      data[3], strict=True)):
        require(type(step) is int and 0 <= step <= 16, "step")
        require(cert or step == 16, "premature fallback")
        yield i, cls, step, cert, logit


def parse(raw, k, count):
    rows = []
    words = []
    ends = 0
    for line in raw.decode().splitlines():
        tag, *fields = line.split()
        if tag == "OUT":
            cycle, word = fields
            require(len(word) == 8, "output width")
            words.append(int(word, 16))
        elif tag == "START":
            rows.append(dict(start=list(map(int, fields)), X=[], H=[], BOX=[]))
        elif tag in ("X", "H", "BOX"):
            rows[-1][tag].append(list(map(int, fields)))
        elif tag == "END":
            require(fields[-1] == f"hops={count}", "END")
            ends += 1
        else:
            require(tag in ("MACS", "-"), line)
    require(ends == 1 and len(rows) == count and len(words) == count*(k+7), "incomplete trace")
    for i, row in enumerate(rows):
        row["out"] = words[i*(k+7):(i+1)*(k+7)]
    return rows


def check_trace(row, model, epoch, index, ref, recorded):
    xmax, upper, hidden, logits = ref
    fc = model["fc1"]
    require(row["start"][0] == epoch, "epoch")
    require(row["start"][1:] == [fc["M"], fc["shift"]], "rounding")
    require(row["X"] == [[j, int(x)] for j, x in enumerate(xmax)], "maxima")
    out = row["out"]
    cls, status, end = out[-5:-2]
    require(out[:2] == [0xf3000000+index, 0xf2000000+index] and end == 0xf4000000+index, "hop")
    step, accepted = status >> 16, bool(status & 4)
    require((cls, step, accepted) == recorded, "archive disagreement")
    expected = (step << 16) | 3 | ((cls << 8) | 4 | (8 if step < 16 else 0) if accepted else 64)
    require(status == expected, "status")
    payload = [0x80000000]*len(logits) if accepted else [int(x) & 0xffffffff for x in logits]
    require(out[2:-5] == payload, "logit contract")
    require(row["H"] == [[j, int(x)] for j, x in enumerate(hidden[:step])], "hidden")
    require(len(row["BOX"]) == step+1, "scan count")
    for j, scan in enumerate(row["BOX"]):
        bounds = box(model, upper, hidden, j)
        ok = verdict(bounds, cls)
        require(scan[0] == j, "scan round")
        require(scan[1:4] == [int(ok), cls if ok else 0, 0], "scan verdict")
        require(scan[4:20] == upper.tolist(), "U")
        require(scan[20:] == bounds.flatten().tolist(), "margin")
    check_decision(bounds, logits, cls, accepted)


def controls(row, *args):
    from copy import deepcopy
    rejected = {}

    def reject(name, fn):
        try:
            fn()
        except ValueError as exc:
            rejected[name] = str(exc)
        else:
            raise AssertionError("accepted "+name)

    for name, field, index in (("stale epoch", "start", 0), ("wrong quantization shift", "start", 2),
                               ("wrong round", "BOX", 0), ("forged U", "BOX", 4),
                               ("forged margin", "BOX", 20), ("forged verdict", "out", -4)):
        bad = deepcopy(row)
        target = bad[field][-1] if field == "BOX" else bad[field]
        target[index] += -1 if field == "start" else (4 if field == "out" else 1)
        reject(name, lambda: check_trace(bad, *args))
    tie = np.array([[7, 7], [7, 7]])
    reject("certified tie", lambda: check_decision(tie, tie[:, 0], 0, True))
    reject("wrong tie class", lambda: check_decision(tie, tie[:, 0], 1, False))
    reject("overflow", lambda: check_decision(tie + (1 << 23), tie[:, 0], 0, False))
    reject("MAC overflow", lambda: quant(np.array([1 << 31]), args[0]["fc1"]))
    return rejected


def digest(raw):
    return sha256(raw).hexdigest()


def audit(logs):
    from concurrent.futures import ThreadPoolExecutor
    registered = cells()
    require(len(set(registered)) == len(registered) == 306, "registered population")
    models, streams, records, totals, results = {}, {}, {}, Counter(), {}
    reg = json.loads(blob("benchmarks/g10/registry.json"))
    inputs = {}
    for key in sorted({item[1] for item in registered}):
        path = reg["models"][key]
        raw = blob(path)
        models[key] = json.loads(raw)
        inputs[path] = digest(raw)
    traces = {}
    with ThreadPoolExecutor(4) as pool:
        for ident in registered:
            name = "_".join(map(str, ident))
            records[ident] = pool.submit(blob, RUN+name+".json", RAW)
        for ident, future in records.items():
            cfg, key, hop, unit = ident
            name = "_".join(map(str, ident))
            model = models[key]
            raw = future.result()
            rec = json.loads(raw)
            if hop >= 1024:
                require(rec["status"] == "REJECTED_CAPACITY" and
                        tuple(rec[k] for k in ("config","model","hop","unit")) == ident, "capacity")
                results[name] = dict(raw_sha256=digest(raw), status=rec["status"])
                totals["capacity_records"] += 1
                continue
            if (key, unit) not in streams:
                path = CACHE/f"{unit}_{model['input_scale']:.12g}.npy"
                inputs[path.name] = digest(path.read_bytes())
                streams[key, unit] = np.load(path)
            x = streams[key, unit]
            samples = len(x)
            n = samples//hop if unit.startswith("speech") else min(200, samples//hop)
            data = features(model, x[:n*hop], hop)
            counts = Counter()
            decisions = []
            for i, cls, step, ok, logits in check_record(rec, ident, data, samples):
                bounds = box(model, data[1][i], data[2][i], step)
                check_decision(bounds, logits, cls, ok)
                decisions.append((cls, step, ok))
                counts["certified" if ok else "fallback"] += 1
                counts[f"step_{step}"] += 1
            totals.update(counts)
            results[name] = dict(raw_sha256=digest(raw), **counts)
            if count := trace_length(hop, unit):
                rows = parse((logs/(name+".log")).read_bytes(), len(model["fc2"]["bias"]), count)
                for i, row in enumerate(rows):
                    ref = tuple(v[i] for v in data)
                    args = model, 2+i if cfg == "B8" else 1, i, ref, decisions[i]
                    check_trace(row, *args)
                    if not traces and i == 0:
                        rejected = controls(row, *args)
                traces[name] = dict(hops=len(rows), scans=sum(len(r["BOX"]) for r in rows),
                                    certified=sum(d[2] for d in decisions[:count]))
    print(totals, len(traces), flush=True)
    require(len(traces) == 16, "simulation coverage")
    observed = {k: sum(t[k] for t in traces.values()) for k in ("hops", "scans", "certified")}
    require(0 < observed["certified"] < observed["hops"], "missing fallback or certificate")
    return dict(inputs=inputs, records=results, totals=dict(totals), traces=traces,
                observed=observed, controls=rejected)


def hashes(folder):
    return {f.relative_to(folder).as_posix(): digest(f.read_bytes())
            for f in sorted(folder.rglob("*")) if f.is_file() and f != folder/"receipt.json"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify", type=Path, help="read-only replay of a LAB10 evidence directory")
    modes.add_argument("--logs", type=Path, help="audit existing scratch captures from lab10_sim")
    opt = parser.parse_args()
    if opt.verify:
        folder = opt.verify
        receipt = json.loads((folder/"receipt.json").read_bytes())
        require(receipt["exit"] == 0 and receipt["hardware"] == PIN and receipt["records"] == RAW,
                "receipt identity")
        require(hashes(folder) == receipt["sha256"], "evidence hashes")
        result = audit(folder/"rtl")
        require(result == json.loads((folder/"audit.json").read_bytes()), "replay")
        for key in ("observed", "totals", "controls"):
            require(result[key] == receipt[key], key)
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = f"k8-lab10-cert-{stamp}-{secrets.token_hex(4)}"
    work = ROOT/".tooling"/name
    logs = opt.logs or work/"rtl"
    if not opt.logs:
        work.mkdir(parents=True)
        capture(work, logs)
    result = audit(logs)
    folder = ROOT/"evidence"/name
    folder.mkdir(parents=True)
    (folder/"rtl").mkdir()
    for key in result["traces"]:
        shutil.copyfile(logs/(key+".log"), folder/"rtl"/(key+".log"))
    (folder/"audit.json").write_bytes((json.dumps(result, indent=2)+"\n").encode())
    receipt = dict(run_id=name, exit=0, evidence_level="SIM", hardware=PIN, records=RAW,
                   source_run=RUN, capture="scratch logs" if opt.logs else "fresh build",
                   verilator=wsl(ROOT, "verilator", "--version").decode().strip(),
                   numpy=np.__version__, observed=result["observed"], totals=result["totals"], controls=result["controls"],
                   scripts={f: digest((ROOT/"tests"/f).read_bytes().replace(b"\r\n", b"\n"))
                            for f in ("lab10_sim.py", "audit_lab10_cert.py")},
                   sha256=hashes(folder))
    (folder/"receipt.json").write_bytes((json.dumps(receipt, indent=2)+"\n").encode())
    print(name)


if __name__ == "__main__":
    main()
