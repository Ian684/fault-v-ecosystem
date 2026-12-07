#!/usr/bin/env bash
# Run from the repository in WSL Ubuntu-D. The host key file is the existing Windows known_hosts.
set -euo pipefail

if [[ $# -ne 3 ]]; then
    echo "Usage: $0 BUNDLE_DIR RECEIPT_DIR PINNED_KNOWN_HOSTS" >&2
    exit 2
fi
bundle=$1
output=$2
known_hosts=$3
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
host=xilinx@192.168.2.99
python3 -B "$repo/packages/fault-sdk/k4_board_smoke.py" "$bundle" unused --check-only
test -r "$known_hosts"
mkdir -- "$output"
socket_dir=$(mktemp -d /tmp/fault-v-ssh.XXXXXX)
socket=$socket_dir/master
options=(-o "UserKnownHostsFile=$known_hosts" -o StrictHostKeyChecking=yes
         -o ConnectTimeout=12 -o ServerAliveInterval=15 -o ControlPath="$socket")
cleanup() {
    if [[ -S "$socket" ]]; then
        ssh "${options[@]}" -O exit "$host" >/dev/null 2>&1 || true
    fi
    rmdir -- "$socket_dir" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# A board session must already have noninteractive authentication.
ssh "${options[@]}" -o BatchMode=yes -o ControlMaster=yes -fN "$host"
reuse=("${options[@]}" -o BatchMode=yes)
ssh "${reuse[@]}" -O check "$host"
remote="/home/xilinx/faultv_mux_$(date -u +%Y%m%dT%H%M%SZ)_${socket_dir##*.}"
ssh "${reuse[@]}" "$host" "mkdir -m 700 $remote"
files=(fv2.bit fv2.hwh sdk.hex manifest.json k4_board_smoke.py)
if [[ -f "$bundle/stream.bin" ]]; then files+=(stream.bin); fi
tar -C "$bundle" -cf - "${files[@]}" | ssh "${reuse[@]}" "$host" "tar -m -xf - -C $remote"

set +e
ssh "${reuse[@]}" "$host" "cd $remote && sudo -n python3 k4_board_smoke.py . physical.jsonl --program"
test_status=$?
set -e
if ssh "${reuse[@]}" "$host" "test -r $remote/physical.jsonl"; then
    ssh "${reuse[@]}" "$host" "cat $remote/physical.jsonl" > "$output/physical.jsonl"
fi
exit "$test_status"
