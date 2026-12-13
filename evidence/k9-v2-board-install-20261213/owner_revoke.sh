#!/bin/bash
# Run from Windows PowerShell:
#   wsl -d Ubuntu-D -- bash /mnt/e/Codex/fault-v-ecosystem/.tooling/board-install-20261213/owner_revoke.sh
# Archives the board receipts of this session, then removes the agent key line, the sudo rule, the runner, the
# bitstream copy and the receipt folder. You type the xilinx password (login, then sudo).
set -eu
KH=/mnt/e/Codex/fault-v-ecosystem/tests/v2_board_known_hosts
OPT=(-o "UserKnownHostsFile=$KH" -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o PubkeyAuthentication=no)
OUT=/mnt/e/Codex/board-archive-20261213
mkdir -p "$OUT"
ssh -t "${OPT[@]}" xilinx@192.168.2.99 '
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
scp "${OPT[@]}" -q xilinx@192.168.2.99:/tmp/fv2-board-receipts.tgz "$OUT/" && ssh "${OPT[@]}" xilinx@192.168.2.99 'rm -f /tmp/fv2-board-receipts.tgz'
sha256sum "$OUT/fv2-board-receipts.tgz"
