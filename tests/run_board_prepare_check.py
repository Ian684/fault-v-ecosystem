"""Verify the K4 transfer archive against the real staged bundle without connecting to a board."""
from datetime import datetime, timezone
import json
import shutil
import subprocess
import tarfile
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def main():
    run = datetime.now(timezone.utc).strftime("k1-k4-transport-prepare-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run
    evidence.mkdir()
    staged = ".tooling/K4_75-scenario-b-pu3-gap"
    output = f".tooling/{run}"
    mount = execute(["wsl", "-d", "Ubuntu-D", "--", "wslpath", "-a", ROOT.as_posix()], evidence, "wslpath").strip()
    linux = ["wsl", "-d", "Ubuntu-D", "--cd", mount, "--", "bash"]
    runner = "packages/fault-sdk/run_k4_board_once.sh"
    sdk = ROOT / "packages/fault-sdk/k4_board_smoke.py"
    summary = json.loads(execute([*linux, runner, staged, output, "unused", "--prepare"], evidence, "prepare"))
    archive = ROOT / output / "deployment.tar"
    with tarfile.open(archive) as tar:
        expected = {**summary["hashes"], "manifest.json": sha((ROOT / staged / "manifest.json").read_bytes()),
                    "k4_board_smoke.py": sha(sdk.read_bytes())}
        if sorted(tar.getnames()) != sorted(expected):
            raise ValueError("K4 deployment archive includes a missing, duplicate or unexpected member")
        for member in tar.getmembers():
            if not member.isfile() or sha(tar.extractfile(member).read()) != expected[member.name]:
                raise ValueError(f"incorrect prepared asset: {member.name}")
    cli = [*linux, runner, staged, output + "-unauthorized", "unused"]
    denied = subprocess.run(cli, capture_output=True, timeout=15)
    (evidence / "missing-mode.stderr").write_bytes(denied.stderr)
    if denied.returncode != 2 or (ROOT / (output + "-unauthorized")).exists():
        raise ValueError("the helper accepted implicit board access")
    copied = ROOT / output / "changed-bundle"
    copied.mkdir()
    for name in expected.keys() - {"k4_board_smoke.py"}:
        shutil.copyfile(ROOT / staged / name, copied / name)
    with (copied / "fv2.bit").open("ab") as altered:
        altered.write(b"changed")
    wrong_output = output + "-wrong-bitstream"
    wrong_bit = [*linux, runner, copied.relative_to(ROOT).as_posix(), wrong_output, "unused", "--prepare"]
    rejected = subprocess.run(wrong_bit, capture_output=True, timeout=15)
    (evidence / "changed-bitstream.stderr").write_bytes(rejected.stderr)
    if (rejected.returncode != 1 or b"does not match the approved K4 test" not in rejected.stderr
            or (ROOT / wrong_output).exists()):
        raise ValueError("the helper accepted a changed bitstream")
    receipt = {"run_id": run, "exit": 0, "execution_scope": "LOCAL_PREPARE", "prepared_asset_sha256": expected,
               "tar_sha256": sha(archive.read_bytes()), "explicit_mode_negative":
                   {"command": cli, "exit": denied.returncode},
               "bitstream_negative": {"command": wrong_bit, "exit": rejected.returncode},
               "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir())}}
    (evidence / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
