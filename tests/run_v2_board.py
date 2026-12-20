"""2.0 board runs on the locked target fv2-pynq-k4_75 (PYNQ-Z2) and their independent audit.

Each case re-uses the exact load list and input stream that passed two 2.0 RTL boots, packs them as a bundle for
the root-owned device runner (/usr/local/sbin/fv2_board_run.py, ADR 0024) and runs it through the one NOPASSWD
sudo rule. The board's raw JSONL is kept. It is judged only against references that do not come from the board
or the runner: the SDK example's Python integer oracle, the stream_v2 model reference (recomputed here and tied to
the RTL receipt by its hash) and the FaultOS markers fixed in the OS test.
Usage: python tests/run_v2_board.py [--cases ...]
"""
import argparse
import importlib.util
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "packages/fault-cc"))
sys.path.insert(0, str(ROOT / "packages/fault-nn"))
from run_v2_sdk import DATA, oracle  # noqa: E402
from run_v2_nn import CASES as NN_CASES, MODELS, ONNX, records, samples  # noqa: E402
import native_onnx  # noqa: E402
from lower_v2 import variant  # noqa: E402
import stream_v2  # noqa: E402
import run_v2_os_seq  # noqa: E402
import run_v2_int04  # noqa: E402
import run_o02_board  # noqa: E402
import board_relay  # noqa: E402

TARGET = "fv2-pynq-k4_75"
# The installed runner must be byte-identical to the reviewed source in this repository (3c6af13f… was the runner of
# the 2026-12-11 session; the hardened revision needs the owner to reinstall it before the next session).
RUNNER = "/usr/local/sbin/fv2_board_run.py"
RUNNER_SHA256 = sha256((ROOT / "packages/fault-sdk/v2_board_run.py").read_bytes()).hexdigest()
# Every string interpolated into a remote command passes this allow-list (it crosses WSL's shell and the board's).
SAFE_REMOTE = re.compile(r"[A-Za-z0-9_./-]+")
REMOTE_FOLDER = re.compile(r"/home/xilinx/fv2_run_[A-Za-z0-9]{8}")
SDK_RUN, NN_RUN, OS_RUN = ("k7-v2-sdk-20261210T100039Z-d0888f1b", "k7-v2-nn-20261210T144949Z-8bcd8c50",
                           "k7-v2-os-20261210T101504Z-d1e484bb")
RECEIPT_SHA256 = {SDK_RUN: "90ba72336fdf2f4efec75695eeee0f06c17ed8c4ced382ceb732d09ab5267948",
                  NN_RUN: "bcd80d2acbcfa416a8d17ab928f46c126b13f9a41b81feca66ed57ee4af5f635",
                  OS_RUN: "c838644f2344e8ed5158189d5d5917b58eea87cc21a860ab93d50fdd0fc07c1b"}
OS_CASES = ("round_robin", "priority_aging", "directed_negative")
# FaultOS sequencer HAL with the init guard (OS03): the load list of the guarded RTL run, judged against stream_v2.
OS_SEQ_RUN = "k7-v2-os-seq-20261213T123906Z-cd6cafb4"
RECEIPT_SHA256[OS_SEQ_RUN] = "381dd3f3af9f2144ab544bf42605f47f8210336f2257f1174bb33641a3f5c629"
# Second locked target (ADR 0041-0043): the same module cases from its own RTL receipts, plus INT04 and O02.
H2T_TARGET = "fv2-pynq-h2t-k4_62"
H2T_RUNS = {"sdk": "k7-v2-sdk-20261219T140215Z-5a1977c4", "nn": "k7-v2-nn-20261219T140440Z-b849c0bb",
            "os": "k7-v2-os-20261219T140311Z-b37be502", "os_seq": "k7-v2-os-seq-20261219T140658Z-2acc8373",
            "int04": "k8-v2-int04-20261219T150141Z-9d5966e7", "o02": "o02-board-path-20261219T145639Z-396e8c52"}
H2T_INPUTS = "k9-h2t-board-inputs-20261219"          # os_seq load lists (the OS-seq runner keeps them in scratch)
RECEIPT_SHA256.update({H2T_RUNS["sdk"]: "fe0e858fb57ab23a359329de741994ef20d11d8a84640974dc53aa9b3378e1ed", H2T_RUNS["nn"]: "c61c02d531e9f6ddad839341f1ba25f7dd2d16864fbc3e1f2008216bbe9b1167", H2T_RUNS["os"]: "b134eea0e0e36ed94789b7d3034b40857b69c39926b83042c61718da7efcf6aa",
                       H2T_RUNS["os_seq"]: "ff59a1be10c5152f812e385d843b6cdeaed8fa666e5381990e4c0e8084e81e0b", H2T_RUNS["int04"]: "7e79a5025ed1f0772979936f2f0d38757b6df62f9eec5e7d8dcfc9771cca685f", H2T_RUNS["o02"]: "7c16ade0dfeed40c8889482455d4b5926e00dc4d8d0fddf0202fcf798fef5099",
                       H2T_INPUTS: "96058be74902b7b9bee4b5006c4ccefb7c52532278d71b1b9dfed6f2edc9c2a8"})
SSH = ["wsl", "-d", "Ubuntu-D", "--"]
# The board's host key is pinned (the ed25519 key already trusted in the earlier 2.0 sessions): no trust on first use.
def linux(path):
    text = path.resolve().as_posix()
    return "/mnt/" + text[0].lower() + text[2:] if path.resolve().drive else text


KNOWN_HOSTS = linux(ROOT / "tests/v2_board_known_hosts")
KEY = ["-i", "/home/anton/.ssh/faultv_board", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "IdentitiesOnly=yes",
       "-o", f"UserKnownHostsFile={KNOWN_HOSTS}", "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlgorithms=ssh-ed25519"]
HOST = "xilinx@192.168.2.99"


def sha(data):
    return sha256(data).hexdigest()


def safe(value, pattern=SAFE_REMOTE):
    """Refuse any value that is not a plain token before it is placed in a remote shell command."""
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("refusing an unsafe remote argument")
    return value


# The runner accepts only [A-Za-z0-9_-]{1,64}.jsonl (RECEIPT_NAME in v2_board_run.py). The index keeps truncated
# names unique; the 2026-12-19 run k8-v2-h2t-board-20261219T152950Z-6583c48f stopped on a 66-character name.
RUNNER_RECEIPT_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\.jsonl")


def receipt_file(run_id, index, case):
    name = f"{run_id}-{index:02d}-{case}"[:64] + ".jsonl"
    if not RUNNER_RECEIPT_NAME.fullmatch(name):
        raise ValueError(f"receipt name the runner would reject: {name}")
    return safe(name)


def remote(command, timeout=300):
    if board_relay.enabled():
        return board_relay.remote(command, timeout)
    done = subprocess.run([*SSH, "ssh", *KEY, HOST, command], capture_output=True, timeout=timeout)
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def words_of(path):
    return [int(line, 16) for line in path.read_text(encoding="ascii").split()]


def receipt(run):
    raw = (ROOT / "evidence" / run / "receipt.json").read_bytes()
    if sha(raw) != RECEIPT_SHA256[run]:
        raise ValueError(f"{run} receipt differs from its pinned hash")
    return json.loads(raw)


def nn_reference(case):
    """Recompute the case's model reference and input stream exactly as the RTL study defined them."""
    _, name, kind, hops = next(item for item in NN_CASES if item[0] == case)
    hop = MODELS[name][0]
    ir = native_onnx.import_model(ONNX / name / "model.onnx")
    _, epoch_at, ranges = variant(ir, "state" if kind == "full_scale" else kind, hop, hops)
    x = samples(hop * hops, 0x5EED + len(name))
    if kind == "full_scale":
        x = [max(-128, min(127, 3 * value)) for value in x]
    fed = [value for start, end in ranges for value in x[start:end]]
    stream = [(fed[i] & 255) | (fed[i + 1] & 255) << 8 | (fed[i + 2] & 255) << 16 | (fed[i + 3] & 255) << 24
              for i in range(0, len(fed), 4)]
    wrong = None if epoch_at is None else stream_v2.stream(ir, x, hop)   # the same stream without the restart
    return stream_v2.stream(ir, x, hop, epoch_at=epoch_at), stream, len(ir["classes"]), hops, epoch_at, wrong


def plan(args, runs=None):
    """(case, kind, rtl scratch folder, inputs, result count, expectation) for every selected case."""
    runs = runs or {"sdk": SDK_RUN, "nn": NN_RUN, "os": OS_RUN, "os_seq": OS_SEQ_RUN,
                    "os_seq_folder": ROOT / "evidence/k9-rel01-offline-20261217"}
    SDK_RUN_, NN_RUN_, OS_RUN_ = runs["sdk"], runs["nn"], runs["os"]
    sdk, nn, os_ = receipt(SDK_RUN_), receipt(NN_RUN_), receipt(OS_RUN_)
    cases = []
    if "sdk" in args.cases:
        inputs = [len(DATA), *DATA]
        expected = oracle(inputs)
        if sha(b"".join(w.to_bytes(4, "little") for w in expected)) != sdk["oracle_sha256"]:
            raise ValueError("SDK oracle differs from the RTL receipt")
        cases.append(("sdk", "halt", ROOT / "evidence" / SDK_RUN_, inputs, len(expected),
                      {"load_sha256": sdk["files_sha256"]["load.hex"], "outputs": expected, "results": len(expected),
                       "crc": zlib.crc32(b"".join(w.to_bytes(4, "little") for w in expected))}))
    for case in (c for c, *_ in NN_CASES if c in args.cases):
        reference, stream, classes, hops, epoch_at, wrong = nn_reference(case)
        if sha(json.dumps(reference).encode()) != nn["models"][case]["reference_sha256"]:
            raise ValueError(f"{case}: recomputed reference differs from the RTL receipt")
        results = hops * (classes + 2)
        expect = {"reference": reference, "classes": classes, "hops": hops, "results": results,
                  "load_sha256": nn["models"][case]["load_sha256"]}
        if epoch_at is not None:
            # INT07 epoch mismatch: the board's records must be rejected as a continuation of the old epoch.
            if wrong[epoch_at:] == reference[epoch_at:]:
                raise ValueError(f"{case}: the epoch restart is not observable in this stream")
            expect.update(epoch_at=epoch_at, wrong_epoch_reference=wrong)
        # The RTL study keeps the exact load list and stream of each case in its evidence (hashed in its receipt).
        cases.append((case, "stream", ROOT / "evidence" / NN_RUN_ / case, stream, results, expect))
    for case in (c for c in OS_CASES if c in args.cases):
        markers = os_["cases"][case]["expected_markers"]
        cases.append((case, "halt", ROOT / "evidence" / OS_RUN_ / case, [0], len(markers),
                      {"load_sha256": os_["files_sha256"][f"{case}/load.hex"], "markers": markers, "results": len(markers)}))
    if "os_seq" in args.cases:
        seq = receipt(runs["os_seq"])
        ir = native_onnx.import_model(ONNX / run_v2_os_seq.MODEL / "model.onnx")
        hop = MODELS[run_v2_os_seq.MODEL][0]
        x = samples(hop * run_v2_os_seq.HOPS, 0x0503)
        expected, reference = run_v2_os_seq.expected_words(ir, x, hop)
        if sha(json.dumps(reference).encode()) != seq["reference_sha256"] or len(expected) != seq["expected_words"]:
            raise ValueError("os_seq: recomputed reference differs from the RTL receipt")
        stream = [(x[i] & 255) | (x[i + 1] & 255) << 8 | (x[i + 2] & 255) << 16 | (x[i + 3] & 255) << 24
                  for i in range(0, len(x), 4)]
        cases.append(("os_seq", "halt", runs["os_seq_folder"], stream, len(expected),
                      {"markers": expected, "results": len(expected), "load_sha256": seq["builds"]["hal"]["load_sha256"],
                       # crt0 calls main then EBREAKs; this firmware never writes PROGRAM_STATUS, so it stays at reset 0
                       # (the RTL study did not check it). The first board run (k7-v2-board-20261213T132314Z-d81702d1)
                       # failed only on the copied pstat == 1 rule of the marker firmwares and is kept.
                       "pstat": 0}))
    return cases


H2T_CASES = ["sdk", *(c for c, *_ in NN_CASES), *OS_CASES, "os_seq", "int04_interleaved", "int04_solo", "o02"]


def plan_h2t(args):
    """The second target's cases: module cases from its RTL receipts, INT04 (two models + non-AI) and O02."""
    receipt(H2T_INPUTS)
    cases = plan(args, {**H2T_RUNS, "os_seq_folder": ROOT / "evidence" / H2T_INPUTS / "os_seq"})
    if any(c.startswith("int04") for c in args.cases):
        int04 = receipt(H2T_RUNS["int04"])
        exp = run_v2_int04.expectations(run_v2_int04.load_irs())
        if exp["reference_sha256"] != int04["reference_sha256"]:
            raise ValueError("int04: recomputed reference differs from the RTL receipt")
        for label in ("interleaved", "solo"):
            if f"int04_{label}" in args.cases:
                stream = exp["streams"][label]
                cases.append((f"int04_{label}", "halt", ROOT / "evidence" / H2T_RUNS["int04"] / label, stream,
                              exp["n_words"], {"results": exp["n_words"], "solo": label == "solo", "int04": exp,
                                               "load_sha256": int04["builds"][label]["load_sha256"], "pstat": 0}))
    if "o02" in args.cases:
        o02 = receipt(H2T_RUNS["o02"])["builds"]["kernel"]
        results = 3 * run_o02_board.TICKS + 4
        cases.append(("o02", "halt", ROOT / "evidence" / H2T_RUNS["o02"] / "kernel", [], results,
                      {"results": results, "symbols": {k: int(v, 16) for k, v in o02["symbols"].items()},
                       "load_sha256": o02["load_sha256"], "pstat": 0, "rtl_stream": [0]}))
    return cases


def require_reviewed_runner_for_h2t():
    """ADR 0043: the second target needs a target-aware runner that an independent review accepted."""
    spec = importlib.util.spec_from_file_location("release_check_board", ROOT / "packages/fault-lab/release_check.py")
    release_check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release_check)
    if RUNNER_SHA256 not in release_check.REVIEWED_RUNNERS or H2T_TARGET.encode() not in (
            ROOT / "packages/fault-sdk/v2_board_run.py").read_bytes():
        raise ValueError("the reviewed runner does not support fv2-pynq-h2t-k4_62 yet (ADR 0043 candidate "
                         "approval, ADR 0043)")


def bundle(folder, mode, rtl, inputs, results, target=TARGET, rtl_stream=None):
    folder.mkdir(parents=True)
    addresses, values = words_of(rtl / "load_addr.hex"), words_of(rtl / "load_word.hex")
    # O02 pushes no input: its RTL run wrote one placeholder word and passed +inputs=0 (rtl_stream).
    if len(addresses) != len(values) or words_of(rtl / "stream.hex") != (inputs if rtl_stream is None else rtl_stream):
        raise ValueError(f"RTL inputs in {rtl.name} differ from the recomputed stream")
    (folder / "load.hex").write_text("".join(f"{a:08x} {w:08x}\n" for a, w in zip(addresses, values)),
                                     encoding="ascii", newline="\n")
    (folder / "stream.bin").write_bytes(b"".join(w.to_bytes(4, "little") for w in inputs))
    files = {name: sha((folder / name).read_bytes()) for name in ("load.hex", "stream.bin")}
    (folder / "manifest.json").write_text(json.dumps({"target": target, "mode": mode, "results": results,
                                                      "files_sha256": files}, indent=1), encoding="ascii")
    return files


def audit(kind, case, events, expect, files=None, inputs=None, mode=None, target=TARGET):
    """Judge one case's raw JSONL. Binds it to the uploaded bundle (files, inputs, mode) and to the independent
    expectation; device counters (count, CRC, pushed/consumed) must agree with the words actually read."""
    begin = events[0] if events else {}
    identity = next((e for e in events if e["event"] == "identity"), None)
    boots = [e for e in events if e["event"] == "boot"]
    end = events[-1] if events else {}
    found = {"identity": identity and [identity["id"], identity["candidate"], identity["params"]],
             "end": end.get("ok"), "error": end.get("error"), "boots": []}
    ok = (begin.get("event") == "begin" and end.get("event") == "end" and end.get("ok") is True
          and [b["boot"] for b in boots] == [0, 1] and found["identity"] == [0xF2B00100, 4, 0x90083128]
          and begin.get("target") == target)
    if files is not None:
        bound = (begin.get("files_sha256") == files and begin.get("mode") == mode
                 and begin.get("inputs") == len(inputs) and begin.get("results") == expect["results"])
        found["bundle_bound"] = bound
        ok = ok and bound
    for boot in boots:
        words = [word for _, word in boot["entries"]]
        stamps = [stamp for stamp, _ in boot["entries"]]
        raw = b"".join(word.to_bytes(4, "little") for word in words)
        row = {"boot": boot["boot"], "status": f"{boot['status']:08x}", "pstat": boot["pstat"], "words": len(words),
               "consumed": boot["consumed"], "pushed": boot["pushed"], "seconds": boot["seconds"],
               "stamps_increase": all(a < b for a, b in zip(stamps, stamps[1:])),
               "counters_agree": (boot["count"] == len(words) and boot["crc"] == zlib.crc32(raw)
                                  and not boot["status"] & 0xE0
                                  and (inputs is None or boot["pushed"] == boot["consumed"] == len(inputs)))}
        if kind == "sdk":
            row["matches_oracle"] = words == expect["outputs"]
            good = (row["matches_oracle"] and boot["status"] & 1 and (boot["status"] >> 16) & 255 == 9
                    and boot["pstat"] == 1 and boot["crc"] == expect["crc"] and boot["consumed"] == boot["pushed"])
        elif kind == "nn":
            try:
                got = records(words, expect["classes"])
            except ValueError:
                got = []
            reference = expect["reference"]
            matching = sum((index, logits, best) == (h, reference[h][0], reference[h][1])
                           for h, (index, logits, best) in enumerate(got))
            row.update(hops=len(got), hops_matching_reference=matching)
            good = len(got) == expect["hops"] == matching and boot["consumed"] == boot["pushed"]
            if "wrong_epoch_reference" in expect:
                wrong, e = expect["wrong_epoch_reference"], expect["epoch_at"]
                same = [(index, logits, best) == (h, wrong[h][0], wrong[h][1]) for h, (index, logits, best) in enumerate(got)]
                row.update(epoch_at=e, hops_matching_wrong_epoch=sum(same),
                           epoch_mismatch_rejected=len(got) == expect["hops"] and all(same[:e]) and not all(same[e:]))
                good = good and row["epoch_mismatch_rejected"]
        elif kind in ("int04", "o02"):
            judged = (run_v2_int04.judge(words, expect["solo"], expect["int04"]) if kind == "int04"
                      else run_o02_board.judge(words, expect["symbols"]))
            row["judged"] = {k: v for k, v in judged.items() if k != "ticks"}
            good = (judged["ok"] and boot["status"] & 1 and (boot["status"] >> 16) & 255 == 9
                    and boot["pstat"] == expect["pstat"])
        else:
            row["markers_match"] = words == expect["markers"]
            good = (row["markers_match"] and boot["status"] & 1 and (boot["status"] >> 16) & 255 == 9
                    and boot["pstat"] == expect.get("pstat", 1))
        row["verdict"] = "PASS" if good and row["stamps_increase"] and row["counters_agree"] else "FAIL"
        ok = ok and row["verdict"] == "PASS"
        found["boots"].append(row)
    found["verdict"] = "PASS" if ok else "FAIL"
    return found


DEFAULT_CASES = ["sdk", *(c for c, *_ in NN_CASES), *OS_CASES, "os_seq"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", nargs="+")
    cli.add_argument("--target", default=TARGET, choices=[TARGET, H2T_TARGET])
    args = cli.parse_args()
    target = args.target
    args.cases = args.cases or (DEFAULT_CASES if target == TARGET else H2T_CASES)
    prefix = "k7-v2-board-" if target == TARGET else "k8-v2-h2t-board-"
    run_id = datetime.now(timezone.utc).strftime(prefix + "%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
    entry = next(item for item in lock["v2_targets"] if item["id"] == target)
    report = {"run_id": run_id, "exit": 1, "evidence_level": "BOARD_MEASURED", "target": target,
              "target_status": entry["status"], "contract_sha256": entry["contract_sha256"],
              "hardware_commit": entry["hardware_commit"], "authorization": "ADR 0024 (owner: 上版的部分我授權給你); 2026-12-11 session: owner issued a new key and installed the revised runner; 2026-12-13 session: owner approved board runs (實版也可以), installed runner 0bb81f54 and a new agent key",
              "rtl_receipts": ([SDK_RUN, NN_RUN, OS_RUN, OS_SEQ_RUN] if target == TARGET
                               else [*H2T_RUNS.values(), H2T_INPUTS]), "runner": RUNNER, "cases": {}}
    relay = board_relay.enabled()
    if relay:
        report["authorization"] = ("ADR 0044: HMAC-signed relay through the owner's root Jupyter shell. "
                                   "Nothing installed persistently. Owner approval required per session.")
    elif target != TARGET:
        report["authorization"] = ("ADR 0043: the owner types the board credentials for install and revoke; each "
                                   "session is approved separately (2026-12-19: 直接做完INT4 O02到可以上板)")
    failures = []
    try:
        # ADR 0024 runner 0bb81f54…, made target-aware by ADR 0043 (owner-approved 2026-12-19).
        if target == TARGET and RUNNER_SHA256 != "548b17b70643ea423533a4afa8bc9bce64eac1467be9089ea570071d6946d52b":
            raise ValueError("local runner differs from ADR 0024/0043")
        if target != TARGET:
            require_reviewed_runner_for_h2t()
        code, out, err = remote(f"sha256sum {RUNNER}; date -u +%Y-%m-%dT%H:%M:%SZ; uname -r; sudo -n -l")
        lines = out.splitlines()
        if code or len(lines) < 3 or not lines[0].split():
            raise ValueError(f"cannot verify board runner: {err}")
        report["board"] = {"runner_sha256": lines[0].split()[0], "board_clock_utc": lines[1], "kernel": lines[2],
                           "host_utc": datetime.now(timezone.utc).isoformat(),
                           "sudo_rules": [line.strip() for line in lines if "NOPASSWD" in line],
                           "transport": "owner root shell relay (ADR 0044)" if relay else "ssh key + sudo rule"}
        if report["board"]["runner_sha256"] != RUNNER_SHA256:
            raise ValueError("installed board runner differs from the reviewed runner")
        for index, (case, mode, rtl, inputs, results, expect) in enumerate(
                plan(args) if target == TARGET else plan_h2t(args)):
            kind = ("sdk" if case == "sdk" else "os" if case in (*OS_CASES, "os_seq") else "int04"
                    if case.startswith("int04") else "o02" if case == "o02" else "nn")
            files = bundle(scratch / case, mode, rtl, inputs, results, target, expect.get("rtl_stream"))
            if files["load.hex"] != expect["load_sha256"]:
                raise ValueError(f"{case}: bundle load list differs from the RTL receipt")
            code, out, err = remote("mktemp -d /home/xilinx/fv2_run_XXXXXXXX")
            folder = out.strip()
            if code or not REMOTE_FOLDER.fullmatch(folder):
                raise ValueError(f"cannot create a remote folder: {err}")
            completed = False
            try:
                if relay:
                    board_relay.upload([scratch / case / name for name in ("manifest.json", "load.hex", "stream.bin")],
                                       folder)
                    copied = subprocess.CompletedProcess([], 0)
                else:
                    copied = subprocess.run([*SSH, "scp", "-q", *KEY, *(f"{linux(scratch / case)}/{name}" for name in
                                             ("manifest.json", "load.hex", "stream.bin")), f"{HOST}:{folder}/"],
                                            capture_output=True, timeout=300)
                if copied.returncode:
                    raise ValueError(f"upload failed: {copied.stderr.decode(errors='replace')}")
                receipt_name = receipt_file(run_id, index, case)
                code, out, err = remote(f"sudo -n /usr/bin/python3 {RUNNER} {safe(folder, REMOTE_FOLDER)} {receipt_name}"
                                        " --program", timeout=900)
                read_code, raw, detail = remote(f"cat /var/lib/fv2-board/{receipt_name}")
                (evidence / f"{case}.jsonl").write_text(raw, encoding="utf-8", newline="\n")
                (evidence / f"{case}.stderr").write_text(err + detail, encoding="utf-8", newline="\n")
                if read_code:
                    raise ValueError(f"cannot retrieve {receipt_name}: {detail}")
                completed = True
            finally:
                cleanup = report.setdefault("cleanup", {})
                try:
                    status, _, detail = remote(f"rm -r -- {safe(folder, REMOTE_FOLDER)}")
                    if status:
                        raise ValueError(f"board cleanup failed for {folder}: {detail}")
                    cleanup[case] = "ok"
                except Exception as error:
                    cleanup[case] = str(error)
                    if completed:
                        raise ValueError(f"cleanup of {case} failed: {error}") from error
            events = [json.loads(line) for line in raw.splitlines() if line.strip()]
            found = audit(kind, case, events, expect, files, inputs, mode, target) if events else {"verdict": "FAIL", "error": err[-400:]}
            if target == TARGET:
                rtl_receipt = (SDK_RUN if kind == "sdk" else OS_SEQ_RUN if case == "os_seq" else OS_RUN if kind == "os"
                               else NN_RUN)
            else:
                rtl_receipt = H2T_RUNS["os_seq" if case == "os_seq" else kind]
            found.update(runner_exit=code, bundle_sha256=files, remote_folder=folder, rtl_receipt=rtl_receipt)
            report["cases"][case] = found
            print(case, found["verdict"], flush=True)
            if found["verdict"] != "PASS" or code:
                failures.append(case)
        if failures:
            raise ValueError(f"board cases failed: {failures}")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir()) if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
