"""Render independent registers-48 diagnostic evidence without altering benchmark history."""
import json
import html
from pathlib import Path
import statistics as S
HERE=Path(__file__).resolve().parent
def esc(s): return html.escape(str(s))
def read(name): return json.loads((HERE/name).read_text())
def checkpoints(path):
    groups={}
    for line in path.read_text().splitlines():
        if not line.startswith('INVESTIGATION '): continue
        _,scope,*values=line.split()
        groups.setdefault(scope,[]).append({k:float(v) for k,v in (x.split('=') for x in values)})
    return groups
data=read('measurements.json')
breakdowns={}
for case in ['registers_48','registers_16','loops_8']:
    row=next(r for r in data if r['case']==case and r['variant']=='diagnostic')
    stamps=checkpoints(HERE/case/'diagnostic-warm.log')
    assert all(len(v)==12 for v in stamps.values())
    parts=[]
    for sample,route,vendor in zip(row['warm'],stamps['nvvm_route'][2:],stamps['libnvvm'][2:]):
        p={'Slang link and optimize':route['link_optimize'],
           'Slang lower, legalize, validate':sum(route[k] for k in ['lower_bitcast','legalize','validate_plan']),
           'Provider and device-library lookup':route['provider_load']+route['device_library'],
           'NVVM IR emission / serialization':route['emit_ir'],
           'libNVVM create / add module':sum(vendor[k] for k in ['create','add_module','add_libdevice']),
           'libNVVM verification':vendor['verify'],
           'libNVVM compile to PTX':vendor['compile']}
        p['Remaining dispatch, copies, cleanup, probe I/O']=sample['phases_ms']['code_generation']-sum(p.values())
        assert p['Remaining dispatch, copies, cleanup, probe I/O']>=0
        parts.append(p)
    breakdowns[case]={k:S.mean(p[k] for p in parts) for k in parts[0]}
(HERE/'breakdown.json').write_text(json.dumps(breakdowns,indent=2))
colors=['#1769aa','#6baed6','#777','#31a354','#a1d99b','#756bb1','#e6550d','#bdbdbd']
def chart(values,title,unit='ms'):
    maximum=max(values.values()); height=70+len(values)*42
    result=f'<div class="chart"><h3>{esc(title)}</h3><svg viewBox="0 0 1000 {height}" role="img">'
    for i,(name,value) in enumerate(values.items()):
        width=value/maximum*550;y=20+i*42
        result+=f'<text x="8" y="{y+18}">{esc(name)}</text><rect x="330" y="{y}" width="{width}" height="25" fill="#1769aa"/><text x="{width+890-550}" y="{y+18}">{value:.3f}</text>'
    return result+f'<text x="330" y="{height-10}" class="muted">{unit} · lower is faster · zero baseline</text></svg></div>'
body='<h1>Why registers-48 compiles slowly through NVVM</h1>'
body+='<p><strong>Follow-up:</strong> the earlier 6.6× cross-compiler ratio was confounded by NVRTC’s default persistent backend cache. The phase attribution here still holds, but <a href="../nvrtc-ir-comparison/index.html">matched uncached measurements and a two-index IR reduction</a> now explain the gap more precisely, with identical PTX and no unroll-policy change.</p>'
body+='<p class="lead">The delay is inside NVIDIA’s <code>nvvmCompileProgram</code>, triggered by optimization of the unrolled, dynamically indexed update loop.</p>'
body+='<p>Separate investigation on RTX 4090, SM89, CUDA 13.0.48, prototype Slang e627c299d. Same authored shader and compiler options as the comparison report. No suite changes or production fix.</p>'
body+='<p>Temporary checkpoints separate shared Slang IR work, NVVM IR emission, and individual vendor calls. Ten warm samples after two warmups and three process-cold samples per case were collected with original and diagnostic DLLs. All output hashes match the original benchmark PTX. Capture I/O ran separately, after timing collection.</p>'
body+='<h2>Warm code-generation breakdown</h2><p>Means of exclusive intervals within the same ten diagnostic samples; columns sum to the measured code-generation phase. Nested downstream intervals are replaced by their children, not added twice.</p><table><tr><th>Phase</th><th>registers-48 ms</th><th>registers-16 ms</th><th>loops-8 ms</th></tr>'
for phase in breakdowns['registers_48']:
    body+=f'<tr><td>{esc(phase)}</td>'+''.join(f'<td>{breakdowns[c][phase]:.4f}</td>' for c in breakdowns)+'</tr>'
body+='<tr><th>Total code generation</th>'+''.join(f'<th>{sum(v.values()):.3f}</th>' for v in breakdowns.values())+'</tr></table>'
body+='<div class="chart"><h3>Where warm code-generation time goes</h3><svg viewBox="0 0 1100 390" role="img">'
maximum=max(sum(v.values()) for v in breakdowns.values())
for n,(case,values) in enumerate(breakdowns.items()):
    x=160;y=20+n*45
    body+=f'<text x="10" y="{y+20}">{case}</text>'
    for (phase,v),color in zip(values.items(),colors):
        width=v/maximum*820
        body+=f'<rect x="{x}" y="{y}" width="{width}" height="28" fill="{color}"><title>{esc(phase)}: {v:.4f} ms</title></rect>';x+=width
    body+=f'<text x="{x+8}" y="{y+20}">{sum(values.values()):.3f} ms</text>'
for n,(phase,color) in enumerate(zip(breakdowns['registers_48'],colors)):
    y=190+n*24
    body+=f'<rect x="10" y="{y-13}" width="13" height="13" fill="{color}"/><text x="32" y="{y}">{esc(phase)}</text>'
body+='</svg></div>'
body+='<p>DLL loading and global-session setup are outside this warm code-generation interval. The cold logs also expose provider initialization; it is negligible once resident. libdevice is not needed by this shader. Slang’s IR emission and verification are small compared with the vendor compile call.</p>'
body+='<h2>Direct libNVVM replay isolates the trigger</h2><p>Captured the exact API input and options (<code>-arch=compute_89 -opt=3</code>), then replayed them without Slang or the LLVM provider. Seven rotated samples per control after one discarded warmup. Original and skip-verification replay reproduce the benchmark PTX byte for byte.</p>'
replay=read('replay/results.json')
names={'original':'Original IR, O3','skip_verify':'Original IR, skip verification','opt0':'Original IR, O0','no_unroll_init':'Disable initialization-loop unrolling','no_unroll_update':'Disable update-loop unrolling','no_unroll_both':'Disable both loops’ unrolling','registers16':'registers-16 control, O3'}
body+=chart({names[k]:v['median_ms']['nvvmCompileProgram'] for k,v in replay.items()},'Time inside nvvmCompileProgram (median)')
body+='<table><tr><th>Control</th><th>Vendor compile ms</th><th>PTX bytes</th></tr>'
for k,v in replay.items():body+=f'<tr><td>{esc(names[k])}</td><td>{v["median_ms"]["nvvmCompileProgram"]:.3f}</td><td>{v["ptx_bytes"]:,}</td></tr>'
body+='</table><p>Suppressing update-loop unrolling removes about 88% of vendor compilation time. Disabling both removes about 97%. O0 is a diagnostic control, not a proposed compiler setting. The supported <code>llvm.loop.unroll.disable</code> metadata changes optimization policy without changing loop semantics; only private captured IR files were edited.</p>'
shape=read('replay/shape-results.json')
body+=chart({k.replace('_',' '):S.median(s['nvvmCompileProgram'] for s in rows) for k,rows in shape.items()},'Shape controls: array/modulo domain × update count')
body+='<p>These shape controls intentionally alter the workload and are compilation-only diagnostics. The 16-slot variant changes allocation size, initialization bound, and both modulo divisors together. Thus this does not isolate array size from modulo-48 versus modulo-16 arithmetic. A separate local-GEP <code>inbounds</code> control leaves the cost essentially unchanged (239 versus 236 ms).</p>'
body+='<h2>Runtime checks of semantics-preserving controls</h2><p>All four paths pass the independent CPU oracle before and after timing on 2,097,152 elements. Two rotated rounds of ten GPU samples; batch eight. This exploratory check is separate from the six-workload history, and does not establish a general runtime improvement.</p><table><tr><th>Control</th><th>Round 1 ms</th><th>Round 2 ms</th><th>Pooled median ms</th><th>Relative MAD</th></tr>'
gpu=read('runtime-controls/results.json')
for name,rows in gpu.items():
    assert all(r['validated'] for r in rows)
    samples=[v for r in rows for v in r['gpu_ms']];med=S.median(samples);mad=S.median(abs(v-med) for v in samples)/med
    body+=f'<tr><td>{esc(names[name])}</td>'+''.join(f'<td>{S.median(r["gpu_ms"]):.3f}</td>' for r in rows)+f'<td>{med:.3f}</td><td>{mad:.2%}</td></tr>'
body+='</table><h2>Conclusion and limit</h2><p>The measured regression is vendor optimization cost for this input shape, not Slang front-end work, provider serialization, DLL loading, or explicit verification. Loop-unroll controls demonstrate a causal sensitivity, but they do not identify which internal pass is expensive: time may be spent unrolling or in later analysis and optimization of the expanded loop. NVRTC also emits heavily unrolled PTX, so output size alone does not explain the gap; the intermediate representation and optimizer pipeline need deeper vendor-level investigation.</p>'
body+='<p>A targeted next step is vendor pass-level profiling of the captured IR and an IR-preparation/unroll-policy experiment with runtime guardrails. No blanket no-unroll policy is proposed.</p>'
body+='<h2>Evidence and reproduction</h2><p><a href="../report/index.html">Original six-workload report</a> · <a href="measurements.json">Cold/warm lifecycle samples</a> · <a href="breakdown.json">Exclusive means</a> · <a href="replay/results.json">Direct replay samples</a> · <a href="replay/shape-results.json">Shape samples</a> · <a href="replay/inbounds-results.json">Inbounds control</a> · <a href="runtime-controls/results.json">GPU samples</a> · <a href="README.md">Commands and provenance</a> · <a href="instrumentation.patch">Temporary probes</a></p>'
body+='<p>Contracts: <a href="https://docs.nvidia.com/cuda/archive/13.0.0/nvvm-ir-spec/index.html#metadata">CUDA 13.0 NVVM IR metadata</a>; <a href="https://docs.nvidia.com/cuda/archive/13.0.0/libnvvm-api/index.html">libNVVM API and optimization options</a>.</p>'
css='body{font:16px/1.5 system-ui;background:#f7f9fc;color:#172b40;margin:32px}main{max-width:1450px;margin:auto}h1{font-size:34px}.lead{font-size:22px}h2{margin-top:38px}a{color:#1769aa}table{width:100%;border-collapse:collapse;background:white}td,th{text-align:left;padding:10px;border-bottom:1px solid #d6dfe7}.chart{background:white;border:1px solid #d6dfe7;padding:18px;margin:22px 0}svg{width:100%;font:15px system-ui}.muted{fill:#637282;font-size:13px}'
(HERE/'index.html').write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Registers-48 NVVM attribution</title><style>'+css+'</style><main>'+body+'</main>',encoding='utf-8')
print(HERE/'index.html')
