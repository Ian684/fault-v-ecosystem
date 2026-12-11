# 2.0 board session cleanup, 2026-12-11 (ADR 0024 step 4)

Session access removed after the last board run (k8-v2-board-controls-20261211T013253Z-c65a8ccb).

- Agent key: the `faultv-board` line was removed from /home/xilinx/.ssh/authorized_keys; a key login was then refused (Permission denied, ssh exit 255). The local key pair (WSL /home/anton/.ssh/faultv_board) was deleted.
- Remote folders: ~/fv2-install and all 17 ~/fv2_run_* were deleted. No upload folder remains.
- Root items: the owner removed /etc/sudoers.d/fv2-board, /usr/local/sbin/fv2_board_run.py, /usr/local/share/fv2-board and /var/lib/fv2-board, and checked with visudo -c. The agent cannot read this back (owner confirmation only).
- Board data also removed at the owner's request: the old fault_v_demo_*, faultv_*_20261207*, fv2_g8 and five jupyter_notebooks/fault_v_* folders. Before deletion all 1169 files were archived to E:/Codex/board-archive-20261211 and verified by hash, together with the /var/lib/fv2-board receipts. The archive is outside the repository; its hashes are below.

Archive hashes:
- board-home-BC.tar.gz: 14f2ac61b7e89db9003caa7edb3dfc97bf70cda0457ab0f0644c45d92071d4b9
- board-files.sha256: 631e77db37bb9e4ded55e13acaf24e363b0ec2951cc0de40c946ae1ebfb065d4
- var-lib-fv2-board-receipts.tar.gz: 547950c91a6dcf7944c9a40f927dde6f41852a85778d969f35d2adf7926b5821
