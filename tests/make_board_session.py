"""Stage one owner board session for both 2.0 targets (ADR 0043; RUNBOOK "REL01 owner procedure").

Writes a fresh staging folder (default .tooling/board-session-<UTC>) with:
  fv2_board_run.py          the reviewed runner (packages/fault-sdk/v2_board_run.py, refused unless it is listed in
                            release_check.REVIEWED_RUNNERS)
  fv2.bit, fv2.hwh          fv2-pynq-k4_75, checked against its locked manifest
  h2t/fv2.bit, h2t/fv2.hwh  fv2-pynq-h2t-k4_62, checked against its locked manifest (only with a runner that
                            supports it)
  board_install.sh          runs on the board as root: installs runner, bitstreams, one sudo rule, the agent key
  owner_run.sh / owner_revoke.sh   one SSH login shared by both (ControlMaster), so the owner types the xilinx
                            password once to log in and once per sudo
  session.ps1               the whole session in order (see its header); the owner only types the password
  SHA256SUMS
With --relay URL (ADR 0044) it also writes relay/: the same runner and bitstreams under plain file names and
relay_install.sh, and prints the line for the owner's root shell that fetches, checks and installs them. Copy relay/ into
serve/ of the relay folder.
Nothing is sent anywhere by this script. Usage: python tests/make_board_session.py [--out DIR] [--relay URL]
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
HARDWARE = ROOT.parent / "Fault_V2_Diamond/fault-v"
RUNNER = ROOT / "packages/fault-sdk/v2_board_run.py"
CONTRACTS = ROOT / "contracts"
BITS = {"fv2-pynq-k4_75": ("v2/fpga/g8_board/out/K4_75/K4_75", ""),
        "fv2-pynq-h2t-k4_62": ("v2/fpga/h2t_board/out/H2T5_K4_62_main/H2T5_K4_62_main", "h2t/")}
HOST = "xilinx@192.168.2.99"

INSTALL = """#!/bin/sh
# Runs ON THE BOARD as root (sudo). Installs the reviewed runner, the approved bitstream(s), one sudo rule and the
# agent key of this session (ADR 0024, 0043). owner_revoke.sh removes all of it.
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
install -d -m 755 -o root -g root /usr/local/share/fv2-board
install -m 644 -o root -g root fv2.bit fv2.hwh /usr/local/share/fv2-board/
if [ -f h2t/fv2.bit ]; then
  install -d -m 755 -o root -g root /usr/local/share/fv2-board/h2t
  install -m 644 -o root -g root h2t/fv2.bit h2t/fv2.hwh /usr/local/share/fv2-board/h2t/
fi
install -m 755 -o root -g root fv2_board_run.py /usr/local/sbin/fv2_board_run.py
printf '%s\\n' 'xilinx ALL=(root) NOPASSWD: /usr/bin/python3 /usr/local/sbin/fv2_board_run.py *' > /tmp/fv2-board.sudoers
visudo -cf /tmp/fv2-board.sudoers
install -m 440 -o root -g root /tmp/fv2-board.sudoers /etc/sudoers.d/fv2-board
rm -f /tmp/fv2-board.sudoers
install -d -m 700 -o xilinx -g xilinx /home/xilinx/.ssh
grep -qxF "$(cat faultv_board.pub)" /home/xilinx/.ssh/authorized_keys 2>/dev/null || cat faultv_board.pub >> /home/xilinx/.ssh/authorized_keys
chown xilinx:xilinx /home/xilinx/.ssh/authorized_keys; chmod 600 /home/xilinx/.ssh/authorized_keys
sha256sum /usr/local/sbin/fv2_board_run.py /usr/local/share/fv2-board/fv2.bit /usr/local/share/fv2-board/fv2.hwh
[ -f /usr/local/share/fv2-board/h2t/fv2.bit ] && sha256sum /usr/local/share/fv2-board/h2t/fv2.bit /usr/local/share/fv2-board/h2t/fv2.hwh
echo "INSTALL OK"
"""

RELAY_INSTALL = """#!/bin/sh
# Runs ON THE BOARD in the owner's root shell (ADR 0044): fetch the runner and the bitstreams, check and install them.
# $1 is the relay. Stops if an earlier session was not removed.
set -eu
cd "$(dirname "$0")"
for old in /usr/local/share/fv2-board /usr/local/sbin/fv2_board_run.py /var/lib/fv2-board; do
  if [ -e "$old" ]; then echo "already there: $old"; exit 1; fi
done
cat > SHA256SUMS <<'END'
SUMS
END
while read -r _ name; do curl -sf -o "$name" "$1/$name"; done < SHA256SUMS
sha256sum -c SHA256SUMS
install -d -m 755 -o root -g root /usr/local/share/fv2-board /usr/local/share/fv2-board/h2t
install -m 644 -o root -g root fv2.bit fv2.hwh /usr/local/share/fv2-board/
for name in fv2.bit fv2.hwh; do
  install -m 644 -o root -g root "h2t-$name" "/usr/local/share/fv2-board/h2t/$name"
done
install -m 755 -o root -g root fv2_board_run.py /usr/local/sbin/fv2_board_run.py
echo "INSTALL OK"
"""


def stage_relay(out, files, url):
    """Write relay/ and return the line for the owner's root shell. It checks the installer before it runs."""
    folder = out / "relay"
    folder.mkdir()
    sums = []
    for name in files:
        if name.endswith((".bit", ".hwh", ".py")):
            plain = name.replace("/", "-")
            data = (out / name).read_bytes()
            (folder / plain).write_bytes(data)
            sums.append(f"{sha(data)}  {plain}")
    script = RELAY_INSTALL.replace("SUMS\nEND", "\n".join(sums) + "\nEND").encode("ascii")
    (folder / "relay_install.sh").write_bytes(script)
    return (f" umask 077; mkdir -p /root/fv2_install && cd /root/fv2_install && curl -sf -O {url}/relay_install.sh && "
            f"echo '{sha(script)}  relay_install.sh' | sha256sum -c --quiet && sh relay_install.sh {url}")


COMMON = """set -eu
cd "$(dirname "$0")"
KH=/mnt/e/Codex/fault-v-ecosystem/tests/v2_board_known_hosts
SOCK="$PWD/.ssh-master"
OPT=(-o "UserKnownHostsFile=$KH" -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o PubkeyAuthentication=no
     -o ControlPath="$SOCK")
login() {   # one password login, reused by every later ssh of this session
  ssh "${OPT[@]}" -O check HOST 2>/dev/null || ssh "${OPT[@]}" -o ControlMaster=yes -o ControlPersist=10h -fN HOST
}
"""

RUN = """#!/bin/bash
# Install (owner types the xilinx password: once to log in, once for sudo).
""" + COMMON + """login
tar cf - $(cat FILES) | ssh "${OPT[@]}" HOST 'rm -rf ~/fv2_install && mkdir ~/fv2_install && tar xf - -C ~/fv2_install'
ssh -t "${OPT[@]}" HOST 'sudo sh ~/fv2_install/board_install.sh; rc=$?; rm -rf ~/fv2_install; exit $rc'
"""

REVOKE = """#!/bin/bash
# Revoke (owner types the xilinx sudo password; the login of owner_run.sh is reused if still open).
# Archives this session's board receipts, then removes the agent key line, the sudo rule, the runner, the bitstream
# copies and the receipt folder.
""" + COMMON + """OUT=ARCHIVE
mkdir -p "$OUT"
login
ssh -t "${OPT[@]}" HOST '
set -e
sudo tar czf /tmp/fv2-board-receipts.tgz -C /var/lib fv2-board && sudo chown xilinx /tmp/fv2-board-receipts.tgz
echo "agent key lines before: $(grep -c faultv-board ~/.ssh/authorized_keys || true)"
sed -i "/faultv-board/d" ~/.ssh/authorized_keys
echo "agent key lines after: $(grep -c faultv-board ~/.ssh/authorized_keys || true)"
sudo rm -f /etc/sudoers.d/fv2-board /usr/local/sbin/fv2_board_run.py
sudo rm -rf /usr/local/share/fv2-board /var/lib/fv2-board /run/fv2-board
ls ~/fv2_run_* ~/fv2_install 2>/dev/null || echo "no agent folders left"
sudo -n -l 2>/dev/null | grep -c fv2_board_run || echo "sudo rule gone"
echo "REVOKE OK"'
scp "${OPT[@]}" -q HOST:/tmp/fv2-board-receipts.tgz "$OUT/" && ssh "${OPT[@]}" HOST 'rm -f /tmp/fv2-board-receipts.tgz'
sha256sum "$OUT/fv2-board-receipts.tgz"
ssh "${OPT[@]}" -O exit HOST 2>/dev/null || true
"""

SESSION = r"""# One owner board session (ADR 0043). Start it from PowerShell in E:\Codex\fault-v-ecosystem:
#   powershell -ExecutionPolicy Bypass -File STAGE\session.ps1
# You type the board's xilinx password when asked: login + sudo at the start, sudo again at the end.
# Everything else runs by itself and stops at the first failure; revoke always runs.
$ErrorActionPreference = 'Continue'   # ssh and git write to stderr; failures are judged by exit codes
$stage = 'STAGE'
$wslStage = 'WSLSTAGE'
Set-Location 'ROOT'
$py = '.tooling/fault-cc-env/Scripts/python.exe'
$dbg = '.tooling/fault-debug-env/Scripts/python.exe'
$hw = '../Fault_V2_Diamond/fault-v'
$spec = 'C:/Users/anton/.codex/codex-remote-attachments/01a23afa-ff95-7a93-805d-af736ba3cc3a/D8CCF077-C251-400C-80DC-34CD29200429/2-Fault-V_Ecosystem_Codex_Development_Spec.md'
$log = Join-Path $stage 'session.log'
function Step($name, [scriptblock]$body, [switch]$Interactive) {
    $line = "== $(Get-Date -Format o) $name"
    Write-Host $line
    Add-Content -Path $log -Value $line
    if ($Interactive) {
        & $body                       # password prompts go straight to this window, never through a pipe
    } else {
        & $body 2>&1 | ForEach-Object { "$_" } | ForEach-Object { Write-Host $_; Add-Content -Path $log -Value $_ }
    }
    if ($LASTEXITCODE) { throw "$name failed ($LASTEXITCODE)" }
    Add-Content -Path $log -Value "== $name OK"
}
Step 'session key' { wsl -d Ubuntu-D -- bash -c "set -eu; test ! -e ~/.ssh/faultv_board && test ! -e ~/.ssh/faultv_board.pub; ssh-keygen -q -t ed25519 -N '' -C faultv-board-SESSION -f ~/.ssh/faultv_board; cp ~/.ssh/faultv_board.pub '$wslStage/faultv_board.pub'; cd '$wslStage'; sed -i '/  faultv_board.pub$/d' SHA256SUMS; sha256sum faultv_board.pub >> SHA256SUMS; sha256sum -c SHA256SUMS" }
try {
    Write-Host "`n>>> 請輸入板子 xilinx 的密碼（登入一次、sudo 一次）`n"
    Step 'install' -Interactive { wsl -d Ubuntu-D -- bash "$wslStage/owner_run.sh" }
    H2T_STEP
    Step 'REL01 k4_75 (clean checkout, release profile with --board)' {
        $clean = ".tooling/release-$(git rev-parse --short HEAD)-board-SESSION"
        git worktree add --detach $clean HEAD
        & $dbg -B tests/run_release_profile.py --checkout $clean --hardware $hw --vivado D:/Xilinx/Vivado/2022.2/bin --compiler-python $py --spec $spec --board
    }
}
finally {
    Write-Host "`n>>> 收尾：請再輸入一次板子 xilinx 的 sudo 密碼（撤除權限）`n"
    Step 'revoke' -Interactive { wsl -d Ubuntu-D -- bash "$wslStage/owner_revoke.sh" }
    Step 'delete session key' { wsl -d Ubuntu-D -- bash -c "rm -- ~/.ssh/faultv_board ~/.ssh/faultv_board.pub" }
}
Write-Host "Session finished"
Add-Content -Path $log -Value "Session finished"
"""

H2T_STEP = """Step 'fv2-pynq-h2t-k4_62 board cases (SDK, NN, OS, OS-seq, INT04, O02)' { & $py -B tests/run_v2_board.py --target fv2-pynq-h2t-k4_62 }"""


def sha(data):
    return sha256(data).hexdigest()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cli.add_argument("--out", type=Path, default=ROOT / ".tooling" / f"board-session-{stamp}")
    cli.add_argument("--relay", metavar="URL", help="also stage a session through the owner's root shell")
    args = cli.parse_args()
    spec = importlib.util.spec_from_file_location("release_check_stage", ROOT / "packages/fault-lab/release_check.py")
    release_check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release_check)
    runner = RUNNER.read_bytes()
    if sha(runner) not in release_check.REVIEWED_RUNNERS:
        raise SystemExit("refused: the runner is not a reviewed revision")
    targets = ["fv2-pynq-k4_75"] + (["fv2-pynq-h2t-k4_62"] if b"fv2-pynq-h2t-k4_62" in runner else [])
    out = args.out
    out.mkdir(parents=True)
    (out / "fv2_board_run.py").write_bytes(runner)
    files = ["fv2_board_run.py", "board_install.sh", "faultv_board.pub", "SHA256SUMS"]
    for target in targets:
        manifest = json.loads((CONTRACTS / f"{target}.target.json").read_text(encoding="utf-8"))
        stem, sub = BITS[target]
        for ext, key in ((".bit", "bitstream"), (".hwh", "hwh")):
            data = (HARDWARE / (stem + ext)).read_bytes()
            if sha(data) != manifest["board"][key]["sha256"]:
                raise SystemExit(f"refused: {target} {ext} differs from its locked manifest")
            (out / sub).mkdir(exist_ok=True)
            (out / sub / f"fv2{ext}").write_bytes(data)
            files.append(f"{sub}fv2{ext}")
    linux = "/mnt/" + out.resolve().as_posix()[0].lower() + out.resolve().as_posix()[2:]
    (out / "board_install.sh").write_text(INSTALL, encoding="ascii", newline="\n")
    (out / "owner_run.sh").write_text(RUN.replace("HOST", HOST), encoding="ascii", newline="\n")
    archive = f"/mnt/e/Codex/board-archive-{stamp}"
    (out / "owner_revoke.sh").write_text(REVOKE.replace("HOST", HOST).replace("ARCHIVE", archive),
                                         encoding="ascii", newline="\n")
    (out / "FILES").write_text(" ".join(files) + "\n", encoding="ascii", newline="\n")
    sums = [f"{sha((out / name).read_bytes())}  {name}" for name in files
            if name not in ("faultv_board.pub", "SHA256SUMS")]
    (out / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="ascii", newline="\n")
    session = (SESSION.replace("WSLSTAGE", linux).replace("STAGE", str(out.resolve())).replace("ROOT", str(ROOT))
               .replace("SESSION", stamp)
               .replace("H2T_STEP", H2T_STEP if "fv2-pynq-h2t-k4_62" in targets
                        else "Write-Host 'fv2-pynq-h2t-k4_62 skipped: the reviewed runner does not support it yet'"))
    (out / "session.ps1").write_text(session, encoding="utf-8-sig", newline="\r\n")
    print(json.dumps({"stage": str(out), "targets": targets, "files": files, "archive": archive}, indent=1))
    if args.relay:
        print(stage_relay(out, files, args.relay.rstrip("/")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
