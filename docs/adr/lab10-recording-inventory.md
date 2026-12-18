# LAB10 recording inventory

| Pinned hardware object | What survives | Missing for a model-integrated audit |
| --- | --- | --- |
| G10 raw run at `3b8adbd651f27814bcfad0301a6ee118a0fb2982`, frozen inputs and runner at `e2cd0debe5d5331e9da0c381e1e5ef90f566e9d1` | Per-hop `cls`, `certified`, `cert_steps`, run-level `epoch_at` (null), model key, hop, unit, RTL parameters, cycle counters and sample count | No raw status, fallback logits, per-hop epoch, frame maxima, U, h, interval endpoints or independent round ID. No quantized sample bytes in the run JSON. |
| G6 at the same freeze | `v2/evidence/g6/state/seq_cd20000_p1_c1.log` includes STAT and CERTEV with U and H. `cert_campaign.json` summarizes trials and tampers. | Different jobs and stimuli. No matching G10 per-hop interval or epoch traces. |
| H2T2 at `b8d579a982277778b8ebbb81581e5989066958c8` | `v2/evidence/runs/h2t2_cert_20261217T115454Z_1c7b38/meta.json` records the invocation, commit, dirty paths and hashes. | No hop observations in that tracked directory. |

Hardware ADRs 0003 and 0005 describe earlier pairwise designs. ADRs 0021 and 0026 define the G10 class-interval mode. The wrapper `fv2c_cert1.py` selects certificate compilation. The runner derives certification from the absence of logits and checks the status flag on certified outputs. The independent replay can check the reported decision at the reported step, but only a new observation can check the underlying hardware state.

The original G10 runner uses the sibling cache `E:/Codex/Fault_V2_Diamond/data/derived/test_streams`, keyed by test unit and input scale. The audit hashes those files as read. Historical byte identity cannot be established from the run JSON alone. No new split or synthetic replacement was used.
