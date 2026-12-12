**Keep LAB04, LAB11, and INT05 at PARTIAL.** The G10 records support the primary speech SIM ablation and a genuine two-core comparison on the workloads that fit. They leave gaps in the formal comparison, ablation reporting, and Scenario D acceptance.

| Row | Verdict | Evidence against the acceptance bar |
|---|---|---|
| **LAB04** | **PASS not supportable** | The hardware requirements are substantially met. B3 uses the actual pipelined Zmmul RTL and `rv32i_zmmul` firmware. B4 PicoRV32 `ef203c2b` and B5 CV32E40P+XPULP `360d2728` ran ten common full-model cells, with fixed commits and flags. Both have real out-of-context FPGA synthesis. The two external cores matched each other on stream sample counts, first-window endpoints, and hop counts. But every external cell has only 6 or 9 independent units, so §11.2 and the registration give those cells limited status. The primary speech workload has no B3/B4/B5 run. OOC synthesis satisfies the core synthesis portion. Same-board measurement is preferred, and its absence alone would not decide this row. [Acceptance row](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:54) |
| **LAB11** | **PASS not supportable** | The primary speech cell has a real B6–B10 RTL ablation, 30 paired speakers, three discarded warm-up hops per stream, and a speaker-block bootstrap. Each speaker has one deterministic run per configuration, so the interval measures variation across speakers. B11 is correctly omitted because H-P was rejected. The negative R02, R03, and R04 outcomes are reported, and the rerun records preserve the infrastructure failures. The full test and overhead requirement remains open. The evidence covers SIM cycles, MACs, jobs, certification and fallback, plus a supplementary SIM cold-start measure. It does not establish the registered per-job L1 timings, per-region traffic, or measured stack high-water data. Fault9 has no independent held-out accuracy report in G10, and B8/B9 have no FPGA builds. [Acceptance row](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:61) |
| **INT05** | **PARTIAL is correct** | Scenario D requires formal external comparisons, the ablation, H2 PPA evidence, and the evidence-to-Studio/report path. G10 adds reproducible SIM results and cites FPGA resource and clock evidence. The external comparisons remain limited, H2 sign-off remains open, and the cited Studio verification covers G6/G7. G10's matched board measurement is `NOT_RUN`. [Acceptance row](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:73) · [Scenario D report](/E:/Codex/fault-v-ecosystem/docs/acceptance/K8_REPORT.md:27) |

### Independent recomputation

All **1,992 raw JSON files** matched the SHA-256 manifest pinned at hardware commit `20e361e`. Every archived record matched its raw file byte-for-byte. The ecosystem receipt's three artifact hashes and audit-script hash matched the ecosystem HEAD objects. I regenerated the shuffled schedule from the pinned registry and seed and matched all 1,992 record identities. The final records contain **1,356 OK with recorded exactness, 330 `REJECTED_CAPACITY`, 306 `NOT_APPLICABLE`, and 0 final `ERROR`**. Eight named reruns preserve their prior failures, and eight additional records preserve superseded classifications.

My calculation used the median after dropping hops 0–2, paired those medians by the registered unit ID, and resampled the paired ratios in 2,000 whole-unit bootstrap draws. All **137 numeric medians** matched both receipts. All 137 confidence intervals reproduced the pinned hardware values with zero endpoint difference. The other **41 of 178** registered cells had no numeric result.

| Comparison | Independent result |
|---|---|
| R01, B6/B10 | 30/30, **34.49513×**, 95% CI **[34.39696, 34.62958]** |
| R02, B10/B9 | 30/30, **0.979894×**, 95% CI **[0.979774, 0.980340]** |
| R03, B7/B10 | 30/30, **1.09614×**, 95% CI **[1.09302, 1.10074]** |
| External cycles relative to B10 | B3 **11.08477–153.52113×**, B4 **8.55165–117.09093×**, B5P **1.93592–26.47160×**, B5 **1.03079–9.49310×**. Ten cells per baseline, each 6/6 or 9/9. |
| Direct B4/B5 on the common workload | **8.29624–14.27464×** across the same ten cells. |

R04 utilization reproduced at **89.85865%** and R05 at **1,461,408 → 52,384 MACs per hop**. The copied R04 Pareto judgment comes from the routed G8 resource table. I verified the recomputation of the records and their exactness flags. The underlying inference outputs, RTL runs, and routed checkpoints were outside this recomputation.

### Ranked findings

- **High — INT05 overstates what G10 supplies.** “This supplies the paired B0-B10 benchmark” reads as formal completion. On speech, only B6–B10 were scheduled. The B0–B5 comparisons use the 6- and 9-unit domains. Describe the evidence as a formal primary speech SIM ablation and limited cross-platform comparisons. Keep historical G7 DSE and the G10 resource/clock evidence tied to their respective receipts. `20e361e:v2/benchmarks/g10/registry.json:267`, `20e361e:v2/G10_REPORT.md:62–70`. [INT05](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:73)
- **High — LAB11's SIM result closes the primary pairing check, but the full overhead record is incomplete.** ADR-0024 registers L1, per-region bytes, and measured stack high-water. The archived G10 schema and analysis do not supply those fields. The report also leaves fault9 accuracy blank. As a check on the recorded fallback evidence, B8 and B9 each had 11 warm fallbacks among 13,222 hops in the primary cell. `20e361e:v2/docs/research/ADR/ADR-0024-g10-registration.md:51–62`, `20e361e:v2/benchmarks/g10/run_g10.py:151–164`, `20e361e:v2/G10_REPORT.md:78–86`. [LAB11](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:61)
- **Medium — LAB04's ratios are numerically right, but “common workload” needs a measurement qualifier for comparisons against B10.** B4 and B5 genuinely share the workload. Against B10, the baseline uses a preloaded per-window cycle count placed into the `l2` field, while B10 uses stamped L2. The warm prefixes also differ in many cells. For example, `pu3_flat` hop 256 has 8 warm hops per baseline unit and 197 for B10. These are descriptive cycle ratios across the recorded boundaries and platform configurations. `20e361e:v2/benchmarks/g10/run_frozen.py:157–162`, `20e361e:v2/benchmarks/g10/run_g10.py:151–153`. [LAB04](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:54)
- **Medium — The 330 capacity records are all from 2.0 cells.** The total is right. The hardware report attributes it to 1.0 and external DMEM, and LAB04's wording invites the same reading. The registry records the B0–B5 speech exclusions as metadata outside the 1,992-record schedule. Also qualify “0 ERROR” as the final count. `20e361e:v2/G10_REPORT.md:15–35`, `20e361e:v2/benchmarks/g10/registry.json:308–323`. [LAB04](/E:/Codex/fault-v-ecosystem/docs/acceptance/ACCEPTANCE.csv:54)
- **Medium — The ecosystem audit's confidence-interval description is stronger than its check.** It uses one Python RNG across cells and selects order statistics. The registered implementation resets the seed per cell and uses interpolated NumPy percentiles. Eleven archived intervals drift by more than 2% of the pinned interval width. The worst is **42.22% of interval width** for B4/B10 on `f9_flat` hop 128, an endpoint difference of **0.06519×**. The audit passed because it also applies a tolerance relative to the median. The registered intervals themselves reproduced exactly and the verdicts are unaffected. Replace “all 178 registered pair medians” with “137 numeric medians matched, and 41 cells had no data.” [Audit implementation](/E:/Codex/fault-v-ecosystem/tests/run_g10_audit.py:68) · [Tolerance](/E:/Codex/fault-v-ecosystem/tests/run_g10_audit.py:133) · [Receipt](/E:/Codex/fault-v-ecosystem/evidence/k5-g10-audit-20261212T061456Z-c2c0dc27/receipt.json:16)
- **Low — Three hardware `SHA256SUMS` entries describe CRLF copies.** `summary.json`, `pairs_table.txt`, and `meta.json` match the listed hashes after CRLF conversion. The committed summary blob has SHA-256 `d006decc59f546ab3f61de9ac047dc09703002ab0858629d40cd3264b0613d2f`, which matches the ecosystem receipt. The pinned `records.sha256` matches its listed hash as-is, so raw-record binding is intact. Also, the ecosystem R04 and R05 calculations use pooled hops, while the registered calculations use per-unit medians. Both methods happen to produce the same values here. `20e361e:v2/evidence/g10/SHA256SUMS:1–6`, `20e361e:v2/benchmarks/g10/analyze.py:136–149`. [Ecosystem calculation](/E:/Codex/fault-v-ecosystem/tests/run_g10_audit.py:150)

### Commands and key outputs

`git -c safe.directory=E:/Codex/fault-v-ecosystem rev-parse HEAD` returned `46f51565284417eeee638ddad9ec6aa46fbb84e7`. The corresponding `status --short` was empty. `Get-FileHash $s` on the supplied ecosystem spec returned SHA-256 `c2bac8b5525e28f0f31a0928961437639529b589e22e28c9473db6e35c87305f`. Hardware reads used `git -C ../Fault_V2_Diamond/fault-v show 20e361e:<path>` and the supplied raw folder. The pinned OOC timing reports show WNS of **+3.259 ns** for PicoRV32 and **+0.114 ns** for CV32E40P+XPULP at their respective constraints. The last local handoff receipt records historical HEAD `44b991a` and a separate watched-file change to ADR-0028. The requested hardware access scope allowed comparison to that receipt and review of the pinned object, with live worktree state unobserved.

This is the short verification command I ran. It printed `1992 178 137`, the R01 and R03 results above, and the 30 B4/B5P/B5 cell medians against B10. The broader stdin check also compared `HEAD` receipt hashes, reconstructed the schedule, and checked the direct B4/B5 pairs. Both invocations exited `0`.

```powershell
$env:GIT_CONFIG_COUNT='1'
$env:GIT_CONFIG_KEY_0='safe.directory'
$env:GIT_CONFIG_VALUE_0='E:/Codex/Fault_V2_Diamond/fault-v'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
$OutputEncoding=[Console]::OutputEncoding
$env:PYTHONIOENCODING='utf-8'
@'
import hashlib, json, pathlib, statistics, subprocess, tarfile
import numpy as np
def pinned(path):
    return subprocess.check_output(['git','-C','../Fault_V2_Diamond/fault-v','show','20e361e:v2/'+path])
raw=pathlib.Path('../Fault_V2_Diamond/fault-v/v2/evidence/runs/g10_frozen_20261210T085408Z_e2cd0de/runs')
files={p.name:p.read_bytes() for p in raw.glob('*.json')}
assert {n:hashlib.sha256(v).hexdigest() for n,v in files.items()}=={n.lstrip('*'):h for h,n in map(str.split,pinned('evidence/g10/records.sha256').decode().splitlines())}
with tarfile.open('evidence/k5-g10-audit-20261212T061456Z-c2c0dc27/records.tar.gz') as t:
    assert len(t.getmembers())==len(files)
    assert all(t.extractfile('runs/'+n).read()==v for n,v in files.items())
rows={tuple(r[k] for k in ('config','model','hop','unit')):r for r in map(json.loads,files.values())}
reg=json.loads(pinned('benchmarks/g10/registry.json'))
units={w['model']:w['units'] for w in reg['workloads']}
def cell(a,z,m,h):
    q=[]
    for u in units[m]:
        x,y=(rows.get((c,m,h,u),{}) for c in (a,z))
        if x.get('status')==y.get('status')=='OK':
            q.append(statistics.median(x['l2'][3:])/statistics.median(y['l2'][3:]))
    if not q:
        return 0,None,None
    draws=np.random.default_rng(20261203).choice(q,size=(2000,len(q)))
    return len(q),statistics.median(q),np.quantile(np.median(draws,axis=1),[.025,.975]).tolist()
pairs=json.loads(pinned('evidence/g10/summary.json'))['pairs']
for p in pairs:
    assert cell(p['base'],p['cand'],p['model'],p['hop'])==(p['n_ok'],p.get('median'),p.get('ci95'))
print(len(files),len(pairs),sum('median' in p for p in pairs))
for a in ('B6','B7'):
    print(a,cell(a,'B10','kws10_primary_flat',256))
for p in pairs:
    if p['base'] in ('B4','B5P','B5') and p['cand']=='B10':
        print(p['base'],p['model'],p['hop'],p['n_ok'],p.get('median'))
'@ | & ./.tooling/fault-cc-env/Scripts/python.exe -B -
```

No files were modified.