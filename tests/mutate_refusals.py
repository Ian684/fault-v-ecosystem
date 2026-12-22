"""Take one condition at a time out of a checking module and see whether its unit tests notice.

python -B tests/mutate_refusals.py packages/fault-lab/release_check.py test_release_refusals test_release_check ...

Each change makes one `if`, one clause of an and/or, or one listed value ineffective. The file on disk is never changed:
every run is a new process that imports the changed text. A change that no test notices is printed; it is either a
missing test or a condition that another one already covers. docs/RUNBOOK.md lists the modules and their tests.

A changed program may never stop, or allocate without end. Each process therefore has a memory limit and a time limit, and
reaching one counts as noticed. All processes together use at most --jobs times --memory.
"""
import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import importlib.machinery
import os
from pathlib import Path
import subprocess
import sys
import time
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


def limit_memory(size):
    """This process, and each one it starts, gets a MemoryError instead of more than `size` bytes."""
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_DATA, (size, size))
        return
    import ctypes
    from ctypes import c_int64, c_size_t, c_uint64, wintypes

    class Limits(ctypes.Structure):              # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", c_int64 * 2), ("flags", wintypes.DWORD), ("working_set", c_size_t * 2),
                    ("processes", wintypes.DWORD), ("affinity", c_size_t), ("classes", wintypes.DWORD * 2),
                    ("io", c_uint64 * 6), ("process_memory", c_size_t), ("rest", c_size_t * 3)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD
    kernel.AssignProcessToJobObject.argtypes = wintypes.HANDLE, wintypes.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    limits = Limits(flags=0x100, process_memory=size)                                       # LIMIT_PROCESS_MEMORY
    if not (job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        raise ctypes.WinError(ctypes.get_last_error())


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
    parser.add_argument("--jobs", type=int, default=min(3, os.cpu_count() or 1))
    parser.add_argument("--memory", type=int, default=1536, help="limit for each process in MiB")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    target = args.target.resolve()
    if args.child:
        limit_memory(args.memory << 20)
        return run_tests(target, args.tests)
    raw = target.read_bytes()

    def passes(text, limit=300):
        command = [sys.executable, "-B", __file__, str(target), *args.tests, "--child", "--memory", str(args.memory)]
        try:
            return subprocess.run(command, input=text, cwd=ROOT, capture_output=True, timeout=limit).returncode == 0
        except subprocess.TimeoutExpired:
            return False
    start = time.perf_counter()
    if not passes(raw):
        raise SystemExit("the tests fail on the unchanged file")
    limit = 20 + 5 * (time.perf_counter() - start)
    found = changes(raw)
    with ThreadPoolExecutor(args.jobs) as pool:
        unnoticed = [item for item, ok in zip(found, pool.map(lambda item: passes(item[3], limit), found)) if ok]
    for line, old, new, _ in unnoticed:
        print(f"NOT NOTICED  line {line}: {old[:150]}  ->  {new}")
    print(f"{len(found)} changes, {len(unnoticed)} not noticed")
    return 1 if unnoticed else 0


if __name__ == "__main__":
    raise SystemExit(main())
