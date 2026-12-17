"""WSL side of tests/audit_h2_dse_history.py (stdlib only, read-only). Prints one JSON object.

For every named log under the H2 ppa tree it reports the sha256, the DRT violation series (one entry per
"Number of violations" line, labelled with the preceding "Start Nth optimization iteration" index, or None for the
initial detailed route), the in-progress count after the last completed pass ("Completing N% with X violations",
the point where a killed run stopped) and the OpenROAD message codes on ERROR lines. Marker files are reported by content.
Usage: python3 h2_dse_wsl.py <ppa/h2 dir> <relative path>...
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ITER = re.compile(rb"Start (\d+)(?:st|nd|rd|th) optimization iteration")
VIOL = re.compile(rb"Number of violations = (\d+)")
PROGRESS = re.compile(rb"Completing (\d+)% with (\d+) violations")
ERROR = re.compile(rb"(?:ERROR|Error)[^\[\n]*\[([A-Z]{3}-\d{4})\]|Error: [^\n]* ([A-Z]{3}-\d{4})\s*$", re.M)


def scan(path):
    data = path.read_bytes()
    series, current, progress = [], None, None
    for line in data.splitlines():
        m = ITER.search(line)
        if m:
            current = int(m[1])
            progress = None
            continue
        m = VIOL.search(line)
        if m:
            series.append([current, int(m[1])])
            progress = None
            continue
        m = PROGRESS.search(line)
        if m:
            progress = [int(m[1]), int(m[2])]
    errors = sorted({a.decode() or b.decode() for a, b in ERROR.findall(data)})
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "drt": series, "in_progress": progress, "errors": errors}


def main(argv):
    base = Path(argv[0])
    out = {}
    for rel in argv[1:]:
        p = base / rel
        if not p.exists():
            out[rel] = None
        elif p.suffix in (".txt", ".note", ".exit"):
            data = p.read_bytes()
            out[rel] = {"sha256": hashlib.sha256(data).hexdigest(), "text": data.decode(errors="replace")[:2000]}
        else:
            out[rel] = scan(p)
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1:])
