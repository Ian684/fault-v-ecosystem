#!/bin/sh
# Runs ON THE BOARD as root (sudo). Installs the reviewed runner, the K4_75 bitstream, one sudo rule and the agent key.
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
install -d -m 755 -o root -g root /usr/local/share/fv2-board
install -m 644 -o root -g root fv2.bit fv2.hwh /usr/local/share/fv2-board/
install -m 755 -o root -g root fv2_board_run.py /usr/local/sbin/fv2_board_run.py
printf '%s\n' 'xilinx ALL=(root) NOPASSWD: /usr/bin/python3 /usr/local/sbin/fv2_board_run.py *' > /tmp/fv2-board.sudoers
visudo -cf /tmp/fv2-board.sudoers
install -m 440 -o root -g root /tmp/fv2-board.sudoers /etc/sudoers.d/fv2-board
rm -f /tmp/fv2-board.sudoers
install -d -m 700 -o xilinx -g xilinx /home/xilinx/.ssh
grep -qxF "$(cat faultv_board.pub)" /home/xilinx/.ssh/authorized_keys 2>/dev/null || cat faultv_board.pub >> /home/xilinx/.ssh/authorized_keys
chown xilinx:xilinx /home/xilinx/.ssh/authorized_keys; chmod 600 /home/xilinx/.ssh/authorized_keys
sha256sum /usr/local/sbin/fv2_board_run.py /usr/local/share/fv2-board/fv2.bit /usr/local/share/fv2-board/fv2.hwh
echo "INSTALL OK"
