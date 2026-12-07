"""Cross-check the bounded reachability receipt against the solver VCDs."""
import argparse
import json
from pathlib import Path

from run_rvfi_reach import SIGNALS, matches, sha


def states(path):
    symbols, state = {}, {}
    step = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("$var "):
            _, _, _, symbol, name, *_ = line.split()
            if name.startswith(r"\w.") and name[3:] in SIGNALS:
                symbols[symbol] = name[3:]
        elif line.startswith("#"):
            if step > 0 and len(state) == len(SIGNALS):
                yield step, state.copy()
            step = int(line[1:])
        else:
            if line.startswith("b") and " " in line:
                value, symbol = line[1:].split()
            elif line and line[0] in "01xz":
                value, symbol = line[0], line[1:]
            else:
                continue
            if symbol in symbols:
                name = symbols[symbol]
                if set(value) <= {"0", "1"}:
                    state[name] = int(value, 2)
                else:
                    state.pop(name, None)
    if step > 0 and len(state) == len(SIGNALS):
        yield step, state.copy()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("receipt", type=Path)
    row = cli.parse_args().receipt
    receipt = json.loads(row.read_bytes())
    if not receipt["results"]:
        raise ValueError("reachability receipt is empty")
    checked = {}
    for probe in receipt["results"]:
        if not probe["verified"]:
            continue
        index = probe["index"]
        filename = f"reach-{index:02}.vcd"
        path = row.parent / filename
        if sha(path.read_bytes()) != receipt["files_sha256"][filename]:
            raise ValueError(f"{filename}: digest mismatch")
        # Yosys SAT step 1 is the asserted-reset sample; initial RVFI state can be arbitrary.
        hits = [{"step": step, **state} for step, state in states(path) if step > 1 and matches(index, state)]
        if not hits or hits != [hit for hit in probe["hits"] if hit["step"] > 1]:
            raise ValueError(f"{filename}: waveform and solver transcript disagree")
        checked[probe["probe"]] = [hit["step"] for hit in hits]
    if not checked:
        raise ValueError("no verified probe waveforms")
    print(json.dumps({"source_run": receipt["run_id"], "verified_waveforms": checked}, indent=2))


if __name__ == "__main__":
    main()
