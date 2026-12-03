from pathlib import Path
from datetime import datetime,timezone
import csv, io, json, subprocess, sys, tarfile, uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, load_profile, probe, sha
target, lock=load_profile('fv1-asic-core')
commit=target['hardware_commit']
hardware=ROOT.parent/'Fault_V2_Diamond'/'fault-v'
directory=ROOT/'evidence'/('v1-stream-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+uuid.uuid4().hex[:8])
directory.mkdir()
base='final/design/'
paths=[base+p for p in ('rtl','macros/model.v','verify/stream_cases.vec','verify/tb_asic_streams.sv','programs','run_regression.ps1')]
payload=subprocess.check_output(['git','archive','--format=tar',commit,*paths],cwd=hardware)
with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
    archive.extractall(directory,filter='data')
example=directory/base
for name in ('sim','logs'):
    (example/name).mkdir()
result=probe(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(example/'run_regression.ps1'),
              '-VivadoBin','D:/Xilinx/Vivado/2022.2/bin'],420)
for output in ('stdout','stderr'):
    (directory/f'run.{output}').write_text(result.pop(output),encoding='utf-8')
files={}
cases={}
for p in sorted((example/'logs').glob('*')):
    if p.is_file():
        files[p.relative_to(directory).as_posix()]=sha(p.read_bytes())
    if p.suffix=='.csv':
        with p.open(newline='', encoding='utf-8') as f:
            rows=list(csv.DictReader(f))
        cases[p.stem]={'count':len(rows),'unique':len({(row['id'],row['repeat']) for row in rows})}
simulation_passed=result['exit']==0 and sorted(x['count'] for x in cases.values())==[372,372] and all(x['unique']==372 for x in cases.values())
receipt={'run_id':directory.name,'hardware_commit':commit,'contract_sha256':lock['contract_sha256'],
         'source_archive_sha256':sha(payload),'command':result,'evidence_level':'SIM','cases_by_mode':cases,
         'pass':simulation_passed,'copied_source_scope':paths,
         'files_sha256':{**files,**{p.name:sha(p.read_bytes()) for p in directory.glob('run.*')}}}
(directory/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
print(json.dumps(receipt,indent=2))
raise SystemExit(not simulation_passed)
