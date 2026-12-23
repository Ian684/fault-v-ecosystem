"""Build the wheel, install it in a new environment and run it next to this checkout: every answer must be the same.

Usage: python tests/check_wheel.py [--no-isolation]
Needs a RISC-V GCC. It is left out of the unit tests because the build and the new environment take about a minute.
With --no-isolation pip uses the setuptools of this Python and no network.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import venv

ROOT = Path(__file__).resolve().parents[1]
TARGET, V2 = ("--target", "fv1-asic-core"), ("--target", "fv2-pynq-k4_75")


def run(argv, cwd):
    proc = subprocess.run([str(item) for item in argv], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          timeout=600)
    if proc.returncode:
        raise SystemExit(f"{argv[-3:]} exited {proc.returncode}\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")
    return proc.stdout


def answers(command, out):
    """What one fv gives for the same work: printed answers, and the bytes of the firmware that it built."""
    out.mkdir()
    sdk, image, words = out / "sdk", out / "v2", out / "input.hex"
    words.write_text("2\n11223344\n80ff7f01\n", encoding="ascii")
    result = {"contract verify": run([*command, "contract", "verify"], out)}
    run([*command, "firmware", "build", *TARGET, "--source", ROOT / "examples/soc-dma/main.c", "--output-dir", sdk], out)
    result["1.0 firmware"] = (sdk / "firmware.fvp").read_bytes()
    result["1.0 run"] = run([*command, "sim", "run", sdk / "firmware.fvp", *TARGET, "--cycles", "accurate"], out)
    run([*command, "v2", "build", ROOT / "examples/v2-zmmul/main.c", *V2, "--output-dir", image], out)
    result["2.0 firmware"] = (image / "load.hex").read_bytes()
    result["2.0 run"] = run([*command, "v2", "sim", image, *V2, "--input", words], out)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--no-isolation", action="store_true")
    args = cli.parse_args()
    with TemporaryDirectory(prefix="fault-v-wheel-") as temp:
        temp = Path(temp)
        offline = ["--no-build-isolation", "--no-index"] if args.no_isolation else []
        run([sys.executable, "-m", "pip", "wheel", "--no-deps", *offline, "-w", temp, "."], ROOT)
        wheel, = temp.glob("*.whl")
        venv.create(temp / "env", with_pip=True)
        scripts = temp / "env" / ("Scripts" if sys.platform == "win32" else "bin")
        run([scripts / "python", "-m", "pip", "install", "--no-deps", "--no-index", wheel], temp)
        with ThreadPoolExecutor(2) as pool:
            installed, checkout = pool.map(answers, ([scripts / "fv"], [sys.executable, "-B", ROOT / "fv.py"]),
                                           (temp / "installed", temp / "checkout"))
        for name, answer in installed.items():
            if answer != checkout[name]:
                raise SystemExit(f"{name} differs:\n{answer[:1500]}\n---\n{checkout[name][:1500]}")
            print("same:", name)
        print(f"{wheel.name}: {wheel.stat().st_size} bytes, installed fv equals this checkout")


if __name__ == "__main__":
    main()
