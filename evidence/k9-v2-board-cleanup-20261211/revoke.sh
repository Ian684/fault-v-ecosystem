K="-i /home/anton/.ssh/faultv_board -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -o UserKnownHostsFile=/mnt/e/Codex/fault-v-ecosystem/tests/v2_board_known_hosts -o StrictHostKeyChecking=yes"
H=xilinx@192.168.2.99
ssh $K $H 'sed -i "/ faultv-board$/d" ~/.ssh/authorized_keys; grep -c faultv-board ~/.ssh/authorized_keys; wc -l < ~/.ssh/authorized_keys' < /dev/null
echo "--- login after removal:"
ssh $K $H true < /dev/null 2>&1; echo "ssh exit $?"
rm -f /home/anton/.ssh/faultv_board /home/anton/.ssh/faultv_board.pub
ls /home/anton/.ssh/faultv_board* 2>&1
