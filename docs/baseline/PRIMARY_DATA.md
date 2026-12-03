# K1 shared data intake

| Candidate | Present locally | Recorded identity | Freeze decision |
| --- | --- | --- | --- |
| CWRU Bearing Data Center | 40 source recordings with matching original checksums | See the per-file map in evidence/v1-data-20261203T092339Z-e58bc16c/receipt.json | Existing pilot and engineering regression only. Excluded from formal accuracy, performance and generalization claims and redistribution. |
| Speech Commands v0.02 | Release archive and official validation and test lists | SHA-256 af14739ee7dc311471de98f5f9d2c9191b18aedfe957f4a6ff791c709868ff58; list identities in the same receipt | Primary domain. Final model, preprocessing and train/tune/test identities await the joint freeze. |
| Paderborn KAt-DataCenter | Download in progress | Check the completed archive hashes and bearing manifest before accepting evidence | Secondary selected. Split by bearing before windowing. Confirm contest use separately from internal noncommercial academic work. |
| Primary deployed model | Pending shared hardware-team handoff | No approved firmware/model or vector-suite hash yet | PENDING_OWNER_FREEZE |

The preliminary speech check covers speaker overlap between the shipped validation and test lists. Formal acceptance requires the train-side grouping and splits with preprocessing, model hash and expected vector identities. No raw audio, models or external core source trees are added to this monorepo.

## Hardware-team coordination

ADR-0011 supersedes the early hop from ADR-0010. The speech proposal is speech_c flat at 256 samples (32 ms at 8 kHz). The recorded sweep is 256/512/1024/2048 samples. Keep held-out testing sealed until the shared freeze manifest binds the model, preprocessing, splits and workload.

ADR-0012 selects K001–K006, KA04/KA15/KA16/KA22/KA30 and KI04/KI14/KI16/KI18/KI21. Keep the operating condition as metadata. Paderborn permits noncommercial academic use and requests citation of Lessmeier et al., PHME 2016, the institution and a KAt-DataCenter link. Report and competition use are tracked in [Paderborn usage review](../coordination/PADERBORN_PERMISSION.md). [Paderborn KAt-DataCenter](https://mb.uni-paderborn.de/en/kat/research/bearing-datacenter)
