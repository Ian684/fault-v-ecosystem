"""Pack the LAB04 runs for the PYNQ-Z2: four bitstreams, the images of 720 runs and the program that runs them.

  python3 -B tests/make_lab04_board_bundle.py --simulated evidence/<lab04-own-run id> --bitstreams evidence/<lab04-bitstreams id> <new folder>
  python3 -B tests/make_lab04_board_bundle.py --rehearse <bundle> <new folder> [--units 1] [--only B1,B2,B3,B4,B5]

Runs in WSL, because it links the firmware. Every memory image must have the hash of the image that was simulated, and each
bitstream the hash of its build receipt. The rehearsal runs host.py on the bundle itself with a simulated shell in place of
the board: the same loads, waits, reads and records.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from lab04_checks import require  # noqa: E402
import lab04_shell as shells  # noqa: E402
from lab04_shell import host  # noqa: E402
import run_lab04_own as own  # noqa: E402
import run_lab04_registered as registered  # noqa: E402

ORDER = {"cv32": ["B5"], "pico": ["B4"], "zmmul": ["B3"], "soc10": ["B1", "B2", "B0"]}     # a fault shows early, B0 takes longest


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make(simulated, bitstreams, out):
    reg, base, contract = own.extension()
    receipt, build = (json.loads((folder / "receipt.json").read_bytes()) for folder in (simulated, bitstreams))
    require(receipt["exit"] == 0 and receipt["extension_sha256"] == contract and receipt["files"]["runs.json"] == digest(simulated / "runs.json"),
            "the simulated run does not belong to this contract")
    require(build["exit"] == 0 and set(build["shells"]) == set(ORDER) and all(s["usable"] for s in build["shells"].values()), "the bitstreams")
    rows = json.loads((simulated / "runs.json").read_bytes())
    streams = registered.test_streams(base)
    out.mkdir()
    runs, builds = {}, []
    with tempfile.TemporaryDirectory(prefix="lab04-bundle-") as tmp:
        work = Path(tmp)
        shells.stage(work)
        items = {f"{m}_{hop}": own.quietly(own.generate, work, m, hop, hops) for m, hop, hops in base["cells"]}
        for shell, configs in ORDER.items():
            for name in (f"{shell}.bit", f"{shell}.hwh"):
                (out / name).write_bytes((ROOT / build["build_folder"] / shell / name).read_bytes())
            require((digest(out / f"{shell}.bit"), digest(out / f"{shell}.hwh")) ==
                    (build["shells"][shell]["bitstream_sha256"], build["shells"][shell]["hwh_sha256"]), f"{shell}: another bitstream")
            _, tag, fill, stops = shells.SHELLS[shell]
            builds.append(dict(bitstream=f"{shell}.bit", tag=tag, fill=fill, stops=stops, mhz=build["shells"][shell]["result"]["mhz"],
                               configs=configs))
            for config in configs:
                arrays, runs[config] = {}, []
                for cell, item in items.items():
                    folder = work / f"{config}_{cell}"
                    folder.mkdir()
                    size = item["hops"] * item["hop"]
                    extra = own.flags(reg["b2_thresholds"][cell]) if config == "B2" else []
                    made = shells.image(work, folder, config, item, np.zeros(size, np.int8), extra)
                    arrays[f"text_{cell}"] = made["text"][:made["code_words"]]
                    arrays[f"data_{cell}"] = made["data"][:made["data_words"]]
                    for unit in base["units"]:
                        key = f"{config}_{cell}_{unit}"
                        x = streams[unit, item["model"]][:size]
                        require(len(x) == size and np.array_equal(x, x.astype(np.int8)), f"{key}: the samples are not 8 bits wide")
                        words = np.frombuffer(x.astype(np.int8).tobytes(), "<u4")
                        data = made["data"].copy()
                        data[made["stream_at"]:made["stream_at"] + len(words)] = words
                        memory = hashlib.sha256(made["text"].tobytes() + data.tobytes()).hexdigest()
                        require(memory == rows[key]["memory_sha256"], f"{key}: another image than the simulated one")
                        arrays[f"x_{cell}_{unit}"] = words
                        runs[config].append(dict(key=key, text=f"text_{cell}", data=f"data_{cell}", stream=f"x_{cell}_{unit}",
                                                 stream_at=made["stream_at"], last=made["last"], bss_end=made["bss_end"],
                                                 limit=rows[key]["cycles"] * 3 // 2 + 1_000_000, memory_sha256=memory))
                np.savez_compressed(out / f"{config}.npz", **arrays)
    (out / "host.py").write_bytes(Path(host.__file__).read_bytes())
    files = {p.name: digest(p) for p in sorted(out.iterdir())}
    plan = dict(format="fv-lab04-board/1", extension_sha256=contract, simulated=simulated.name, bitstreams=bitstreams.name,
                builds=builds, runs=runs, files=files)
    (out / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf8", newline="\n")
    (out / "SHA256SUMS").write_text("".join(f"{digest(p)}  {p.name}\n" for p in sorted(out.iterdir())), encoding="utf8", newline="\n")
    print(f"{out}: {sum(map(len, runs.values()))} runs, {sum(p.stat().st_size for p in out.iterdir()) / 1e6:.1f} MB, plan "
          f"{digest(out / 'plan.json')[:16]}")


class Registers:
    """/dev/mem of the simulated board. Time passes when the program looks at the status register."""

    def __init__(self, sim):
        self.sim = sim

    def __getitem__(self, index):
        if index << 2 == host.STAT:
            self.sim.wait(500_000)
        return self.sim.read(index << 2)

    def __setitem__(self, index, value):
        self.sim.write(index << 2, int(value))


def fake_board(work, clock):
    """What host.py needs of the board: loading a bitstream, the clock and the register window."""
    pynq, ps, state = types.ModuleType("pynq"), types.ModuleType("pynq.ps"), {}

    def overlay(path):
        if state:
            state["sim"].process.stdin.flush()                    # the last write of host.py waits for no answer
            state.pop("sim").__exit__()
        state["sim"] = shells.SimShell(work / f"shell_{Path(path).stem}" / "sim")
    pynq.Overlay, ps.Clocks = overlay, types.SimpleNamespace(fclk0_mhz=clock)
    sys.modules["pynq"], sys.modules["pynq.ps"] = pynq, ps
    return lambda: Registers(state["sim"])


def rehearse(bundle, out, units, only=None):
    """host.py as it is, on a copy of the bundle with fewer patients and a clock as slow as the simulation."""
    plan = json.loads((bundle / "plan.json").read_bytes())
    out.mkdir()
    copy = out / "bundle"
    copy.mkdir()
    for name in plan["files"]:
        (copy / name).write_bytes((bundle / name).read_bytes())
    for build in plan["builds"]:
        build["mhz"] = 0.5                                        # the time limits follow the clock
    keep = set(own.lab.registration()[0]["units"][:units])
    plan["runs"] = {c: [r for r in rows if r["key"].rsplit("_", 1)[1] in keep] for c, rows in plan["runs"].items()}
    (copy / "plan.json").write_text(json.dumps(plan), encoding="utf8")
    with tempfile.TemporaryDirectory(prefix="lab04-rehearsal-") as tmp:
        work = Path(tmp)
        shells.stage(work)
        shells.build(work)
        sys.argv = ["host.py", str(out / "receipts"), *(["--only", only] if only else [])]
        program = types.ModuleType("board_host")                  # the file of the bundle, not the one of this repository
        program.__file__ = str(copy / "host.py")
        exec(compile((copy / "host.py").read_text(encoding="utf8"), str(copy / "host.py"), "exec"), program.__dict__)
        program.board_registers = fake_board(work, 0.5)
        program.main()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simulated", type=Path)
    parser.add_argument("--bitstreams", type=Path)
    parser.add_argument("--rehearse", type=Path)
    parser.add_argument("--units", type=int, default=1)
    parser.add_argument("--only", help="configurations to rehearse; B0 needs ten minutes for one patient")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.rehearse:
        return rehearse(args.rehearse.resolve(), args.out.resolve(), args.units, args.only)
    if not (args.simulated and args.bitstreams):
        parser.error("--simulated and --bitstreams are needed")
    return make(args.simulated.resolve(), args.bitstreams.resolve(), args.out.resolve())


if __name__ == "__main__":
    sys.exit(main())
