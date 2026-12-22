"""Run every tests/test_*.py module in its own process, several at a time.

Each module runs exactly as `python -B -m unittest discover -s tests -p <module>` from the repository root. A module
that passes only because another one ran first fails here; one process for the whole suite cannot show that.
Usage: python tests/run_unit_tests.py [--jobs N]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def run(module):
    start = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", module],
                              cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        text, code = proc.stdout.decode("utf-8", "replace"), proc.returncode
    except subprocess.TimeoutExpired as exc:
        text, code = (exc.stdout or b"").decode("utf-8", "replace") + "\ntimed out after 600 s", 1
    ran = re.findall(r"^Ran (\d+) tests? in", text, re.M)
    skipped = re.findall(r"^OK \(.*skipped=(\d+)", text, re.M)
    count = int(ran[-1]) if ran else 0
    return {"module": module, "passed": code == 0 and count > 0, "tests": count,
            "skipped": int(skipped[-1]) if skipped else 0, "seconds": time.perf_counter() - start, "text": text}


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    args = cli.parse_args()
    start = time.perf_counter()
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, sorted(path.name for path in (ROOT / "tests").glob("test_*.py"))))
    failed = [row for row in rows if not row["passed"]]
    for row in failed:
        print(f"FAILED {row['module']}\n{row['text']}\n")
    print("slowest: " + ", ".join(f"{row['module']} {row['seconds']:.0f} s"
                                  for row in sorted(rows, key=lambda row: -row["seconds"])[:3]))
    skipped = [f"{row['module']} {row['skipped']}" for row in rows if row["skipped"]]
    if skipped:
        print("skipped: " + ", ".join(skipped))
    print(f"Ran {sum(row['tests'] for row in rows)} tests in {len(rows)} modules, "
          f"{time.perf_counter() - start:.0f} s, skipped {sum(row['skipped'] for row in rows)}")
    print("FAILED: " + ", ".join(row["module"] for row in failed) if failed else "OK")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
