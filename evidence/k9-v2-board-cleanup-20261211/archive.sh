set -e
K="-i /home/anton/.ssh/faultv_board -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -o UserKnownHostsFile=/mnt/e/Codex/fault-v-ecosystem/tests/v2_board_known_hosts -o StrictHostKeyChecking=yes"
H=xilinx@192.168.2.99
OUT=/mnt/e/Codex/board-archive-20261211
SEL='fault_v_demo_* faultv_*_20261207* fv2_g8 jupyter_notebooks/fault_v_custom_* jupyter_notebooks/fault_v_extension_* jupyter_notebooks/fault_v_network_*'
ssh $K $H "cd ~ && find $SEL -type f -exec sha256sum {} +" < /dev/null > $OUT/board-files.sha256
ssh $K $H "cd ~ && tar czf - $SEL" < /dev/null > $OUT/board-home-BC.tar.gz
mkdir -p $OUT/extract && tar xzf $OUT/board-home-BC.tar.gz -C $OUT/extract
cd $OUT/extract && sha256sum -c --quiet ../board-files.sha256 && echo VERIFIED $(wc -l < ../board-files.sha256) files
