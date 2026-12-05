"""Independent checks of the retained measurements used by the report."""
import hashlib
import json
import statistics
from pathlib import Path
from report import HERE, CASES, IMPL

latest = {}
for path in sorted((HERE/'runs').glob('*/results.json'), key=lambda p: json.loads(p.read_text())['created']):
    data = json.loads(path.read_text())
    if data['smoke']:
        continue
    assert data['complete'], path
    for row in data['rows']:
        latest[row['case']] = (path, data, row)
assert set(latest) == set(CASES)
totals = dict(lean_compile_samples=0, gpu_samples=0, profile_samples=0)
summary = []
for case in CASES:
    path, data, row = latest[case]
    assert row['complete'] and row['stable'], case
    for name, digest in data['sources'].items():
        assert hashlib.sha256((HERE/'harness/shaders'/name).read_bytes()).hexdigest() == digest
    for name, digest in data['binaries'].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, name
    for impl in IMPL:
        hashes = set()
        for mode in ('cold', 'warm'):
            comp = row['compile'][impl][mode]
            assert len(comp['samples']) == 15
            totals['lean_compile_samples'] += len(comp['samples'])
            hashes.update(comp['hashes'])
            for sample in comp['samples']:
                assert 0 < sample['api_ms'] <= sample['command_ms']
            assert statistics.median(s['api_ms'] for s in comp['samples']) == comp['timers']['api_ms']['median']
            profiles = row['lifecycle'][impl][mode]
            assert len(profiles) == 3
            totals['profile_samples'] += len(profiles)
            for sample in profiles:
                assert abs(sum(sample['phases_ms'].values())-sample['api_ms']) < 0.002
        assert len(hashes) == 1
        assert hashlib.sha256((path.parent/case/(impl+'.bin')).read_bytes()).hexdigest() in hashes
        gpu = row['runtime_summary'][impl]
        assert len(gpu['samples']) == 30
        assert all(r['validated'] for r in row['runtime'][impl])
        assert gpu['median'] == statistics.median(gpu['samples'])
        assert gpu['relative_mad'] <= .05 and gpu['median']*row['batch'] >= 20
        totals['gpu_samples'] += len(gpu['samples'])
        summary.append(dict(case=case, implementation=impl, attempt=path.parent.name, batch=row['batch'],
            cold_api_ms=row['compile'][impl]['cold']['timers']['api_ms']['median'],
            warm_api_ms=row['compile'][impl]['warm']['timers']['api_ms']['median'],
            gpu_us=gpu['median']*1000, relative_mad=gpu['relative_mad']))
out=dict(passed=True, totals=totals, comparisons=summary)
(HERE/'audit.json').write_text(json.dumps(out, indent=2)+'\n')
print(json.dumps(out, indent=2))
