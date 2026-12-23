# ADR 0055: The release flow on a clean checkout

Date: 2026-12-23. Status: accepted. No acceptance row changes its status.

## Context

`tests/run_release_profile.py` checks a release from a separate, clean checkout. Its last good run was on 2026-12-19. On 2026-12-23 a new run could not pass, for three reasons:

- The host step ran the whole suite in one process and accepted no skipped test on Linux. Two packages have a module called `workspace.py`, so the suite needs one process per test module since 2026-12-21.
- Some tests read recorded input windows from `.tooling`, which is not in Git. In a clean checkout they were skipped, and one of them hid a fault in the test harness.
- The driver `fault_v_job.h` got compiler barriers on 2026-12-22. The queue programs ran on the RTL again, but the FaultOS application did not. The profile compared its package with a fixed hash of 2026-12-10.

## Decision

- Both hosts run `tests/run_unit_tests.py`. Every test must run on at least one of them. Two modules get a run of their own with the interpreter that they need.
- Everything a check reads is in Git or is built by the check. The input windows come from the evidence folder.
- A package is compared with the receipt of an RTL run, not with a hash in the source of the check. That holds for the CPU packages, the DOT4-engine packages, the 2.0 image and the FaultOS application. For the engine packages and FaultOS, the cycles on FaultSim's clock must also equal the RTL.
- `tests/run_v1_timed.py --faultos` is that RTL run for the FaultOS application. After a change of the application, the scheduler or the driver, run it and put the new run ID into `OS_RTL`.
- The runs made in the checkout are copied into this repository at the end, also after a failure, because the checkout is removed later.
- A fast clean checkout is a shared clone on the internal disk: `git clone --shared --no-checkout`, then `git checkout --detach <commit>`. It takes 25 seconds. A worktree on the external disk takes many minutes.

## Result

| Check | Evidence |
| --- | --- |
| FaultOS application with the current driver, two RTL boots: cycle and value of all 1,212,879 retirements equal to FaultSim, 8,626,784 cycles | `v1-timed-rtl-20261223T003207Z-8d730264` |
| The same firmware image with an independent count of the reads, writes and dot products of its 692 DOT4 jobs | `k4-os-v1-20261223T003334Z-684c5197` |
| First run of the repaired profile, stopped at the FaultOS package | `k9-release-profile-20261223T002139Z-4f2669ea` |
| Complete profile on a clean checkout of `d60bbe4`: 601 tests on each host, scenarios A, B and C, the 2.0 proof, eight re-audited board runs. Exit 0 in 5 min 12 s | `k9-release-profile-20261223T032109Z-afbc3ea9` |

The application needs 8,230,783 cycles between its two marks. With the driver of 2026-12-04 it needed 8,297,196.

## Limits

- The profile needs the hardware repository, its data folder, Vivado and WSL on this computer.
- Without `--board` it reads archived board records. It does not touch the board.
