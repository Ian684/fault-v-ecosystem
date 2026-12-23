"""Read the frozen native causal Conv1D format and lower it to freestanding C."""
from hashlib import sha256
from math import gcd
from pathlib import Path
from struct import pack

from fv import read_json

FORMAT = "faultv2-int8-causal-conv1d-v0"


def integer(value, minimum, maximum, label):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"invalid native model {label}")
    return value


def vector(values, size, lo, hi, label):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError(f"invalid native model {label} shape")
    return [integer(item, lo, hi, label) for item in values]


def affine(layer, weights, inputs, outputs, limit, quantized):
    if not isinstance(weights, list) or len(weights) != outputs:
        raise ValueError("invalid native model filter count")
    weights = [vector(row, inputs, -128, 127, "weight") for row in weights]
    bias = vector(layer["bias"], outputs, -(1 << 31), (1 << 31) - 1, "bias")
    for row, base in zip(weights, bias, strict=True):
        if abs(base) + limit * sum(map(abs, row)) >= 1 << 31:
            raise ValueError("native affine accumulator can exceed INT32")
    result = {"weights": weights, "bias": bias}
    if quantized:
        result.update(multiplier=integer(layer["M"], 1, 32767, "multiplier"),
                      shift=integer(layer["shift"], 1, 31, "shift"))
    return result


def import_model(path):
    with path.open("rb") as stream:
        raw = stream.read((1 << 20) + 1)
    if len(raw) > 1 << 20:
        raise ValueError("native model exceeds size limit")
    try:
        return parse(read_json(raw), sha256(raw).hexdigest())
    except (KeyError, TypeError, IndexError, RecursionError) as error:
        raise ValueError("malformed native model") from error


def parse(model, identity):
    arch = model["arch"]
    if model["format"] != FORMAT or arch["head"] not in ("flat", "gap"):
        raise ValueError("unsupported native model format or head")
    if not 1 <= len(model["convs"]) <= 4 or len(arch["convs"]) != len(model["convs"]):
        raise ValueError("native model requires one to four Conv1D layers")
    window = integer(arch["window"], 1, 16384, "window")
    hidden = integer(arch["hidden"], 1, 64, "hidden width")
    classes = integer(arch["classes"], 1, 64, "classes")
    cin, step = 1, 1
    convs = []
    for layer, details in zip(model["convs"], arch["convs"], strict=True):
        if (any(details[key] != layer[key] for key in ("cin", "cout", "k", "s"))
                or layer["cin"] != cin):
            raise ValueError("native convolution architecture differs from its weights")
        cout = integer(layer["cout"], 1, 64, "channels")
        taps = integer(layer["k"], 1, 64, "taps")
        stride = integer(layer["s"], 1, taps, "stride")
        kernels = layer["weight"]
        if not isinstance(kernels, list) or len(kernels) != cout:
            raise ValueError("invalid native convolution filter count")
        weights = []
        for kernel in kernels:
            if not isinstance(kernel, list) or len(kernel) != cin:
                raise ValueError("invalid native convolution channel count")
            channels = [vector(lane, taps, -128, 127, "tap") for lane in kernel]
            weights.append([value for tap in zip(*channels, strict=True) for value in tap])
        convs.append({**affine(layer, weights, taps * cin, cout, 128, True),
                      "input_channels": cin, "channels": cout, "taps": taps, "stride": stride})
        cin, step = cout, step * stride
    if window % step:
        raise ValueError("native window is not aligned to its total stride")
    frames = window // step
    gap = arch["head"] == "gap"
    fc1, fc2 = model["fc1"], model["fc2"]
    features = cin if gap else frames * cin
    labels = model["classes"]
    if (fc1["input"] != ("frame_sum" if gap else "frames") or fc1["fan_in"] != features
            or not isinstance(labels, list) or len(labels) != classes
            or any(not isinstance(label, str) or not label for label in labels)
            or len(set(labels)) != classes):
        raise ValueError("native model head metadata disagrees with its architecture")
    return {"format": "faultcc-native-ir/1", "source_sha256": identity, "input_window": window,
            "stride": step, "frames": frames, "head": arch["head"], "classes": labels,
            "convs": convs, "fc1": affine(fc1, fc1["weight"], features, hidden, 127 * (frames if gap else 1), True),
            "fc2": affine(fc2, fc2["weight"], hidden, classes, 127, False)}


def lower(ir, *, stream_head=False, engine=False):
    code, plan, _ = emit_model(ir, stream_head=stream_head, engine=engine)
    return code, plan


def lower_external(ir, scratch_bytes, *, stream_head=False, engine=False):
    return emit_model(ir, scratch_bytes, stream_head=stream_head, engine=engine)


def check_target_memory(plan, scratch_bytes, dmem_bytes, *, strict=True):
    """Reject a model that cannot fit even before linking the application."""
    scratch_weights = plan.get("scratch_weight_bytes", 0)
    scratch_used = scratch_weights + plan["workspace_bytes"]
    parameter_bytes = plan.get("parameter_dmem_bytes", plan["weight_and_bias_bytes"])
    # On the v1 ABI, logits and the class index are 32-bit objects.
    model_dmem = parameter_bytes + 4 * (plan["output_elements"] + 1)
    reserved_stack = 1024
    if strict and scratch_used > scratch_bytes:
        raise ValueError("native model rings and staged weights exceed target scratch SRAM")
    if strict and model_dmem + reserved_stack > dmem_bytes:
        raise ValueError("native model parameters, outputs and reserved stack exceed target DMEM")
    return {"scratch": {"capacity": scratch_bytes, "staged_weights": scratch_weights,
                        "rings": plan["workspace_bytes"], "ring_base_offset": scratch_weights,
                        "remaining": scratch_bytes - scratch_used},
            "dmem": {"capacity": dmem_bytes, "parameter_bytes": parameter_bytes,
                     "result_bytes": 4 * (plan["output_elements"] + 1), "reserved_stack": reserved_stack,
                     "unassigned_bytes": dmem_bytes - reserved_stack - model_dmem},
            "minimum_fits": scratch_used <= scratch_bytes and model_dmem + reserved_stack <= dmem_bytes,
            "final_link_required": True}


def engine_layers(ir, offsets):
    """Layers and shapes for native_engine.c. HOP samples are read at once: a block that never crosses the end of
    ring 0."""
    convs = ir["convs"]
    if ir["head"] == "gap" and 127 * ir["frames"] > 32767:
        raise ValueError("engine backend needs frame sums that fit INT16")

    def layer(name, item):
        rows = item["weights"]
        return (f"{{ {name}_weight, {name}_bias, {len(rows[0])}, {len(rows)}, "
                f"FV_NN_V1_QUANT({item['multiplier']}, {item['shift']}, 0), 0 }}")

    names = {f"{name}{i}": item[key] for i, item in enumerate(convs)
             for name, key in (("TAPS", "taps"), ("STRIDE", "stride"), ("LANES", "input_channels"))}
    names.update(HOP=gcd(convs[0]["taps"], convs[0]["stride"]), RING1_AT=offsets[1], RING2_AT=offsets[2],
                 FRAMES_AT=offsets[3])
    lines = ["enum { " + ", ".join(f"{name} = {value}" for name, value in names.items()) + " };",
             f"#define HIDDEN_QUANT FV_NN_V1_QUANT({ir['fc1']['multiplier']}, {ir['fc1']['shift']}, 0)",
             "static const fv_nn_v1_layer layers[3] = {",
             *(f"    {layer(f'conv{i}', item)}," for i, item in enumerate(convs)), "};",
             f"static const fv_nn_v1_layer dense = {layer('fc1', ir['fc1'])};", ""]
    return "\n".join(lines)


def engine_use(ir):
    """Per layer: filters summed in one input window, and the part that the DOT4 engine can take. A window needs whole
    words and a start on a word."""
    layers, frames = {}, ir["input_window"]
    for i, layer in enumerate(ir["convs"]):
        frames //= layer["stride"]
        layers[f"conv{i}"] = (layer, frames, 4 // gcd(layer["stride"] * layer["input_channels"], 4))
    if ir["head"] == "flat":
        layers["fc1"] = (ir["fc1"], 1, 1)
    result = {}
    for name, (layer, frames, every) in layers.items():
        filters, lanes = len(layer["weights"]), len(layer["weights"][0])
        eligible = frames // every if lanes % 4 == 0 and lanes <= 4096 else 0
        result[name] = {"lanes": lanes, "filters_summed": filters * frames, "engine_jobs": filters * eligible}
    return result


def emit_model(ir, external_scratch=None, *, stream_head=False, engine=False):
    if engine and stream_head:
        raise ValueError("the engine backend has no streaming head")
    convs = ir["convs"]
    if len(convs) != 3:
        raise ValueError("the v1 backends need three Conv1D layers; fv v2 compile takes one to four")
    frames = ir["frames"]
    channels = convs[-1]["channels"]
    widths = [layer["taps"] for layer in convs] + [1 if stream_head else frames]
    lane_counts = [layer["input_channels"] for layer in convs] + [channels]
    sizes = [count * width for count, width in zip(lane_counts, widths, strict=True)]
    if engine:
        # A ring holds its frames twice unless its window always starts at slot 0. Blocks start on a word.
        copies = [1 + (layer["taps"] != layer["stride"]) for layer in convs] + [1]
        sizes = [(size * count + 3) & ~3 for size, count in zip(sizes, copies, strict=True)]
    offsets = [sum(sizes[:i]) for i in range(len(sizes))]
    work = sum(sizes)
    lines = ['#include "fault_nn_v1.h"', '#include "fault_v_isa.h"', ""] if engine else ['#include "fault_nn.h"', ""]
    aligned = "_Alignas(4) " if engine else ""
    payload = bytearray()
    loads = []
    scratch_weight = None
    scratch_weight_bytes = 0
    if external_scratch is not None:
        room = external_scratch - work
        if room < 0:
            raise ValueError("native workspace exceeds scratch SRAM")
        networks = zip(("conv0", "conv1", "conv2", "fc1", "fc2"), (*convs, ir["fc1"], ir["fc2"]), strict=True)
        for name, layer in networks:
            size = sum(map(len, layer["weights"]))
            if scratch_weight_bytes < size <= room:
                scratch_weight, scratch_weight_bytes = f"{name}_weight", size
        if engine:
            scratch_weight_bytes = (scratch_weight_bytes + 3) & ~3      # the workspace behind it starts on a word
        lines.extend(('#include "mmio.h"', "#define FV_NATIVE_STREAM_INPUT 1", ""))

    def emit(ctype, name, values):
        if external_scratch is not None:
            raw = bytes(value & 255 for value in values) if ctype == "int8_t" else pack(f"<{len(values)}i", *values)
            if name == scratch_weight:
                lines.append(f"#define {name} (({ctype} *)SCRATCH_BASE)")
            else:
                lines.append(f"static {aligned}{ctype} {name}[{len(values)}];")
            loads.append(f"    if (!fv_native_read_block((uint8_t *){name}, {len(raw)})) return 0;")
            payload.extend(raw)
            return
        lines.append(f"static {aligned}const {ctype} {name}[{len(values)}] = {{")
        for first in range(0, len(values), 24):
            lines.append("    " + ", ".join(map(str, values[first:first + 24])) + ",")
        lines.append("};")

    names = ["conv0", "conv1", "conv2", "fc1", "fc2"]
    layers = [*convs, ir["fc1"], ir["fc2"]]
    weight_bytes = 0
    for name, layer in zip(names, layers, strict=True):
        rows = layer["weights"]
        if "taps" in layer:
            # The native export starts at the newest tap. DOT walks the ring oldest first.
            lanes = layer["input_channels"]
            rows = [[value for start in range(len(row) - lanes, -1, -lanes)
                     for value in row[start:start + lanes]] for row in rows]
        flat = [value for row in rows for value in row]
        weight_bytes += len(flat) + 4 * len(layer["bias"])
        emit("int8_t", f"{name}_weight", flat)
        emit("int32_t", f"{name}_bias", layer["bias"])
    lines.append(f"""
enum {{
    WINDOW = {ir["input_window"]}, STRIDE = {ir["stride"]}, FRAMES = {frames}, CHANNELS = {channels},
    HIDDEN = {len(ir["fc1"]["bias"])}, CLASSES = {len(ir["classes"])}, SCRATCH = {work},
    GAP = {int(ir["head"] == "gap")}
}};
""")
    if engine:
        lines.append(engine_layers(ir, offsets))
    else:
        lines.append("""
typedef struct {
    const int8_t *weight;
    const int32_t *bias;
    size_t in, out, taps, stride;
    fv_nn_q8 quant;
} conv_layer;
""")
        lines.extend(("static const conv_layer layers[3] = {",))
        for name, layer in zip(names[:3], convs, strict=True):
            lines.append(f"    {{ {name}_weight, {name}_bias, {layer['input_channels']}, {layer['channels']}, "
                         f"{layer['taps']}, {layer['stride']}, {{ {layer['multiplier']}, {layer['shift']}, 0 }} }},")
        lines.extend(("};", "static const size_t ring_offsets[4] = { " + ", ".join(map(str, offsets)) + " };",
                      f"static const fv_nn_q8 hidden_quant = {{ {ir['fc1']['multiplier']}, {ir['fc1']['shift']}, 0 }};",
                      ""))
    if external_scratch is not None:
        lines.extend(("int fv_native_read_block(uint8_t *, size_t);", "int fv_native_load_parameters(void)", "{",
                      *loads, "    return 1;", "}", ""))
    template = Path(__file__).with_name("native_engine.c" if engine else "native_kernel.c").read_text(encoding="ascii")
    head = "native_stream.c" if stream_head else "native_buffered.c"
    body = Path(__file__).with_name(head).read_text(encoding="ascii")
    # A loop, not "= {0}": GCC can turn aggregate initialization into a libc memset, which firmware does not have.
    init = ("    int32_t partial[GAP ? CHANNELS : HIDDEN];\n"
            "    for (size_t k = 0; k < (GAP ? CHANNELS : HIDDEN); ++k) partial[k] = 0;\n") if stream_head else ""
    lines.append(template.replace("@INIT@", init).replace("@HEAD@", body))
    plan = {"workspace_bytes": work, "ring_offsets": offsets, "ring_sizes": sizes,
            "weight_and_bias_bytes": weight_bytes,
            "output_elements": len(ir["classes"]),
            "abi": "fv_native_run: stream, caller scratch, final-window logits and class"}
    if stream_head:
        hidden = len(ir["fc1"]["bias"])
        partial = 4 * (channels if ir["head"] == "gap" else hidden)
        plan.update(stream_head=True, partial_bytes=partial, hidden_bytes=hidden,
                    activation_buffer_bytes=work + partial + hidden)
    if engine:
        plan["engine"] = engine_use(ir)
    if external_scratch is not None:
        plan.update(scratch_weight=scratch_weight, scratch_weight_bytes=scratch_weight_bytes,
                    parameter_dmem_bytes=weight_bytes - scratch_weight_bytes,
                    abi="fv_native_run_stream: GPIO lab stream, caller scratch, final-window logits and class")
    return "\n".join(lines), plan, bytes(payload)
