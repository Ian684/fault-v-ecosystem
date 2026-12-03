from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

def file_sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

root=Path.cwd()
w26=root.parent/'Fault_V_W24_Transfer'/'work/fault-v-asic/w26/delivery'
bundle=w26/'Fault-V_W26'
manifest=json.loads((bundle/'manifest.json').read_text(encoding='utf-8'))
zip_path=w26/'Fault-V_W26.zip'
zip_expected=(w26/'Fault-V_W26.zip.sha256').read_text().split()[0]
files=manifest['files']
keys=set()
bad=[]
for record in files:
    name=record['path']
    path=bundle/name
    if not path.resolve().is_relative_to(bundle.resolve()) or name in keys:
        raise ValueError('bad manifest path: '+name)
    keys.add(name)
    if not path.is_file() or path.stat().st_size!=record['bytes'] or file_sha(path)!=record['sha256']:
        bad.append(name)
archive_sha=file_sha(zip_path)
identities={o['path']:o['sha256'] for o in files if '/netlist/' in o['path'] or '/layout/' in o['path'] or '/constraints/' in o['path'] or o['path'].endswith('.lib')}
run_id='k0-w26-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+uuid4().hex[:8]
directory=root/'evidence'/run_id
directory.mkdir()
result={'run_id':run_id,'scope':'Read-only byte verification of historical H0/H1 delivery; no new PPA execution',
        'artifact_root':'Fault_V_W24_Transfer/work/fault-v-asic/w26/delivery/Fault-V_W26',
        'manifest_sha256':file_sha(bundle/'manifest.json'),'sha256sums_sha256':file_sha(bundle/'SHA256SUMS'),
        'archive_sha256':archive_sha,'archive_match':archive_sha==zip_expected,'artifact_count':len(files),
        'artifact_mismatch':bad,'identities':identities,'pass':not bad and len(files)==manifest['file_count'] and archive_sha==zip_expected}
(directory/'source.py').write_bytes(Path(__file__).read_bytes()) if '__file__' in globals() and Path(__file__).is_file() else None
(directory/'receipt.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='identities'},indent=2))
raise SystemExit(not result['pass'])
