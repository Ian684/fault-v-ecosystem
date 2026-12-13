#!/bin/bash
# Run from Windows PowerShell:
#   wsl -d Ubuntu-D -- bash /mnt/e/Codex/fault-v-ecosystem/.tooling/board-install-20261213/owner_run.sh
# You type the board's xilinx password when asked (copy, login, then sudo).
set -eu
cd "$(dirname "$0")"
KH=/mnt/e/Codex/fault-v-ecosystem/tests/v2_board_known_hosts
OPT=(-o "UserKnownHostsFile=$KH" -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o PubkeyAuthentication=no)
tar cf - fv2_board_run.py fv2.bit fv2.hwh faultv_board.pub board_install.sh SHA256SUMS |
  ssh "${OPT[@]}" xilinx@192.168.2.99 'rm -rf ~/fv2_install && mkdir ~/fv2_install && tar xf - -C ~/fv2_install'
ssh -t "${OPT[@]}" xilinx@192.168.2.99 'sudo sh ~/fv2_install/board_install.sh; rc=$?; rm -rf ~/fv2_install; exit $rc'
