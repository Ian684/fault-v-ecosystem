"""fv2c: Fault-V 2.0 model-to-firmware compiler (G7, E32; ABI v1, spec/abi_v1.md).

  python fv2c.py <model.json> <outdir> --hop=H [--P=1] [--W=16] [--fw-bytes=2048] [--name=NAME]

Input: an exported INT8 model JSON (models/*). Supported graph (spec/theorem_R.md §1): a chain of causal Conv1D layers
(k >= s, ReLU + RQNT8), then a flat head (FC1 over the last T frames, FC2) or a GAP head (frame sum; FC1 on the CPU,
FC2 on the engine). Anything else is rejected with a reason; nothing is approximated.
Outputs (outdir):
  fv2_model.h   firmware constants: sequencer config list, ring/entry ids, hop/strides, buffer addresses, head type
  dmem.hex      DMEM image (4096 words; the firmware region at the top is left 0 and owned by the linker script)
  scratch.hex   scratchpad image (1024 words)
  manifest.json layout (every blob: name, region, word range, bytes, sha256), budget table, checks, model sha256
Budget (fixed 1.0 capacity, spec §4): DMEM 16 KiB + scratchpad 4 KiB; IMEM 16 KiB holds code. The firmware keeps
--fw-bytes at the top of DMEM for .data/.bss/stack; the model (weights, biases, rings, buffers) must fit the rest.
Over-capacity, index-width (ring capacity < 2^(W-2)), alignment and graph violations are hard errors.
"""
import hashlib
import json
import math
import os
import sys

import numpy as np

DMEM_WORDS, SCR_WORDS = 4096, 1024
EPOCH, INPUT, RUN, RELEASE = 0, 1, 2, 3
K_CONV, K_DRING, K_DBUF, K_CERT = 0, 1, 2, 3
NR, NL = 5, 8


class CompileError(Exception):
    pass


def pack(vals):
    v = np.asarray(vals, dtype=np.int64)
    if len(v) % 4:
        v = np.concatenate([v, np.zeros(4 - len(v) % 4, dtype=np.int64)])
    b = (v & 0xFF).reshape(-1, 4)
    return [int(x[0] | (x[1] << 8) | (x[2] << 16) | (x[3] << 24)) for x in b]


class Layout:
    """Two regions in engine word space: DMEM words [0, dmem_limit) and scratchpad words [4096, 5120).
    Blobs are requested first and placed together, largest first (first fit), so a large contiguous block (e.g. an
    8 KiB FC1 weight matrix) is not fragmented by small ones. Every blob must be contiguous inside one region (the
    engine streams rows and rings by address)."""

    def __init__(self, dmem_limit):
        self.regions = [[0, dmem_limit], [4096, 4096 + SCR_WORDS]]
        self.mem = {}
        self.blobs = []
        self.req = []
        self.addr = {}

    def alloc(self, name, words, align=4, data=None):
        self.req.append((name, words, align, data))
        return name                                   # handle; resolved by place()

    def place(self):
        need = sum(w for _, w, _, _ in self.req)
        cap = sum(r[1] - r[0] for r in self.regions)
        for name, words, align, data in sorted(self.req, key=lambda q: -q[1]):
            for reg in self.regions:
                a = (reg[0] + align - 1) // align * align
                if a + words <= reg[1]:
                    reg[0] = a + words
                    for i, w in enumerate(data or []):
                        self.mem[a + i] = w & 0xFFFFFFFF
                    self.addr[name] = a
                    self.blobs.append(dict(name=name, word=a, words=words, bytes=4 * words,
                                           region="DMEM" if a < 4096 else "SCRATCH",
                                           sha256=hashlib.sha256(json.dumps(data or []).encode()).hexdigest()[:16]))
                    break
            else:
                raise CompileError(f"over capacity: cannot place '{name}' ({4 * words} B) contiguously; model needs "
                                   f"{4 * need} B of {4 * cap} B (free DMEM {4 * (self.regions[0][1] - self.regions[0][0])} B, "
                                   f"free scratchpad {4 * (self.regions[1][1] - self.regions[1][0])} B)")


def compile_model(model, hop, P=1, W=16, fw_bytes=2048, cert=None):
    """cert: None (ABI v1 default) or a certified-head scheme 0/1 (G10 B8/B9, ADR-0026): flat FC1 becomes a CERT
    entry (class-only mode, next = FC2) and the header carries the cert-port tables."""
    checks = []
    convs = model["convs"]
    if not convs:
        raise CompileError("unsupported graph: no conv layers")
    cin = 1
    for i, c in enumerate(convs):
        Wt = np.array(c["weight"])
        if Wt.shape != (c["cout"], cin, c["k"]):
            raise CompileError(f"conv{i}: weight shape {Wt.shape} != (cout, cin, k)")
        if not 1 <= c["s"] <= c["k"]:
            raise CompileError(f"conv{i}: requires 1 <= s <= k (causal stride), got s={c['s']} k={c['k']}")
        if (c["k"] * cin) % 4 or c["cout"] % 4:
            raise CompileError(f"conv{i}: k*Cin and Cout must be multiples of 4 (int8 packing), got {c['k'] * cin}, {c['cout']}")
        if not (0 < c["M"] < 2 ** 15 and 0 <= c["shift"] <= 31):
            raise CompileError(f"conv{i}: requant M/shift out of range")
        cin = c["cout"]
    if len(convs) > NR - 1:
        raise CompileError("unsupported graph: more conv layers than rings")
    # ring 0 holds 1-byte frames: a CONV window starts at frame (n+1)*s0 - k0, and its byte offset in ring 0 must be a
    # multiple of 4 or the sequencer raises sticky ALIGN (fv2_ring_chk misalign). k0 % 4 == 0 is checked above.
    if convs[0]["s"] % 4:
        raise CompileError(f"conv0: stride {convs[0]['s']} must be a multiple of 4 (ring 0 byte frames; else ALIGN)")
    S = int(np.prod([c["s"] for c in convs]))
    Wn = model["arch"]["window"]
    if Wn % S:
        raise CompileError("window not a multiple of the total stride")
    T = Wn // S
    if hop <= 0 or hop % S or hop > Wn:
        raise CompileError(f"hop {hop} unsupported: must be a positive multiple of the total stride {S} and <= window")
    checks.append(f"graph: {len(convs)} causal conv layers, S={S}, T={T}, hop={hop} (multiple of S)")
    f1, f2 = model["fc1"], model["fc2"]
    gap = f1.get("input") == "frame_sum"
    C = convs[-1]["cout"]
    W1 = np.array(f1["weight"], dtype=np.int64)
    W2 = np.array(f2["weight"], dtype=np.int64)
    H, K = W1.shape[0], W2.shape[0]
    if (W1.shape[1] != (C if gap else T * C)) or W2.shape[1] != H or H % 4:
        raise CompileError("head shapes do not match the conv output / H must be a multiple of 4")
    if K > 16:
        raise CompileError("more than 16 classes")
    dmem_limit = DMEM_WORDS - fw_bytes // 4
    L = Layout(dmem_limit)
    # rings: C_l = new_l + k_{l+1} - s_{l+1}; last ring holds T frames (Theorem R §5)
    cum, new, caps = 1, [hop], []
    for c in convs:
        cum *= c["s"]
        new.append(hop // cum)
    for l in range(len(convs) + 1):
        Cc = new[l] + convs[l]["k"] - convs[l]["s"] if l < len(convs) else T
        fb = 1 if l == 0 else convs[l - 1]["cout"]
        while (Cc * fb) % 4:
            Cc += 1
        if Cc >= 2 ** (W - 2):
            raise CompileError(f"ring {l}: capacity {Cc} violates the index-width bound 2^(W-2) (Lemma W)")
        caps.append(Cc)
    checks.append(f"rings: capacities {caps} (Theorem R §5), all < 2^(W-2) = {2 ** (W - 2)}")
    # weights / biases
    layers, cin = [], 1
    for i, c in enumerate(convs):
        Wt = np.array(c["weight"], dtype=np.int64)
        cout, _, k = Wt.shape
        Wv = np.transpose(Wt[:, :, ::-1], (0, 2, 1)).reshape(cout, k * cin)       # tap reversal (ADR-0009)
        rows = [pack(r) for r in Wv]
        G = k * cin // 4
        if P == 4:
            data = [rows[g * 4 + kk][i2] for g in range(cout // 4) for i2 in range(G) for kk in range(4)]
            astr = 4 * G
        else:
            data = [w for r in rows for w in r]
            astr = G
        a = L.alloc(f"conv{i}.weight", len(data), data=data)
        b = L.alloc(f"conv{i}.bias", cout, data=[int(v) for v in c["bias"]])
        layers.append(dict(kind=K_CONV, k=k, s=c["s"], cout=cout, g=G, w=a, a_s=astr, bias=b, M=c["M"], sh=c["shift"],
                           relu=1, rq=1, inp=i, out=i + 1, outbuf=0, inbuf=0))
        cin = cout
    rings = []
    for l, Cc in enumerate(caps):
        fb = 1 if l == 0 else convs[l - 1]["cout"]
        rings.append(dict(C=Cc, fb=fb, base=L.alloc(f"ring{l}", Cc * fb // 4)))
    hbuf = L.alloc("h", H // 4)
    lbuf = L.alloc("logits", 16)
    e_fc1 = e_fc2 = None
    if not gap:
        rows = [pack(r) for r in W1]
        G1 = len(rows[0])
        if P == 4:
            data = [rows[g * 4 + kk][i2] for g in range(H // 4) for i2 in range(G1) for kk in range(4)]
            astr = 4 * G1
        else:
            data = [w for r in rows for w in r]
            astr = G1
        a1 = L.alloc("fc1.weight", len(data), data=data)
        b1 = L.alloc("fc1.bias", H, data=[int(v) for v in f1["bias"]])
        e_fc1 = len(layers)
        layers.append(dict(kind=K_DRING if cert is None else K_CERT, k=T, s=hop // S, cout=H, g=G1, w=a1, a_s=astr,
                           bias=b1, M=f1["M"], sh=f1["shift"], relu=1, rq=1, inp=len(convs), out=0, outbuf=hbuf, inbuf=0,
                           mode=0 if cert is None else 1, nxt=0 if cert is None else e_fc1 + 1))
    else:
        # GAP: FC1 on the CPU (frame-sum features do not fit int8); constants for the firmware
        w1c = L.alloc("fc1.weight_cpu", (H * C + 3) // 4, data=pack(W1.reshape(-1)))
        b1c = L.alloc("fc1.bias_cpu", H, data=[int(v) for v in f1["bias"]])
    rows = [pack(r) for r in W2]
    G2 = len(rows[0])
    Kp = (K + 3) // 4 * 4 if P == 4 else K
    if P == 4:
        rows += [[0] * G2] * (Kp - K)
        data = [rows[g * 4 + kk][i2] for g in range(Kp // 4) for i2 in range(G2) for kk in range(4)]
        astr = 4 * G2
    else:
        data = [w for r in rows for w in r]
        astr = G2
    a2 = L.alloc("fc2.weight", len(data), data=data)
    b2 = L.alloc("fc2.bias", K, data=[int(v) for v in f2["bias"]])
    e_fc2 = len(layers)
    layers.append(dict(kind=K_DBUF, k=0, s=0, cout=K, g=G2, w=a2, a_s=astr, bias=b2, M=0, sh=0, relu=0, rq=0,
                       inp=0, out=0, outbuf=lbuf, inbuf=hbuf))
    L.place()
    R_ = lambda h: L.addr[h] if isinstance(h, str) else h
    for Ly in layers:
        for f in ("w", "bias", "outbuf", "inbuf"):
            Ly[f] = R_(Ly[f])
    for R in rings:
        R["base"] = R_(R["base"])
    hbuf, lbuf = R_(hbuf), R_(lbuf)
    for Ly in layers:
        if Ly["kind"] in (K_DRING, K_CERT):
            Ly["outbuf"] = hbuf
        if Ly["kind"] == K_DBUF:
            Ly["outbuf"], Ly["inbuf"] = lbuf, hbuf
    if gap:
        w1c, b1c = R_(w1c), R_(b1c)
    # sequencer configuration list (cfg_addr, data)
    cfg = []
    for r, R in enumerate(rings):
        cfg += [(r * 4, R["base"]), (r * 4 + 1, R["C"]), (r * 4 + 2, R["fb"])]
    # sequencer field widths (fv2_seq: r_fb 8 bits; l_k 16, l_s 8, l_cout 11, l_g 11): reject instead of truncating
    for r, R in enumerate(rings):
        if not 0 < R["fb"] < 2 ** 8:
            raise CompileError(f"ring {r}: frame bytes {R['fb']} do not fit the 8-bit sequencer field")
    for e, Ly in enumerate(layers):
        for f, bits in (("k", 16), ("s", 8), ("cout", 11), ("g", 11)):
            if not 0 <= Ly[f] < 2 ** bits:
                raise CompileError(f"layer {e}: {f} = {Ly[f]} does not fit the {bits}-bit sequencer field")
    for e, Ly in enumerate(layers):
        b = 0x40 + e * 8
        cfg += [(b, Ly["kind"] | Ly["inp"] << 2 | Ly["out"] << 5 | Ly["relu"] << 8 | Ly["rq"] << 9
                 | Ly.get("mode", 0) << 10 | Ly.get("nxt", 0) << 11),
                (b + 1, Ly["k"] | Ly["s"] << 16), (b + 2, Ly["cout"] | Ly["g"] << 16), (b + 3, Ly["w"]),
                (b + 4, Ly["a_s"]), (b + 5, Ly["bias"]), (b + 6, (Ly["M"] & 0xFFFF) | Ly["sh"] << 16),
                (b + 7, Ly["outbuf"] | Ly["inbuf"] << 16)]
    used_d = sum(bl["bytes"] for bl in L.blobs if bl["region"] == "DMEM")
    used_s = sum(bl["bytes"] for bl in L.blobs if bl["region"] == "SCRATCH")
    budget = dict(dmem_total=4 * DMEM_WORDS, firmware_reserved=fw_bytes, model_dmem_used=used_d,
                  scratch_total=4 * SCR_WORDS, model_scratch_used=used_s,
                  model_total=used_d + used_s, model_capacity=4 * dmem_limit + 4 * SCR_WORDS,
                  weights_bytes=sum(bl["bytes"] for bl in L.blobs if "weight" in bl["name"]),
                  bias_bytes=sum(bl["bytes"] for bl in L.blobs if "bias" in bl["name"]),
                  ring_bytes=sum(bl["bytes"] for bl in L.blobs if bl["name"].startswith("ring")))
    checks.append(f"budget: model {budget['model_total']} B of {budget['model_capacity']} B "
                  f"(DMEM {used_d}/{4 * dmem_limit}, scratch {used_s}/{4 * SCR_WORDS}); firmware {fw_bytes} B at DMEM top")
    cums, cm = [], 1
    for c in convs:
        cm *= c["s"]
        cums.append(cm)
    info = dict(hop=hop, S=S, T=T, C=C, H=H, K=K, gap=gap, P=P, W=W, n_conv=len(convs), cums=cums, rings=rings,
                hbuf=hbuf, lbuf=lbuf, e_fc1=e_fc1, e_fc2=e_fc2, adv=hop // S, cfg=cfg, budget=budget, checks=checks,
                blobs=L.blobs)
    if gap:
        info.update(w1c=w1c, b1c=b1c, M1=f1["M"], S1=f1["shift"])
    if cert is not None:
        if gap:
            raise CompileError("certified head: flat heads only (ADR-0021)")
        if H != 16:
            # the certificate unit has CH = 16 hidden units (fv2_seq parameter CH; S_CDRAIN waits for CH steps)
            raise CompileError(f"certified head: hidden size {H} != CH = 16 (the sequencer would deadlock in CERT drain)")
        B2 = np.array(f2["bias"], dtype=np.int64)
        tab = []
        X = lambda sel, row, j, d: tab.append((sel << 14 | row << 7 | j, int(d) & 0xFFFFFFFF))
        if cert == 0:                                   # pairwise margins (as verify/state/gen_cert.py)
            p = 0
            for k in range(K):
                for m in range(K):
                    if m != k:
                        X(1, p, 0, B2[k] - B2[m])
                        for j in range(H):
                            X(0, p, j, W2[k, j] - W2[m, j])
                        p += 1
        else:                                           # per-class logit intervals
            for k in range(K):
                X(1, k, 0, B2[k])
                for j in range(H):
                    X(0, k, j, W2[k, j])
        Pos = np.clip(W1.reshape(H, T, C), 0, None).sum(axis=2)
        for j in range(H):
            X(3, j, 0, int(f1["bias"][j]))
            for f in range(T):
                X(2, j, f, Pos[j, f])
        info.update(cert=cert, cert_tab=tab, cw1=layers[e_fc1]["w"], cb1=layers[e_fc1]["bias"],
                    cw2=layers[e_fc2]["w"], cb2=layers[e_fc2]["bias"])
    return info, L.mem


def header(info, name):
    a = lambda w: f"0x{0x10000000 + 4 * w if w < 4096 else 0x10010000 + 4 * (w - 4096):08x}u"
    lines = [f"/* generated by tools/fv2c.py for {name}: do not edit (ABI v1) */", "#pragma once",
             f"#define FV2_HOP {info['hop']}", f"#define FV2_S {info['S']}", f"#define FV2_T {info['T']}",
             f"#define FV2_C {info['C']}", f"#define FV2_H {info['H']}", f"#define FV2_K {info['K']}",
             f"#define FV2_GAP {int(info['gap'])}", f"#define FV2_NCONV {info['n_conv']}", f"#define FV2_ADV {info['adv']}",
             f"#define FV2_RING0_BASE {a(info['rings'][0]['base'])}", f"#define FV2_RING0_C {info['rings'][0]['C']}",
             f"#define FV2_RINGL_BASE {a(info['rings'][-1]['base'])}", f"#define FV2_RINGL_C {info['rings'][-1]['C']}",
             f"#define FV2_RINGL {len(info['rings']) - 1}",
             f"#define FV2_HBUF {a(info['hbuf'])}", f"#define FV2_LBUF {a(info['lbuf'])}",
             f"#define FV2_E_FC1 {info['e_fc1'] if info['e_fc1'] is not None else -1}", f"#define FV2_E_FC2 {info['e_fc2']}",
             "static const unsigned fv2_cums[FV2_NCONV] = {" + ", ".join(map(str, info["cums"])) + "};",
             f"#define FV2_NCFG {len(info['cfg'])}",
             "static const unsigned short fv2_cfg_addr[FV2_NCFG] = {" + ", ".join(str(c[0]) for c in info["cfg"]) + "};",
             "static const unsigned fv2_cfg_data[FV2_NCFG] = {" + ", ".join(f"{c[1] & 0xFFFFFFFF}u" for c in info["cfg"]) + "};"]
    if info.get("cert") is not None:
        # the firmware derives the cert-port tables at boot from the model image (no extra memory); the manifest keeps
        # the table this compiler expects (cert_tab) so a test can compare
        lines += [f"#define FV2_CERT {info['cert']}", f"#define FV2_NCERT {len(info['cert_tab'])}",
                  f"#define FV2_CW1 {a(info['cw1'])}", f"#define FV2_CB1 {a(info['cb1'])}",
                  f"#define FV2_CW2 {a(info['cw2'])}", f"#define FV2_CB2 {a(info['cb2'])}"]
    if info["gap"]:
        lines += [f"#define FV2_W1 {a(info['w1c'])}", f"#define FV2_B1 {a(info['b1c'])}", f"#define FV2_M1 {info['M1']}",
                  f"#define FV2_S1 {info['S1']}"]
    return "\n".join(lines) + "\n"


def main():
    mpath, out = sys.argv[1], sys.argv[2]
    opt = {a.split("=")[0][2:]: a.split("=")[1] for a in sys.argv[3:] if a.startswith("--") and "=" in a}
    os.makedirs(out, exist_ok=True)
    mbytes = open(mpath, "rb").read()
    model = json.loads(mbytes)
    name = opt.get("name", os.path.basename(mpath))
    try:
        info, mem = compile_model(model, int(opt["hop"]), int(opt.get("P", 1)), int(opt.get("W", 16)),
                                  int(opt.get("fw-bytes", 2048)), None if "cert" not in opt else int(opt["cert"]))
    except CompileError as e:
        json.dump(dict(model=mpath, status="REJECTED", reason=str(e)), open(os.path.join(out, "manifest.json"), "w"), indent=1)
        print(f"REJECTED: {e}")
        sys.exit(2)
    open(os.path.join(out, "fv2_model.h"), "w").write(header(info, name))
    open(os.path.join(out, "dmem.hex"), "w").write("\n".join(f"{mem.get(i, 0):08x}" for i in range(DMEM_WORDS)) + "\n")
    open(os.path.join(out, "scratch.hex"), "w").write("\n".join(f"{mem.get(4096 + i, 0):08x}" for i in range(SCR_WORDS)) + "\n")
    man = dict(abi="fv2-abi-v1", tool="fv2c 1", model=mpath, model_sha256=hashlib.sha256(mbytes).hexdigest(), status="OK",
               **{k: v for k, v in info.items() if k not in ("cfg",)}, cfg_words=len(info["cfg"]))
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1)
    print("OK", json.dumps(info["budget"]))
    for c in info["checks"]:
        print("  " + c)


if __name__ == "__main__":
    main()
