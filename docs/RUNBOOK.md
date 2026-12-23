# Local reproducibility runbook

## Board session through the owner's root Jupyter shell (ADR 0044)

Used on 2026-12-19 instead of the SSH key and sudo rule. The owner signs in to the board's Jupyter
(http://192.168.2.99:9090) and opens a terminal (root on this image).

1. Host: `FV_BOARD_RELAY_DIR=<scratch>/relay python -B tests/board_relay.py --host 192.168.2.1 --port 48232`
   (writes a random `key` and serves `agent.py`). `python -B tests/make_board_session.py --out <stage> --relay
   http://192.168.2.1:48232` stages the runner, both bitstreams, the HWH files and `relay_install.sh`; copy
   `<stage>/relay/*` into `<relay>/serve`. Take a new `<relay>` folder for each session: a used one still holds its old
   jobs, and the board refuses them under the new key.
2. Board root shell: type the line that `make_board_session.py --relay` printed. It checks the installer's hash, downloads
   the files, checks each one, refuses if an earlier session was not removed, and installs the runner to `/usr/local/sbin/fv2_board_run.py` and the bitstreams to
   `/usr/local/share/fv2-board/` and `/usr/local/share/fv2-board/h2t/`, then start the agent with the line that
   `python -B tests/board_relay.py --bootstrap` prints (same `FV_BOARD_RELAY` and `FV_BOARD_RELAY_DIR`). The line
   checks `agent.py` against the host's hash before running it, writes the key to a 0600 file that the agent deletes
   after reading (the key is no longer on the agent's command line), and starts with a space so bash does not keep it
   in the history. Since 2026-12-22 the agent takes `RELAY KEY_FILE [FIRST_JOB]`.
3. Host, with `FV_BOARD_RELAY=http://192.168.2.1:48232` and `FV_BOARD_RELAY_DIR` set:
   `tests/run_v2_board.py --target fv2-pynq-h2t-k4_62`, then the REL01 profile with `--board`.
   Start the relay with both `FV_BOARD_RELAY` and `FV_BOARD_RELAY_DIR` set (without `FV_BOARD_RELAY` the folder is
   not read). If the agent stops with exit 3 ("result delivery failed for job N"), job N ran but its result was not
   stored: check what it did before going on, then restart the agent with the line from
   `tests/board_relay.py --bootstrap --first N+1` (the key file is gone after the first start).
   `tests/board_relay_retry_check.py retry|give-up --out <folder>` checks this path on the board.
   To run an own network, `tests/run_flow_board.py FOLDER` takes a folder of `fv v2 check`; or start FaultStudio with the same
   two variables and press the board button on `flow.html` (ADR 0061).
4. Revoke: archive `/var/lib/fv2-board` (tar, `curl -T` to the relay), remove the runner, `/usr/local/share/fv2-board`,
   `/var/lib/fv2-board`, `/run/fv2-board` and the install folder, send the `__exit__` job, stop the relay and delete
   its key.

## One-step board session for both 2.0 targets (ADR 0043)

`tests/make_board_session.py` stages everything for the procedure below in a fresh `.tooling/board-session-<UTC>`
folder:

- the reviewed runner;
- the K4_75 and H2T bitstreams, checked against their locks;
- install and revoke scripts that share one SSH login;
- `session.ps1`.

Run it from PowerShell:

```powershell
& .tooling/fault-cc-env/Scripts/python.exe -B tests/make_board_session.py
powershell -ExecutionPolicy Bypass -File <stage>\session.ps1
```

The owner types the xilinx password three times: to log in, for sudo at install, and for sudo at revoke. The session
runs these steps in order and stops at the first failure:

1. Creates the session key.
2. Installs the runner, bitstreams and key.
3. Runs the `fv2-pynq-h2t-k4_62` cases (`tests/run_v2_board.py --target fv2-pynq-h2t-k4_62`). The script skips
   them if the reviewed runner does not yet support that target.
4. Runs the REL01 release profile with `--board` from a clean checkout.

Revoke and key deletion run in `finally`, so they run even after a failure. Check the session against the receipts
afterwards as described below.

## REL01 owner procedure for a fresh 2.0 board run

Without `--board` the seven steps only read archived board records. The release step accepts open rows and
unanswered owner inputs, but stops on bad, stale or missing evidence. `--board` runs the board last. Test offline with the FaultCC interpreter using
`python -B tests/dry_release_board.py` and `python -B tests/run_v2_board_reaudit.py`.

1. Use the local main checkout at the release commit. Check that Ubuntu-D has the complete host environment
   (NumPy, ONNX, host GCC, RISC-V tools), Vivado is available on Windows and the hardware audit data are
   present. The profile stops if a unit test ran on neither host (ADR 0055). Use an unused checkout name.

```powershell
$spec = 'C:/Users/anton/.codex/codex-remote-attachments/01a23afa-ff95-7a93-805d-af736ba3cc3a/D8CCF077-C251-400C-80DC-34CD29200429/2-Fault-V_Ecosystem_Codex_Development_Spec.md'
$clean = ".tooling/release-$(git rev-parse --short HEAD)-board"
git worktree add --detach $clean HEAD
```

2. Owner only, with the approved PYNQ-Z2 connected. Stage copies of `owner_run.sh`, `owner_revoke.sh`,
   `board_install.sh` and `SHA256SUMS` from `evidence/k9-v2-board-install-20261213/` in a fresh private
   directory in Ubuntu-D. Place the approved K4_75 `fv2.bit`, `fv2.hwh` and
   `packages/fault-sdk/v2_board_run.py` (named **fv2_board_run.py** in staging) there. Keep the archive intact.
   The old key was revoked. As WSL user anton, in staging, use a fresh session key. Stop if the key path
   is occupied. Leave the dedicated key passphrase empty for BatchMode. Change the copied revoke script's
   archive destination to a new directory so the December 13 archive survives.

```bash
set -eu
test ! -e ~/.ssh/faultv_board && test ! -e ~/.ssh/faultv_board.pub || exit 1
ssh-keygen -t ed25519 -C faultv-board-rel01 -f ~/.ssh/faultv_board
cp ~/.ssh/faultv_board.pub faultv_board.pub
sed -i '/  faultv_board.pub$/d' SHA256SUMS
sha256sum faultv_board.pub >> SHA256SUMS
sha256sum -c SHA256SUMS
sed -i "s|^OUT=.*|OUT=/mnt/e/Codex/board-archive-rel01-$(date -u +%Y%m%dT%H%M%SZ)|" owner_revoke.sh
bash owner_run.sh
```

3. Only the owner answers login and sudo prompts during installation and revocation. Check `INSTALL OK`
   and runner SHA-256 `548b17b70643ea423533a4afa8bc9bce64eac1467be9089ea570071d6946d52b` (ADR 0043; owner-approved target-aware revision of `0bb81f54…`).
   In PowerShell run the profile once. The automated step uses pinned SSH, BatchMode and noninteractive sudo.

```powershell
& .tooling/fault-debug-env/Scripts/python.exe -B tests/run_release_profile.py --checkout $clean --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin --compiler-python .tooling/fault-cc-env/Scripts/python.exe --spec $spec --board
```

4. Even after failure, revoke from the same Ubuntu-D staging directory with `bash owner_revoke.sh`.
   Check the archive hash, zero agent key lines, no upload folders and removal of the rule, runner,
   bitstream and receipt directories. If installation stopped before the receipt directory existed, the
   archive step may fail. The owner must still verify removal of all session files and access.
   Delete only this session's local key pair with `rm -- ~/.ssh/faultv_board ~/.ssh/faultv_board.pub`.
   Preserve failures and inspect both worktrees before retiring the checkout.

The profile copies both child evidence directories back to the source checkout. Match `board` and
`board_reaudit` run IDs and receipt SHA-256 values to those files. Check all 17 cases including `os_seq`
and both boots. Repeat offline with `python -B tests/run_v2_board_reaudit.py --extra-run <board-run-id>`
using the FaultCC environment. Repeat the flag for more full runs. Pinned records are always checked.

Use a local checkout of the ecosystem and a sibling hardware checkout. The hardware repository is an input. Commands below write build and experiment output into the ecosystem. Windows uses the existing WSL `Ubuntu-D` adapter for GNU RISC-V and Verilator; `FAULT_V_WSL` names another distribution for the `fv` and SDK builds. An installed Vivado `bin` path can run supported XSim jobs. [Toolchain versions](baseline/TOOLCHAIN.md)

```powershell
$hw = '../Fault_V2_Diamond/fault-v'
$vivado = 'D:/Xilinx/Vivado/2022.2/bin'
python -B fv.py doctor --json
python -B fv.py contract verify --hardware $hw
python -B tests/run_unit_tests.py
python -I -B tests/test_g10b_board_audit.py
python -B tests/run_sdk_smoke.py --help
python -B tests/run_scenario_a.py --help
python -B tests/run_scenario_b_gpio.py --help
python -B tests/run_os_v1.py --help
```

The second test command runs the eight G10b rehearsal tests that the suite skips, because they need an isolated interpreter (one minute).

Open `packages/fault-studio/dist/showcase.html` or `packages/fault-studio/dist/index.html` directly for offline playback. Set up the pinned FaultDebug dependencies for the loopback waveform service. Supply a separate interpreter with the pinned FaultCC requirements for the model panel. The service and browser checks use localhost. [FaultStudio instructions](../packages/fault-studio/README.md)

Use the listed package entry points, then read the matching stage evidence if an operation fails.

| Package | Entry point and scope |
| --- | --- |
| FaultSim | `python -B fv.py sim --help` for run, trace and replay |
| FaultSDK | `python -B fv.py firmware --help` for build, package and inspection |
| FaultNN | `python -B fv.py nn --help` for kernel selection |
| FaultCC | `python -B fv.py cc --help` for ONNX inspection, lowering, export, v1 SDK deployment and artifact verification |
| FaultOS | `python -B fv.py os --help` for status, task and memory views of a receipt |
| FaultDebug | `python -B fv.py debug --help` for scripts, trace differences, waveforms and profiling |
| FaultLab | `python -B fv.py lab --help` for comparisons, PPA, design exploration and release checks |
| FaultStudio | `python -B packages/fault-studio/serve.py --help` for loopback service options |

For a release audit, use the original ecosystem specification attachment as `--spec`. The checked-in specification lock verifies its bytes. The release check returns a nonzero exit while any release gate remains open.

```powershell
python -B tests/audit_ledger.py --spec $spec
python -B fv.py lab release-check --target fv1-asic-core --spec $spec
```

A board run follows a separate approved hardware handoff. The archived G8 verification reads local frozen data and outputs. [Board handoff](coordination/BOARD_HANDOFF.md)

To reproduce the v1 full-model build from a canonical ONNX graph and its pinned raw INT8 tune window, activate the FaultCC Python environment and run:

```powershell
python -B fv.py cc compile $onnx --input $window --mode full --target fv1-asic-core --out .tooling/cc-deploy
python -B fv.py cc explain .tooling/cc-deploy/firmware.fvp --target fv1-asic-core
```

The output directory must be new. Use the K3 evidence to identify the graph, window and toolchain. The second command checks the deployment and companion files against their saved manifest. [K3 evidence](acceptance/K3_REPORT.md)

Run Scenario A with the FaultDebug Python environment that provides pinned `pyvcd`. The integration verifies the captured waveform after the RTL boots.

To regenerate the bounded G3 reachability witnesses on Windows, supply the local WSL checkout that contains the pinned riscv-formal commit and use WSL Yosys. The runner stages the committed harness in the ecosystem and saves fresh SAT logs and VCDs by probe.

```powershell
python -B tests/run_rvfi_reach.py --hardware $hw --riscv-formal /home/anton/fv2_tools/riscv-formal
```

## Random tests

Run these after a change in `packages/fault-cc` or `packages/fault-sim`. All compare with independent references, put known faults into the code and fail unless each one is noticed. Each run writes a receipt with its seed. They take one to two minutes inside WSL; the second needs the pinned Spike in `.tooling/spike-build-lf`. The third runs compiled 2.0 models and is also the check to run when `v2_bound` is replaced. The fourth tests the prover behind `fv v2 prove`: this line is the one-minute trial without a receipt, and without its options it checks 40 networks, the 12 recorded images, planted faults and changed bits in about four minutes. The fifth compares the clock of FaultSim with the pinned v1 RTL, cycle by cycle; with `--networks` it runs the four networks of the engine backend instead (two minutes). The last one repeats every archived v1 RTL log and needs no RTL tool. [ADR 0049](adr/0049-random-tests-and-package-scan.md), [ADR 0050](adr/0050-gate-tests-and-sequencer-model.md), [ADR 0051](adr/0051-proof-for-every-input.md), [ADR 0054](adr/0054-engine-backend-and-clocked-faultsim.md)

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_compiler.py --seed 1
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_simulator.py --seed 1
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_v2_bound.py --seed 1
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_prove_v2.py --trial --models 5 --flips 2 --records "pu3_flat*"
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_v1_timed.py
python -X utf8 -B tests/audit_v1_timed.py
```

A change of `fault_v_job.h`, of the scheduler or of the FaultOS example changes the FaultOS application. Run it on the RTL again, and write the new run ID into `OS_RTL` of `tests/run_release_profile.py`, or the release profile stops there ([ADR 0055](adr/0055-release-flow-clean-checkout.md)).

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_v1_timed.py --faultos
```

## After a change of a gate

`tests/mutate_refusals.py` takes each condition out of a checking module in turn, without changing the file, and fails unless a unit test notices every one. Run the line of the module that changed (at most 40 s; `native.py`, `native_onnx.py` and `studio/compiler.py` take one to three minutes). Tests are given by module name, not by path. Every process has a memory limit (`--memory`, 1.5 GiB) and a time limit, because a changed program may never stop. `release_check.py` needs both systems: Windows accounts usually may not create the links that one test needs, and Linux does not read `\` as a path separator, so each system names the condition that only the other can test.

```powershell
python -B tests/mutate_refusals.py packages/fault-lab/release_check.py test_release_refusals test_release_check test_h2_identity test_board_attestation
python -B tests/mutate_refusals.py packages/fault-lab/board_attestation.py test_board_attestation test_release_refusals
python -B tests/mutate_refusals.py packages/fault-lab/evidence_index.py test_evidence_index test_evidence_v2_linkage
python -B tests/mutate_refusals.py packages/fault-lab/run_schema.py test_evidence_index
```

The same tool keeps the simulator, the debugger, the firmware checks, the compiler's readers and FaultStudio's build checks covered. A line that names a number leaves that many conditions unnoticed; each of them was read and only repeats another check or skips needless work.

```powershell
python -B tests/mutate_refusals.py packages/fault-sdk/firmware.py test_firmware_refusals
python -B tests/mutate_refusals.py packages/fault-sdk/uart_boot.py test_uart_boot
python -B tests/mutate_refusals.py packages/fault-nn/kernel_plan.py test_nn_plan
python -B tests/mutate_refusals.py packages/fault-cc/lower_v2.py test_lower_v2
python -B tests/mutate_refusals.py packages/fault-debug/session.py test_debug_session test_sim_state
python -B tests/mutate_refusals.py packages/fault-debug/board_profile.py test_board_profile
python -B tests/mutate_refusals.py packages/fault-debug/profiler.py test_debug_offline
python -B tests/mutate_refusals.py packages/fault-debug/trace.py test_debug_offline
python -B tests/mutate_refusals.py packages/fault-debug/waveform.py test_debug_offline
python -B tests/mutate_refusals.py packages/fault-sim/bus.py test_sim_bus test_sim_state
python -B tests/mutate_refusals.py packages/fault-sim/custom.py test_custom
python -B tests/mutate_refusals.py packages/fault-sim/core.py test_isa_replay test_sim_state test_h2t_sim test_h2t_rules test_v2_sim test_firmware_refusals   # 5
python -B tests/mutate_refusals.py packages/fault-sim/soc.py test_sim_bus test_soc_dma test_sim_state
python -B tests/mutate_refusals.py packages/fault-sim/soc_v2.py test_v2_sim test_sim_bus
python -B tests/mutate_refusals.py packages/fault-sim/seq_v2.py test_seq_v2
python -B tests/mutate_refusals.py packages/fault-sim/h2t.py test_h2t_rules test_h2t_sim test_h2t_interrupt_sources   # 1
python -B tests/mutate_refusals.py packages/fault-sim/v1_cycles.py test_o01_cycles
python -B tests/mutate_refusals.py packages/fault-sim/v1_timed.py test_v1_timed   # 1
python -B tests/mutate_refusals.py packages/fault-cc/importer.py test_cc_import   # 12
python -B tests/mutate_refusals.py packages/fault-cc/lower_c.py test_cc_import   # 7
python -B tests/mutate_refusals.py packages/fault-cc/native.py test_cc_import test_o06 test_cc_engine   # 4
python -B tests/mutate_refusals.py packages/fault-cc/native_onnx.py test_cc_import test_cc_depthwise   # 8
python -B tests/mutate_refusals.py packages/fault-cc/deploy.py test_cc_engine   # 6
python -B tests/mutate_refusals.py packages/fault-studio/compiler.py test_studio_builds test_studio_jobs   # 7
python -B tests/mutate_refusals.py packages/fault-lab/archive_source.py test_archive_source   # 1
python -B tests/mutate_refusals.py tests/layout_compare.py test_layout_compare   # 1
python -B tests/mutate_refusals.py tests/lab04_board/host.py test_lab04_board   # 7
python -B tests/mutate_refusals.py tests/audit_lab04_board.py test_lab04_board   # 8
python -B tests/mutate_refusals.py tests/check_lab04_audit.py test_check_lab04_audit   # 17, most in main()
```

## LAB04 and INT05

LAB04 ran on 2026-12-23; the results are in the [LAB04 report](acceptance/LAB04_REPORT.md). It needed the owner's approval of exactly `contracts/lab04_registration.json` first ([ADR 0052](adr/0052-lab04-registration.md)). The run then takes about 1.5 hours inside WSL and needs no board. After a crash the same command goes on with the missing simulations.

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_lab04_registered.py --run
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_lab04_registered.py --verify evidence/$runId
```

The other baselines and the board ([ADR 0057](adr/0057-lab04-own-cores-and-board.md)): `contracts/lab04_extension.json` adds B0, B1 and B2 in simulation and all six baselines on the PYNQ-Z2. It needs the finished LAB04 run. Rehearse the whole chain first; that uses a few hops of the tune fold and no board. The simulations then take about an hour, the four bitstreams about 40 minutes with 3 GB of memory.

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/rehearse_lab04_board.py
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_lab04_own.py --run --jobs 7
python -B tests/run_lab04_bitstreams.py --vivado D:/Xilinx/Vivado/2022.2/bin
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/make_lab04_board_bundle.py --simulated evidence/$ownRun --bitstreams evidence/$buildRun $bundle
```

Board session, only with the owner's approval: copy the bundle into the `serve` folder of `tests/board_relay.py` and start that server; it only moves files here. In the owner's root terminal in Jupyter:

```bash
mkdir /root/lab04 && cd /root/lab04 && curl -sfO http://192.168.2.1:48232/SHA256SUMS && sha256sum SHA256SUMS   # compare with the host
for f in $(awk '{print $2}' SHA256SUMS); do curl -sfO http://192.168.2.1:48232/$f; done; sha256sum -c SHA256SUMS
nohup python3 host.py out > host.log 2>&1 &              # about 25 minutes; host.log gets one line for each baseline
tar czf lab04-out.tgz out host.log && sha256sum lab04-out.tgz && curl -T lab04-out.tgz http://192.168.2.1:48232/
rm -r /root/lab04                                        # after the host has the archive with the same hash
```

Stop the server, unpack the archive and audit it:

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/audit_lab04_board.py --receipts $out --bundle $bundle --approval $words
```

Repeat the audit that the hardware session made with its own program (about a minute):

```powershell
python -B tests/check_lab04_audit.py --python ../Fault_V2_Diamond/venv/Scripts/python.exe 2994b77:v2/evidence/runs/lab04_audit_20261223T082531Z_f8c20b 9be030d:v2/evidence/runs/lab04_board_audit_20261223T085040Z_5a465c
```

INT05: the H2C chip is final. Two scripts check it, each in under a minute; the names of the receipts are at the top of each file. After a change of `tests/layout_compare.py`, of the receipts or of the frozen archive, run both. The second one needs about 6 GB of memory for a short time.

```powershell
python -B tests/audit_h2c_signoff.py     # the core so3, ADR 0053
python -B tests/audit_h2c_wrapper.py     # the final chip: receipts, own LVS, own layout comparison, ADR 0056
```

## Last release steps

The order is fixed by ADR 0047. The attestation covers the board runs cited when it is signed, so it comes after the last board session.

1. Prepare the form. It lists every board run behind the ledger, with its date, content and recorded consent, and leaves every answer empty. Show the owner the whole list.

```powershell
python -B tests/make_board_attestation.py --spec $spec draft --out .tooling/attestation
```

2. The owner answers the questions, writes one sentence and saves the board's device record as a file. Copy the answers literally into `answers.json`, with the channel they came through. Never supply an answer.
3. Record it. The tool uses the owner's approval of the format, `owner-approval-20261222-attestation-format`, and refuses a format that the approval does not cover.

```powershell
python -B tests/make_board_attestation.py --spec $spec record --folder .tooling/attestation --device-file $device
```

4. When `release-check` returns `RELEASE_CANDIDATE`, build the final package with `tests/run_local_release_snapshot.py --expect RELEASE_CANDIDATE`.

Rehearse steps 1 to 4 on a throwaway clone of HEAD at any time (about 35 s, inside WSL; the result is a test, not evidence):

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/rehearse_release.py --spec $wslSpec
```

`python -B tests/rehearse_board_relay.py` rehearses a whole relay session with WSL in the board's place (about 90 s). It does not replace a board check.

## Local source review archive

Use the exact local Git commit after committing the intended changes. The archive command verifies its file set and every member against the selected Git tree. Keep the archive under `.tooling/` for local review. The separate evidence tree remains the source for experiment replay.

```powershell
$sourceCommit = git rev-parse HEAD
python -B packages/fault-lab/archive_source.py --commit $sourceCommit --output .tooling/fault-v-source-review.zip
```

The source review documents include the local dependency inventory and publication approval requirements. [Third-party inventory](THIRD_PARTY.md)

Use `tests/run_local_release_snapshot.py --help` for the combined local review capture. Supply the locked ecosystem specification, the compiler, debugger and research Python executables, and the browser lock. The command records the exact source commit, verified ZIP digest, embedded source manifest, CycloneDX inventory and raw release checker outcome. [Example receipt](../evidence/k9-local-packaging-20261207T132148Z-1cd9e8cc/receipt.json)
