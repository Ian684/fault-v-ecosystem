# Shared data intake

| Candidate | Present locally | Recorded identity | Freeze decision |
| --- | --- | --- | --- |
| CWRU Bearing Data Center | 40 source recordings with matching original checksums | See the per-file map in evidence/v1-data-20261203T092339Z-e58bc16c/receipt.json | Existing pilot and engineering regression only. Excluded from formal accuracy, performance and generalization claims and redistribution. |
| Speech Commands v0.02 | Release archive and official split lists | [Freeze and split metadata check](../../evidence/k2-speech-freeze-20261203T112720Z-ca0af0e8/receipt.json) | Primary G1 model and workload frozen. Independent artifact and split check completed. |
| Paderborn KAt-DataCenter | 16 archives and 1,280 MAT recordings | [Archive inventory](../../evidence/k2-paderborn-20261203T111247Z-f16a0e0d/receipt.json), [content audit](../../evidence/k2-paderborn-content-20261203T112718Z-0a701ae7/receipt.json), [split audit](../../evidence/k2-paderborn-split-20261203T112806Z-df1191e5/receipt.json) | Bearing split has no overlap. Updated working loader bounds verified. Secondary model freeze pending. |
| Primary deployed firmware | Pending combined software and hardware handoff | Firmware, vector suite and physical deployment identities remain pending | PENDING_DEPLOYMENT |

## Hardware-team coordination

Hardware commit `120ffe9a58783030d113740dbda75b5306bb59be` freezes speech_c flat seed 1, GAP QAT seed 2 and a primary hop of 256 samples (32 ms at 8 kHz). The independent check verified 13 artifacts and reconstructed 30,769 train, 3,703 tune and 4,074 test clip names with zero speaker overlap. The check used labels and file names for grouping without opening test audio for inference. The receipt records byte-identical Git objects and text objects whose Windows CRLF representation matched the upstream digest.

ADR-0012 selects K001–K006, KA04/KA15/KA16/KA22/KA30 and KI04/KI14/KI16/KI18/KI21. Keep the operating condition as metadata. Paderborn permits noncommercial academic use and requests citation of Lessmeier et al., PHME 2016, the institution and a KAt-DataCenter link. Report and competition use are tracked in [Paderborn usage review](../coordination/PADERBORN_PERMISSION.md). [Paderborn KAt-DataCenter](https://mb.uni-paderborn.de/en/kat/research/bearing-datacenter)

The Paderborn content audit checked finite, nonconstant vibration and both phase-current channels against per-recording timestamps. It found 255,996 to 299,038 samples per recording. The loader at `ad1168c` would reject 17 recordings. The updated working guard accepts lengths from 250,000 to 310,000, which covers every audited recording. The independent check also matched the working manifest's archive hashes and bearing membership. The exact preprocessing and model identities will come from the shared secondary freeze. [Working-copy audit](../../evidence/k2-data-handoff-20261203T130802Z-7bac2082/receipt.json)
