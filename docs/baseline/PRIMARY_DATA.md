# K1 shared data intake

| Candidate | Present locally | Recorded identity | Freeze decision |
| --- | --- | --- | --- |
| CWRU Bearing Data Center | 40 source recordings with matching original checksums | See the per-file map in evidence/v1-data-20261203T092339Z-e58bc16c/receipt.json | Usage terms, group-disjoint splits and owner-approved role pending |
| Speech Commands v0.02 | Release archive and official validation and test lists | SHA-256 af14739ee7dc311471de98f5f9d2c9191b18aedfe957f4a6ff791c709868ff58; list identities in the same receipt | Licensed source evidence retained. Class subset, preprocessing, train/tune/test mapping and role pending |
| Primary deployed model | Pending shared hardware-team handoff | No approved firmware/model or vector-suite hash yet | PENDING_OWNER_FREEZE |

The preliminary speech check covers speaker overlap between the shipped validation and test lists. Formal acceptance requires the train-side grouping and splits with preprocessing, model hash and expected vector identities. No raw audio, models or external core source trees are added to this monorepo.
