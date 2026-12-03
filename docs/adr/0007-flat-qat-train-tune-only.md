# ADR 0007 — Flat QAT on train and tune

Status: approved by the project owner on 2026-12-03 for exploratory train/tune work.

The frozen flat seed 1 model lost 3.510 percentage points on the first held-out evaluation, missing the two-point limit. Preserve that result, the GAP comparison, and the original freeze at `120ffe9a58783030d113740dbda75b5306bb59be`.

The first experiment fine-tunes the original flat seed 1 checkpoint for six QAT epochs with zero new FP32 epochs, the original `speech_c` topology and 99.9 input percentile, a cap of 2,000 train clips per class, no time-shift augmentation, and the pinned hardware team's QAT implementation. The holdout file list is used only to deny access to test WAV files. Report the deployed INT8 per-clip tune result, the paired FP32 tune result from the resulting checkpoint, and the frozen flat baseline on the same tune clips. The candidate stays exploratory. Candidate ranking uses tune INT8 accuracy, with macro-F1 as a tie-breaker when comparing later candidates.

The old 4,074-clip holdout is already opened at the level of evaluation results. Keep its one-time evaluation as the primary result for the original model and do not use its scores to select QAT variants. Before any formal follow-up evaluation, the hardware and software teams must agree on a protocol that identifies an untouched speaker-disjoint evaluation set or explicitly classifies any use of the original holdout as a retrospective analysis. Freeze identities, selection rules and metrics before any such run. This ADR does not authorize a new test execution, primary model replacement or hardware interface change.
