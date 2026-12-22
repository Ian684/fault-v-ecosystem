"""Take one condition at a time out of a checking module and see whether its unit tests notice.

python -B tests/mutate_refusals.py packages/fault-lab/release_check.py test_release_refusals test_release_check ...

Each change makes one `if`, one clause of an and/or, or one listed value ineffective. The file on disk is never changed:
every run is a new process that imports the changed text. A change that no test notices is printed; it is either a
missing test or a condition that another one already covers. docs/RUNBOOK.md lists the modules and their tests.
"""
import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import importlib.machinery
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def changes(raw):
    """[(line, old text, new text, changed file)] for every condition in the module."""
    starts, found = [0], []
    for line in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def change(node, new):
        begin, end = (starts[a - 1] + b for a, b in ((node.lineno, node.col_offset), (node.end_lineno, node.end_col_offset)))
        changed = raw[:begin] + new.encode() + raw[end:]
        ast.parse(changed)      # a text that cannot be read would count as noticed
        found.append((node.lineno, " ".join(raw[begin:end].decode().split()), new, changed))

    def listed(node):
        if isinstance(node, (ast.Set, ast.Tuple, ast.List)) and all(isinstance(item, ast.Constant) for item in node.elts):
            for item in node.elts:
                change(item, "'(removed)'")

    for node in ast.walk(ast.parse(raw)):
        if isinstance(node, ast.BoolOp):
            for value in node.values:
                change(value, "False" if isinstance(node.op, ast.Or) else "True")
        elif isinstance(node, (ast.If, ast.IfExp)):
            change(node.test, "False")
            change(node.test, "True")
        elif isinstance(node, ast.comprehension):
            listed(node.iter)
            for test in node.ifs:
                change(test, "False")
                change(test, "True")
        elif isinstance(node, ast.For):
            listed(node.iter)
        elif isinstance(node, ast.Compare):
            for value in node.comparators:
                listed(value)
    return sorted(found, key=lambda item: item[:3])


def run_tests(target, modules):
    """In the new process: import the target from standard input instead of from its file."""
    text = sys.stdin.buffer.read()
    loader = importlib.machinery.SourceFileLoader
    get_data, path_stats = loader.get_data, loader.path_stats

    def changed(path):
        return Path(path).resolve() == target

    def stats(self, path):
        if changed(path):
            raise OSError      # no cached bytecode
        return path_stats(self, path)
    loader.get_data = lambda self, path: text if changed(path) else get_data(self, path)
    loader.path_stats = stats
    sys.path.insert(0, str(ROOT / "tests"))
    sys.path.insert(0, str(ROOT))
    result = unittest.TextTestRunner(failfast=True, verbosity=0).run(unittest.defaultTestLoader.loadTestsFromNames(modules))
    return 0 if result.wasSuccessful() and result.testsRun else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", type=Path)
    parser.add_argument("tests", nargs="+")
    parser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    target = args.target.resolve()
    if args.child:
        return run_tests(target, args.tests)
    raw = target.read_bytes()

    def passes(text):
        return subprocess.run([sys.executable, "-B", __file__, str(target), *args.tests, "--child"], input=text, cwd=ROOT,
                              capture_output=True, timeout=300).returncode == 0
    if not passes(raw):
        raise SystemExit("the tests fail on the unchanged file")
    found = changes(raw)
    with ThreadPoolExecutor(args.jobs) as pool:
        unnoticed = [item for item, ok in zip(found, pool.map(lambda item: passes(item[3]), found)) if ok]
    for line, old, new, _ in unnoticed:
        print(f"NOT NOTICED  line {line}: {old[:150]}  ->  {new}")
    print(f"{len(found)} changes, {len(unnoticed)} not noticed")
    return 1 if unnoticed else 0


if __name__ == "__main__":
    raise SystemExit(main())
