"""Rehearse the whole LAB04 extension without the test fold and without a board: a few hops of the tune fold go through the
registered run, the bundle, host.py on the simulated shell and the audit. In WSL, about two minutes:

  python3 -B tests/rehearse_lab04_board.py

It writes nothing outside a temporary folder. The bitstreams are stand-ins, because the shells are simulated.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_lab04_board as board  # noqa: E402
import make_lab04_board_bundle as bundle  # noqa: E402
import run_lab04_own as own  # noqa: E402
from lab04_checks import require  # noqa: E402

HOPS, UNITS = 5, [f"u{i}" for i in range(2)]
pilot, registered, shells = own.pilot, own.registered, own.shells


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    real, digest, _ = own.lab.registration(approved=False)
    base = real | dict(cells=[["ecg5_flat", 32, HOPS], ["ecg5_gap", 64, HOPS]], units=UNITS,
                       statistics=real["statistics"] | dict(min_units=len(UNITS), draws=50))
    whole = {m: pilot.stream("tune", m, None) for m in base["models"]}
    streams = {(u, m): whole[m][(i + 1) * 1000:][:HOPS * 64] for i, u in enumerate(UNITS) for m in whole}
    want = {(m, hop, u): pilot.expected(m, streams[u, m][:hop * HOPS], hop) for m, hop, _ in base["cells"] for u in UNITS}
    b10 = {key: dict(status="OK", exact=True, l2=[10_000] * HOPS, cls=[w["cls"] for w in rows]) for key, rows in want.items()}
    reg = dict(cores=dict.fromkeys(own.CORES), primary=["B2", "ecg5_flat", 32], b2_thresholds={f"{m}_{h}": "0,1,1" for m, h, _ in base["cells"]},
               lab04_registration_sha256=digest, locked_files={"tests/lab04_board/host.py": sha(shells.BOARD / "host.py")})
    with tempfile.TemporaryDirectory(prefix="lab04-rehearsal-") as tmp:
        root = Path(tmp)
        own.extension = lambda: (reg, base, "contract")
        own.lab.registration = lambda *_, **__: (base, digest, "approval")
        registered.test_streams, registered.b10_records = lambda _: streams, lambda _: b10
        old = {}
        own.registered_traces = lambda _: old
        for module in (own, board, bundle):
            module.ROOT = root
        (root / "evidence/run").mkdir(parents=True), (root / "work").mkdir(), (root / "done").mkdir()
        shells.stage(root / "work")
        shells.build(root / "work")
        print("built", flush=True)
        with ThreadPoolExecutor(6) as pool:
            rows = own.simulate_all(root / "work", root / "done", reg, base, streams, pool)
        old.update({key: row["log"] for key, row in rows.items() if key[:2] in own.AGAIN})
        result = own.audit(reg, base, rows, streams, b10)
        require(result["complete"] and result["exact_hops"] == 3 * len(base["cells"]) * len(UNITS) * HOPS, "the simulated run")
        run = root / "evidence/run"
        pilot.pack(run, {key: row["log"] for key, row in rows.items()})
        (run / "runs.json").write_text(json.dumps({key: {k: v for k, v in row.items() if k != "log"} for key, row in rows.items()}))
        (run / "receipt.json").write_text(json.dumps(dict(exit=0, part="run", extension_sha256="contract", files={
            name: sha(run / name) for name in ("runs.json", "traces.tar.gz")})))
        print("simulated", len(rows), flush=True)
        built = {}
        for shell in shells.SHELLS:
            (root / "bits" / shell).mkdir(parents=True)
            for suffix in ("bit", "hwh"):
                (root / "bits" / shell / f"{shell}.{suffix}").write_text(f"stand-in {shell} {suffix}")
            built[shell] = dict(usable=True, result=dict(mhz=0.5), bitstream_sha256=sha(root / f"bits/{shell}/{shell}.bit"),
                                hwh_sha256=sha(root / f"bits/{shell}/{shell}.hwh"))
        (root / "evidence/bits").mkdir()
        (root / "evidence/bits/receipt.json").write_text(json.dumps(dict(exit=0, build_folder="bits", shells=built)))
        bundle.make(run, root / "evidence/bits", root / "bundle")
        bundle.rehearse(root / "bundle", root / "out", len(UNITS))
        plan, received = json.loads((root / "out/bundle/plan.json").read_bytes()), root / "out/receipts"
        final = board.audit(received, plan, sha(root / "out/bundle/plan.json"))
        require(final["complete"] and final["runs"] == len(rows) and not final["runs_that_differ"], f"the audit: {final['runs_that_differ']}")
        print(f"rehearsed: {final['runs']} runs, {final['status_writes']} status writes, {final['exact_hops']} exact hops", flush=True)
        # A stream sample changed in the bundle must be refused by host.py and reported by the audit.
        name = "B4.npz"
        with bundle.np.load(root / "out/bundle" / name) as images:
            arrays = dict(images)
        arrays["x_ecg5_flat_32_u1"] = arrays["x_ecg5_flat_32_u1"] ^ 1
        bundle.np.savez_compressed(root / "bundle" / name, **arrays)
        changed = json.loads((root / "bundle/plan.json").read_bytes())
        changed["files"][name] = sha(root / "bundle" / name)
        (root / "bundle/plan.json").write_text(json.dumps(changed))
        bundle.rehearse(root / "bundle", root / "again", len(UNITS))
        final = board.audit(root / "again/receipts", json.loads((root / "again/bundle/plan.json").read_bytes()), sha(root / "again/bundle/plan.json"))
        require(list(final["runs_that_differ"]) == ["B4_ecg5_flat_32_u1"] and not final["complete"], "a changed sample was not reported")
        print("a changed sample is reported:", final["runs_that_differ"], flush=True)


if __name__ == "__main__":
    main()
