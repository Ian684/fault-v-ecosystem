"""Execute a pinned local speech script while denying access to held-out WAVs."""
import os
from pathlib import Path
import runpy
import sys


def deny_test_audio(dataset):
    dataset = dataset.resolve()
    testing = {os.path.normcase(str((dataset / relative).resolve())) for relative in
               (dataset / "testing_list.txt").read_text(encoding="ascii").splitlines()}
    if not testing:
        raise ValueError("empty Speech Commands test list")

    def audit(event, args):
        if event == "open" and isinstance(args[0], (str, bytes)):
            path = os.fsdecode(args[0])
            if path.lower().endswith(".wav") and os.path.normcase(os.path.realpath(path)) in testing:
                raise PermissionError("held-out Speech Commands audio access denied")

    os.environ.pop("FAULTV2_UNSEAL_TEST", None)
    os.environ["FAULTV2_SPEECH"] = str(dataset)
    sys.addaudithook(audit)
    return len(testing)


def main():
    dataset, script, *arguments = sys.argv[1:]
    script = str(Path(script).resolve())
    blocked = deny_test_audio(Path(dataset))
    print(f"Guarded {blocked} held-out WAV paths", flush=True)
    sys.argv = [script, *arguments]
    runpy.run_path(script, run_name="__main__")


if __name__ == "__main__":
    main()
