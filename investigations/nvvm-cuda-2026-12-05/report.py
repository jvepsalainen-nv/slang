"""Standalone report for the bounded three-route NVVM experiment."""
import html
import json
from pathlib import Path
import statistics

HERE=Path(__file__).resolve().parent
IMPL=['slang-nvvm','slang','nvrtc']
NAMES={'slang-nvvm':'Slang → NVVM','slang':'Slang → NVRTC','nvrtc':'CUDA → NVRTC'}
COLORS={'slang-nvvm':'#16835d','slang':'#1769aa','nvrtc':'#c96c16'}
CASES=['registers_16','registers_48','loops_8','loops_32','material_8','material_32']


def esc(value): return html.escape(str(value),quote=True)


def bars(values,title,unit):
    top=max(values.values())*1.12
    result=[f'<svg viewBox="0 0 620 205" role="img" aria-label="{esc(title)}"><text x="12" y="24" class="title">{esc(title)}</text>']
    for index,impl in enumerate(IMPL):
        value=values[impl]; y=52+index*42; width=value/top*360
        result.append(f'<text x="12" y="{y+18}">{esc(NAMES[impl])}</text><rect x="170" y="{y}" width="{width:.3f}" height="25" fill="{COLORS[impl]}"/>'
                      f'<text x="{177+width:.3f}" y="{y+18}">{value:.3f}</text>')
    result.append(f'<text x="170" y="190" class="muted">{esc(unit)} · lower is faster · axis starts at zero</text></svg>')
    return '<div class="chart">'+''.join(result)+'</div>'


def stacks(row):
    phases=['dll_load','global_session','compiler_context','program_create','session_create','module_load','entry_point','composition','link','code_generation','output_copy','request_cleanup','other']
    colors=['#636363','#252525','#88419d','#8c96c6','#74c476','#238b45','#a1d99b','#9e9ac8','#756bb1','#e6550d','#fdae6b','#3182bd','#bdbdbd']
    samples=[]
    for mode in ['cold','warm']:
        for impl in IMPL:
            records=row['lifecycle'][impl][mode]
            samples.append((NAMES[impl]+' '+mode,{p:statistics.mean(s['phases_ms'].get(p,0) for s in records) for p in phases}))
    maximum=max(sum(v.values()) for _,v in samples)
    result=['<svg viewBox="0 0 1100 430" role="img"><text x="12" y="24" class="title">Separate instrumented API lifecycle · mean milliseconds</text>']
    for index,(label,parts) in enumerate(samples):
        y=45+index*33;x=220
        result.append(f'<text x="12" y="{y+16}">{esc(label)}</text>')
        for phase,color in zip(phases,colors):
            width=parts[phase]/maximum*780
            result.append(f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="22" fill="{color}"><title>{phase}: {parts[phase]:.4f} ms</title></rect>')
            x+=width
        result.append(f'<text x="{x+8:.2f}" y="{y+16}">{sum(parts.values()):.3f}</text>')
    for index,(phase,color) in enumerate(zip(phases,colors)):
        x=12+(index%3)*350;y=275+(index//3)*28
        result.append(f'<rect x="{x}" y="{y-12}" width="12" height="12" fill="{color}"/><text x="{x+20}" y="{y}">{phase}</text>')
    return '<div class="chart">'+''.join(result)+'</svg></div>'


def render():
    output=HERE/'report';output.mkdir(exist_ok=True)
    attempts=[]
    for path in (HERE/'runs').glob('*/results.json'):
        data=json.loads(path.read_text(encoding='utf-8'));data['path']=path
        attempts.append(data)
    attempts.sort(key=lambda d:d['created'])
    latest={}
    for data in attempts:
        if not data['smoke']:
            for row in data['rows']: latest[row['case']]=(data,row)
    body='<h1>NVVM backend investigation</h1><p class="lead">The same six authored CUDA workloads, three compiler paths, one prototype Slang build.</p>'
    body+='<p><strong>Follow-up correction:</strong> these default-policy observations allow NVRTC’s persistent backend cache. They are not matched uncached compiler-throughput measurements. Fresh processes do not empty that cache. See the <a href="../nvrtc-ir-comparison/index.html">cache-controlled comparison and reduced IR cause</a> for registers-48.</p>'
    body+='<p>RTX 4090 · driver 610.88 · CUDA 13.0.48 · SM89 · O3 · default floating-point policy. '
    body+='Slang sources are byte-identical between NVVM and NVRTC; the CUDA reference uses its committed equivalent implementation. No shader generation.</p>'
    body+='<p>This is a separate investigation of prototype <code>e627c299d391ec4d7e765b6be30686eeea4a4155</code>, '
    body+='built in Release with its matching LLVM14 provider. These are not measurements of released Slang 2026.23. '
    body+='The compiler-comparison suite and its release report are unchanged.</p>'
    body+='<p><strong>Timing boundaries:</strong> cold API starts before compiler DLL loading and context initialization; '
    body+='warm API uses fresh requests in a resident context after two warmups. Both end after output copying and request cleanup. '
    body+='API time is already inside command/service time: never add them. Cold means process/context cold; OS caches are not flushed.</p>'
    body+='<p>GPU time measures serialized dispatch batches divided by batch size, excluding compilation, driver JIT, pipeline setup, uploads and validation. '
    body+='All outputs are independently validated against CPU expectations before and after timing. '
    body+='The measured PTX is injected into the same RHI pipeline; cache misses fail. Lean comparison binaries contain no per-phase clocks or optional timing logging.</p>'
    body+='<p>Measurements rotate all three implementations through three rounds: five cold and five warm compiler samples per round, '
    body+='ten GPU samples per round. GPU results require median batches ≥20 ms and relative MAD ≤5%. '
    body+='Detailed lifecycle profiles run separately, with actual loaded DLL paths and binary equality checked.</p>'
    body+='<p>Material-32 was repeated with batch 2048 for all three paths after the initial batch 512 NVVM runtime had 5.14% relative MAD. '
    body+='The repeat passes the same gate; its complete measurements replace that case in these graphs. Both attempts remain available below. '
    body+='<a href="../audit.json">Independent measurement audit</a>.</p>'
    body+='<nav>'+''.join(f'<a href="#{case}">{case}</a>' for case in CASES)+'</nav>'
    body+='<h2>Warm compilation and runtime summary</h2><table><tr><th>Workload</th><th>NVVM API ms</th><th>Slang NVRTC API ms</th><th>CUDA API ms</th><th>NVVM / Slang NVRTC GPU time</th><th>NVVM / CUDA GPU time</th></tr>'
    for case in CASES:
        if case not in latest: continue
        data,row=latest[case]
        if not row['complete']:
            body+=f'<tr><td>{case}</td><td colspan="5">FAILED: {esc(row["error"])}</td></tr>';continue
        warm=[row['compile'][i]['warm']['timers']['api_ms']['median'] for i in IMPL]
        gpu=row['runtime_summary']
        ratios=[f'{gpu[IMPL[0]]["median"]/gpu[i]["median"]:.3f}×' if row['stable'] else 'Unstable' for i in IMPL[1:]]
        body+=f'<tr><td><a href="#{case}">{case}</a></td>'+''.join(f'<td>{v:.3f}</td>' for v in warm)+''.join(f'<td>{v}</td>' for v in ratios)+'</tr>'
    body+='</table><p>GPU ratios below 1 mean NVVM is faster; ratios above 1 mean it is slower. Small differences within run variability are not established wins or regressions.</p>'
    for case in CASES:
        body+=f'<section id="{case}"><h2>{case}</h2>'
        if case not in latest: body+='<p>No full measurements yet.</p></section>';continue
        data,row=latest[case]
        body+=f'<p><a href="../runs/{data["path"].parent.name}/results.json">Raw samples and provenance</a> · {esc(data["created"])}</p>'
        if not row['complete']: body+=f'<p class="error">FAILED: {esc(row["error"])}</p></section>';continue
        body+=f'<p>2,097,152 elements · batch {row["batch"]} · '+('Validated and stable' if row['stable'] else 'Validated; GPU timings unstable or too short')+'</p><div class="cards">'
        for mode in ['cold','warm']:
            body+=bars({i:row['compile'][i][mode]['timers']['api_ms']['median'] for i in IMPL},mode.title()+' API compilation','milliseconds')
        if row['stable']: body+=bars({i:row['runtime_summary'][i]['median']*1000 for i in IMPL},'GPU runtime per iteration','microseconds')
        body+='</div><details><summary>Exact timings, dispersion, and phase attribution</summary><table><tr><th>Path</th><th>Cold API ms</th><th>Warm API ms</th><th>Cold command ms</th><th>Warm service ms</th><th>GPU µs</th><th>GPU MAD</th></tr>'
        for impl in IMPL:
            c=row['compile'][impl];g=row['runtime_summary'][impl]
            values=[c[m]['timers'][t]['median'] for m,t in [('cold','api_ms'),('warm','api_ms'),('cold','command_ms'),('warm','command_ms')]]+[g['median']*1000]
            body+='<tr><td>'+esc(NAMES[impl])+'</td>'+''.join(f'<td>{v:.4f}</td>' for v in values)+f'<td>{g["relative_mad"]:.2%}</td></tr>'
        body+='</table>'+stacks(row)+'<p>Phase stacks use means of disjoint instrumented intervals and tile that profile’s API total. '
        body+='They are separate observations from the lean medians. Code generation includes downstream compiler work and first-use provider/vendor initialization. '
        body+='They do not isolate pure libNVVM or NVRTC compilation. Hover each slice for its time.</p></details></section>'
    body+='<h2>Retained attempts</h2><ul>'
    for data in reversed(attempts):
        label='Smoke / calibration' if data['smoke'] else 'Full measurement'
        body+=f'<li><a href="../runs/{data["path"].parent.name}/results.json">{label} {esc(data["created"])}</a>: '+('complete' if data['complete'] else 'FAILED or incomplete')+'</li>'
    body+='</ul><p><a href="../README.md">Reproduction notes</a> · <a href="https://github.com/shader-slang/slang/issues/14737">NVVM productization issue</a></p>'
    css='body{font:16px/1.5 system-ui;color:#172b40;background:#f7f9fc;margin:28px}main{max-width:1600px;margin:auto}h1{font-size:34px}.lead{font-size:20px}a{color:#1769aa}nav{display:flex;gap:20px;flex-wrap:wrap;margin:25px 0}table{border-collapse:collapse;width:100%;background:white}th,td{padding:10px;border-bottom:1px solid #d6dfe7;text-align:left}section{margin-top:42px;border-top:2px solid #d6dfe7}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(400px,1fr));gap:16px}.chart{background:white;border:1px solid #d6dfe7;padding:12px;margin:12px 0}svg{width:100%;height:auto;font:14px system-ui}.title{font-weight:650;font-size:17px}.muted{fill:#637282;font-size:12px}summary{cursor:pointer;padding:12px 0;font-weight:600}.error{color:#a12727}code{overflow-wrap:anywhere}'
    (output/'index.html').write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>NVVM compiler investigation</title><style>'+css+'</style><main>'+body+'</main>',encoding='utf-8')
    print(output/'index.html')


if __name__=='__main__': render()
