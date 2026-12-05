"""Report cache-controlled comparisons and the reduced IR cause."""
from pathlib import Path
import json,html,statistics as S,hashlib,difflib,re
HERE=Path(__file__).resolve().parent
def read(name):return json.loads((HERE/name).read_text())
def esc(s):return html.escape(str(s))
def median(rows,key):return S.median(r[key] for r in rows)
def chart(values,title):
    height=50+len(values)*42;maximum=max(values.values())
    out=f'<div class="chart"><h3>{esc(title)}</h3><svg viewBox="0 0 1100 {height}" role="img">'
    for n,(name,value) in enumerate(values.items()):
        y=12+n*42;width=value/maximum*600
        out+=f'<text x="8" y="{y+18}">{esc(name)}</text><rect x="360" y="{y}" width="{width}" height="25" fill="#1769aa"/><text x="{width+370}" y="{y+18}">{value:.3f}</text>'
    return out+f'<text x="360" y="{height-4}">milliseconds · zero baseline · lower is faster</text></svg></div>'
cache=read('cache-comparison.json')
narrow=read('narrow/results.json')
canonical=read('canonicalization/results.json')
paths=read('path-checks.json')
fresh=read('fresh-cache.json')
for row in cache.values():
    assert len(row['cold'])==9 and len(row['warm'])==15
    assert len(set(row['hashes']))==1
base=(HERE.parent/'attribution/registers_48/original.bin').read_bytes()
assert base==(HERE/'narrow/update_gep_zext.ptx').read_bytes()
before=(HERE/'narrow/original.ll').read_text();after=(HERE/'narrow/update_gep_zext.ll').read_text()
(HERE/'narrow/update-gep-zext.patch').write_text(''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile='original.ll',tofile='update_gep_zext.ll')))
names={'slang-nvvm':'Slang → NVVM','slang':'Slang → NVRTC','nvrtc':'CUDA → NVRTC'}
body='<h1>NVRTC versus NVVM: cache policy and index normalization</h1>'
body+='<p class="lead">Two contributors explain the registers-48 gap: NVRTC’s persistent backend cache, and the form of two local-array indices in Slang’s NVVM IR.</p>'
body+='<div class="notice"><strong>Correction to the earlier 6.6× comparison:</strong> default NVRTC measurements can reuse compiled backend results. Fresh processes and fresh compilation requests do not invalidate that cache. The earlier numbers remain valid observations of default behavior, but they are not a matched comparison of uncached optimizer work.</div>'
body+='<p>Separate investigation: original six authored workloads and compiler-comparison suite are unchanged. This page focuses on registers-48, RTX 4090, SM89, CUDA 13.0.48 and Slang prototype e627c299d. All measurements below are local; no suite or production compiler changes were made.</p>'
body+='<h2>1. Match the cache policy first</h2><p>Original, uninstrumented harness and compiler binaries. Three rotated rounds; three process-cold and five warm samples per configuration per round. Two warmups before warm samples. Disabled means <code>CUDA_CACHE_DISABLE=1</code> in that child process; default uses the populated normal cache. All measured PTX hashes match the original benchmark for each compiler path.</p>'
body+='<table><tr><th>Path</th><th>Default warm API ms</th><th>Cache-disabled warm API ms</th><th>Default cold API ms</th><th>Cache-disabled cold API ms</th></tr>'
for impl in names:
    body+=f'<tr><td>{esc(names[impl])}</td>'
    for cachemode,mode in [('default','warm'),('disabled','warm'),('default','cold'),('disabled','cold')]:body+=f'<td>{median(cache[impl+"-"+cachemode][mode],"api_ms"):.3f}</td>'
    body+='</tr>'
body+='</table>'
body+=chart({names[impl]+' / '+mode:median(cache[impl+'-'+mode]['warm'],'api_ms') for impl in names for mode in ['default','disabled']},'Warm API compilation: default versus disabled backend cache')
first=[s['api_ms'] for s in fresh['processes'][0]];second=[s['api_ms'] for s in fresh['processes'][1]]
body+=f'<p>A private, initially empty cache confirms persistence: first-process samples {", ".join(f"{v:.2f}" for v in first)} ms; a second fresh process using that same directory gives {", ".join(f"{v:.2f}" for v in second)} ms. Existing user caches were not cleared. The explicit NVRTC <code>--no-cache</code> control also costs {paths["no_cache_ptx"]["median_ms"]:.2f} ms inside <code>nvrtcCompileProgram</code>.</p>'
body+='<p>NVRTC caches the backend translation from frontend-generated NVVM IR to PTX/SASS. On a hit, frontend parsing still runs while backend work can be reused. The direct libNVVM route in this experiment invokes vendor compilation on every request. <a href="https://docs.nvidia.com/cuda/archive/13.0.0/nvrtc/index.html#caching-cuda-12-9">NVIDIA’s CUDA 13.0 cache contract</a>.</p>'
body+='<h2>2. The remaining IR issue is explicit zero-extension before address calculation</h2><p>Slang emits two local-array <code>getelementptr</code> instructions with narrow i32 indices. LLVM pointer indexing implicitly sign-extends narrow indices. Here both indices are unsigned remainders modulo48, so their values are provably0–47. Explicitly zero-extending them to the64-bit pointer width preserves meaning while avoiding an expensive optimizer path.</p>'
body+='<div class="columns"><div><h3>Original (one of two accesses)</h3><pre>'+esc('''%a = urem i32 %value, 48
%ptr = getelementptr [48 x float],
    [48 x float]* %local, i32 0, i32 %a''')+'</pre></div><div><h3>Reduced diagnostic change</h3><pre>'+esc('''%a = urem i32 %value, 48
%a64 = zext i32 %a to i64
%ptr = getelementptr [48 x float],
    [48 x float]* %local, i64 0, i64 %a64''')+'</pre></div></div>'
body+='<p>This is ordinary value normalization, not stronger alias or <code>inbounds</code> metadata. Both changed indices retain the same numerical value. General index lowering must preserve signedness and pointer-index width; this experiment does not authorize zero-extending arbitrary signed indices. <a href="https://releases.llvm.org/7.0.1/docs/LangRef.html#getelementptr-instruction">LLVM 7 pointer-index semantics</a>.</p>'
labels={'original':'Original Slang IR','update_gep_zext':'Zero-extend both update indices','update_gep_sext':'Sign-extend both update indices','scalar_descriptor_loads':'Scalarize buffer-descriptor loads','zext_only_53':'Zero-extend first update index only','zext_only_55':'Zero-extend second update index only'}
body+=chart({labels[k]:median(v,'nvvmCompileProgram') for k,v in narrow.items()},'Same libNVVM, same options: reduced IR controls')
body+='<p>Seven rotated samples after discarded warmups, directly replaying IR into the same libNVVM DLL. The zero-extension variant produces <strong>byte-identical PTX</strong> to the original79,537-byte program; equality is asserted during every measured replay. Unrolling, instruction sequence and runtime program are unchanged. This closes most of the remaining uncached gap without disabling unrolling.</p>'
body+='<h2>3. Which preparation pass supplies the missing form?</h2><table><tr><th>IR preparation</th><th>Subsequent libNVVM compile ms</th></tr>'
for name in ['original','mem2reg','simplifycfg','instcombine','simplify','rotate','o1','o2']:
    row=canonical[name]
    body+=f'<tr><td>{esc(name)}</td><td>{row.get("vendor_compile_median_ms",float("nan")):.3f}</td></tr>'
body+='</table><p>LLVM14 <code>instcombine</code> alone supplies the useful zero-extension form. Mem2reg and CFG simplification alone do not help. The reduced two-index edit demonstrates that a full optimizer pipeline is not required for this particular gain. O1/O2 were exploratory controls; unsupported post-LLVM7 attributes were removed before vendor replay. These are vendor-call timings only, not end-to-end speedups including an external opt.exe process.</p>'
body+='<p>Other tested changes—bounded arithmetic flags, local alignment, kernel nounwind, removing invariant-load tags, explicit sign extension, scalar descriptor loads, and the earlier local-GEP inbounds control—do not reproduce the zero-extension benefit. The full input and exact diff are linked below.</p>'
body+='<h2>4. What we can and cannot see in NVRTC</h2><p>Supported NVRTC LTO export yielded opaque NVIDIA containers (frontend3,168bytes; optimized16,776bytes). LLVM14’s disassembler rejects them because they are not LLVM bitcode. Thus there is no claimed textual diff against NVRTC’s private optimizer input.</p>'
body+='<table><tr><th>NVRTC mode, cache disabled</th><th>Compile-call median ms</th></tr>'
for name,row in paths.items():body+=f'<tr><td>{esc(name)}</td><td>{row["median_ms"]:.3f}</td></tr>'
body+='</table><p>LTO frontend export and pre-optimized LTO export expose separate public pipeline modes. They show that NVRTC also spends substantial time optimizing this workload when caching is disabled, but are not additive slices of the normal PTX path: LTO implies relocatable code and changes the pipeline. CUDA’s final PTX also uses unsigned address scaling where appropriate; that does not prove the exact private LLVM input.</p>'
body+='<h2>Conclusion</h2><p>The evidence supports two specific actions for future implementation: measure uncached compilation separately from cache-hit latency, and investigate typed pointer-width normalization of NVVM element indices. For this shader, two explicit zero extensions cut vendor compilation by roughly57% with identical PTX. We have not proved which proprietary NVVM analysis/pass consumes the saved time, nor inspected NVRTC’s hidden IR. No blanket unroll policy or production fix was introduced.</p>'
body+='<p>The relevant provider function is <code>_emitSequentialElementPointer</code> in <code>source/slang-llvm-nvvm/slang-llvm-nvvm.cpp</code>: it passes the existing integer index directly to LLVM CreateGEP. Any implementation should establish index signedness/range before entering that untyped provider API and cover negative indices as well as unsigned values.</p>'
body+='<h2>Raw evidence and reproduction</h2><p><a href="README.md">Commands and provenance</a> · <a href="cache-comparison.json">Matched cache samples</a> · <a href="fresh-cache.json">Fresh cache proof</a> · <a href="narrow/results.json">Reduced IR samples</a> · <a href="narrow/update-gep-zext.patch">Exact two-index diff</a> · <a href="narrow/original.ll">Original IR</a> · <a href="narrow/update_gep_zext.ll">Normalized IR</a> · <a href="canonicalization/results.json">Pass controls</a> · <a href="path-checks.json">NVRTC pipeline controls</a> · <a href="llvm-dis.log">LTO inspection limit</a> · <a href="../attribution/index.html">Earlier phase attribution</a> · <a href="../report/index.html">Six-workload report</a></p>'
css='body{font:16px/1.5 system-ui;background:#f7f9fc;color:#172b40;margin:32px}main{max-width:1450px;margin:auto}h1{font-size:34px}.lead{font-size:22px}h2{margin-top:38px}a{color:#1769aa}table{width:100%;border-collapse:collapse;background:white}td,th{text-align:left;padding:10px;border-bottom:1px solid #d6dfe7}.chart{background:white;border:1px solid #d6dfe7;padding:18px;margin:22px 0}svg{width:100%;font:15px system-ui}.notice{background:#fff3ce;padding:18px;border-left:5px solid #b77900}.columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(400px,1fr));gap:24px}pre{background:#e8eef5;padding:16px;overflow:auto}'
(HERE/'index.html').write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>NVRTC / NVVM IR comparison</title><style>'+css+'</style><main>'+body+'</main>',encoding='utf-8')
print(HERE/'index.html')
