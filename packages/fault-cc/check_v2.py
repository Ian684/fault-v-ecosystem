"""One command from a trained network to the answer whether it can go on the chip (`fv v2 check`).

It imports the network, compiles it, and answers four questions: does it fit, how much do its answers change, does the image
compute exactly this network, and is it always in time for the sensor. Then it plays some of the example windows through the
image as one stream, the way a sensor would send them.
"""
from math import lcm
from time import perf_counter

import numpy as np

import native
import prove_v2
import time_v2
import trained_onnx
from v2_timed import ClockedBus, ClockedMachine, hop_times

RUN = 3                                                    # windows of one class in a row
LONGEST = 24                                               # windows that are played
WORDS_IN, WORDS_OUT = 65536, 16384                         # what the runner on the board takes


def suggested_hop(window, stride):
    """Four answers for each window, as far as the network and the input words allow."""
    step = lcm(stride, 4)
    return max(step, window // 4 // step * step)


def played(labels, count, classes):
    """The numbers of the windows that are played: the first class, then each other class with the first one between them."""
    if labels is None:
        return list(range(min(count, LONGEST)))
    places = [list(np.flatnonzero(labels == k)) for k in range(classes)]
    chosen = []
    for k in [0] + [k for other in range(1, classes) for k in (other, 0)]:
        chosen += places[k][:RUN]
        places[k] = places[k][RUN:]
    return [int(i) for i in chosen[:LONGEST]] or list(range(min(count, LONGEST)))


def replay(ir, image, loads, manifest, samples):
    """The stream on the clock of FaultSim: (input words, output words, hops with class and cycles, stamps)."""
    size, inputs = len(ir["classes"]) + 2, prove_v2.packed(samples)
    bus = ClockedBus(manifest, inputs)
    code = bus.map["dmem"][0]
    for addr, word in loads:
        if addr >= code:
            bus.memory.write(addr, word)
    machine = ClockedMachine([word for addr, word in loads if addr < code], bus)
    while machine.step():
        pass
    if machine.halt[0] != 6 or bus.sequencer.cause or len(bus.output) != len(samples) // image["hop"] * size:
        raise ValueError(f"the image does not run to its end: halt {machine.halt}")
    hops = [{"class": best, "cycles": time["hop"], "after_input": time["after_input"]}
            for best, time in zip(bus.output[size - 1::size], hop_times(bus, size))]
    return inputs, bus.output, hops, bus.stamps


def check(raw, data, classes, sample_rate, hop, variant, compile_image, manifest, note=lambda text: None):
    """Returns (report, native network, image files' content by name). `compile_image(network, hop, variant)` gives (image, loads,
    memory budget) or raises ValueError with "over capacity"."""
    if not 0 < sample_rate < float("inf"):
        raise ValueError("the sample rate must be a positive number")
    note("import")
    network, imported = trained_onnx.convert(raw, data, classes)
    ir = native.parse(network, imported["onnx_sha256"])
    window, stride, head = imported["input"]["window"], imported["stride"], imported["head"]
    hop = hop or suggested_hop(window, stride)
    variant = variant or ("fast_gap" if head == "gap" else "state")
    report = {"classes": imported["classes"], "window": window, "sample_rate": sample_rate, "hop": hop, "variant": variant,
              "import": imported, "seconds": {}}
    note("compile")
    try:
        image, loads, budget = compile_image(network, hop, variant)
    except ValueError as error:
        if "over capacity" not in str(error):
            raise
        report.update(fits={"fits": False, "reason": str(error)}, ready=False)
        return report, network, {}
    report["fits"] = {"fits": True, "used_bytes": budget["model_total"], "capacity_bytes": budget["model_capacity"]}
    for name, function in (("time", lambda: time_v2.report(ir, image, loads, manifest, sample_rate)),
                           ("proof", lambda: prove_v2.prove(ir, image, loads, manifest)[0])):
        note(name)
        start = perf_counter()
        report[name] = function()
        report["seconds"][name] = round(perf_counter() - start, 1)
    note("replay")
    values, labels = trained_onnx.checked_data(data, window)
    chosen = played(labels, len(values), len(ir["classes"]))
    samples = trained_onnx.steps_of(values[chosen], imported["input"]["scale"]).ravel()
    hops = min(len(samples) // hop, WORDS_IN * 4 // hop, WORDS_OUT // (len(ir["classes"]) + 2))
    if not hops:
        raise ValueError("the example windows are shorter than one hop")
    samples = samples[:hops * hop].tolist()
    inputs, words, hops, stamps = replay(ir, image, loads, manifest, samples)
    # A window is judged when its last sample has arrived.
    ends = [(end + 1) * window // hop - 1 for end in range(len(chosen)) if (end + 1) * window % hop == 0]
    truth = None if labels is None else [int(labels[i]) for i in chosen]
    ends = [end for end in ends if end < len(hops)]
    report["replay"] = {"windows": chosen, "truth": truth, "samples": samples, "hops": hops,
                        "correct": None if truth is None or len(ends) < len(chosen) else sum(
                            hops[end]["class"] == wanted for end, wanted in zip(ends, truth))}
    report["ready"] = report["proof"]["result"] == "PROVEN" and report["time"]["result"] == "BOUNDED" and report["time"]["sensor"]["in_time"]
    files = {"input.hex": inputs, "expected.hex": words, "stamps.json": stamps}
    return report, network, files
