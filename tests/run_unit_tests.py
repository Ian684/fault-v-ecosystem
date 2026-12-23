"""Run every tests/test_*.py module in its own process, several at a time.

Each module runs exactly as `python -B -m unittest discover -s tests -p <module>` from the repository root. A module
that passes only because another one ran first fails here; one process for the whole suite cannot show that.
Usage: python tests/run_unit_tests.py [--jobs N] [--list-skipped]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import locale
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SKIPPED = re.compile(r"^\w+ \(([\w.]+)\)(?:\n.*)? \.\.\. skipped (.*)$", re.M)         # with or without a docstring line


def decoded(raw):
    """What a module printed, in the encoding of this computer."""
    return (raw or b"").decode(locale.getpreferredencoding(False), "replace").replace("\r\n", "\n")


def run(module, verbose):
    start = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", module,
                               *["-v"] * verbose], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        text, code = decoded(proc.stdout), proc.returncode
    except subprocess.TimeoutExpired as exc:
        text, code = decoded(exc.stdout) + "\ntimed out after 600 s", 1
    ran = re.findall(r"^Ran (\d+) tests? in", text, re.M)
    skipped = re.findall(r"^OK \(.*skipped=(\d+)", text, re.M)
    count, skips = (int(found[-1]) if found else 0 for found in (ran, skipped))
    # A class that its setUpClass skips counts as one skip and no test.
    return {"module": module, "passed": code == 0 and count + skips > 0, "tests": count,
            "skipped": skips, "names": SKIPPED.findall(text),
            "seconds": time.perf_counter() - start, "text": text}


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    cli.add_argument("--list-skipped", action="store_true", help="name every skipped test and its reason")
    args = cli.parse_args()
    start = time.perf_counter()
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(partial(run, verbose=args.list_skipped),
                             sorted(path.name for path in (ROOT / "tests").glob("test_*.py"))))
    failed = [row for row in rows if not row["passed"]]
    for row in failed:
        print(f"FAILED {row['module']}\n{row['text']}\n")
    print("slowest: " + ", ".join(f"{row['module']} {row['seconds']:.0f} s"
                                  for row in sorted(rows, key=lambda row: -row["seconds"])[:3]))
    skipped = [f"{row['module']} {row['skipped']}" for row in rows if row["skipped"]]
    if skipped:
        print("skipped: " + ", ".join(skipped))
    for row in rows if args.list_skipped else ():
        if len(row["names"]) != row["skipped"]:
            raise ValueError(f"{row['module']} skipped {row['skipped']} tests but named {len(row['names'])}")
        for name, reason in row["names"]:
            print(f"SKIPPED {name}: {reason}")
    print(f"Ran {sum(row['tests'] for row in rows)} tests in {len(rows)} modules, "
          f"{time.perf_counter() - start:.0f} s, skipped {sum(row['skipped'] for row in rows)}")
    print("FAILED: " + ", ".join(row["module"] for row in failed) if failed else "OK")
    return int(bool(failed))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
