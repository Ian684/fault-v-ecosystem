set -e
K="-i /home/anton/.ssh/faultv_board -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -o UserKnownHostsFile=/mnt/e/Codex/fault-v-ecosystem/tests/v2_board_known_hosts -o StrictHostKeyChecking=yes"
H=xilinx@192.168.2.99
OUT=/mnt/e/Codex/board-archive-20261211
ssh $K $H 'cd /var/lib/fv2-board && tar czf - .' < /dev/null > $OUT/var-lib-fv2-board-receipts.tar.gz
tar tzf $OUT/var-lib-fv2-board-receipts.tar.gz | wc -l
ssh $K $H 'cd ~ && rm -rf -- fault_v_demo_* faultv_*_20261207* fv2_g8 jupyter_notebooks/fault_v_custom_* jupyter_notebooks/fault_v_extension_* jupyter_notebooks/fault_v_network_* fv2-install fv2_run_* && echo DELETED; ls -d fault_v_demo_* faultv_* fv2* jupyter_notebooks/fault_v_* 2>/dev/null | wc -l; ls ~; ls jupyter_notebooks | head -50; df -h / | tail -1' < /dev/null
