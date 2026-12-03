# ADR 0007 — Flat QAT on train and tune

Status: approved by the project owner on 2026-12-03 for exploratory train/tune work.

The frozen flat seed 1 model lost 3.510 percentage points on the first held-out evaluation, missing the two-point limit. Preserve that result, the GAP comparison, and the original freeze at `120ffe9a58783030d113740dbda75b5306bb59be`.

The first experiment fine-tunes the original flat seed 1 checkpoint for six QAT epochs with zero new FP32 epochs, the original `speech_c` topology and 99.9 input percentile, a cap of 2,000 train clips per class, no time-shift augmentation, and the pinned hardware team's QAT implementation. The holdout file list is used only to deny access to test WAV files. Report the deployed INT8 per-clip tune result, the paired FP32 tune result from the resulting checkpoint, and the frozen flat baseline on the same tune clips. The candidate stays exploratory. Candidate ranking uses tune INT8 accuracy, with macro-F1 as a tie-breaker when comparing later candidates.

The old 4,074-clip holdout is already opened at the level of evaluation results. Keep its one-time evaluation as the primary result for the original model and do not use its scores to select QAT variants. Before any formal follow-up evaluation, the hardware and software teams must agree on a protocol that identifies an untouched speaker-disjoint evaluation set or explicitly classifies any use of the original holdout as a retrospective analysis. Freeze identities, selection rules and metrics before any such run. This ADR does not authorize a new test execution, primary model replacement or hardware interface change.

## First experimental result

The six-epoch run used the pinned training code and original checkpoint. On 3,703 tune clips from 245 speakers, the candidate reached 71.43% INT8 accuracy and 0.715 macro-F1. The rerun frozen baseline reached 66.73% INT8 accuracy and 0.665 macro-F1 on the same clips. FP32 accuracy for the corresponding checkpoints was 70.16% and 68.35%. An independent dense integer path matched the pinned upstream runtime's logits on one tune clip per class for each model. [Training receipt](../../evidence/k2-flat-qat-20261203T113836Z-6cd176e3/receipt.json) · [Tune scores and confusion matrices](../../evidence/k2-flat-tune-20261203T114530Z-e1b81e61/receipt.json)

The result supports keeping this first candidate for shared review. It establishes tune performance only. Review the procedure for an untouched follow-up cohort before promotion to a frozen primary. Training access to the official test WAV paths was denied, and the original test report still records the 3.510-point loss.
