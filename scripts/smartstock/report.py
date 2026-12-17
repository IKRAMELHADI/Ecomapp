"""Validate pairings and render reproducible SVG figures from measured data."""
import csv
import hashlib
import json
from pathlib import Path
import statistics as stats
import sys

ROOT=Path(__file__).resolve().parents[2]
ART=ROOT/'docs/preuves/validation'
OUT=ROOT/'docs/assets/smartstock'
OUT.mkdir(exist_ok=True,parents=True)
src=Path(sys.argv[1]) if len(sys.argv)>1 else ART/'smartstock_benchmark.csv'
data=src.read_bytes()
rows=[{k:v if k in ('scenario','strategy') else float(v) if '.' in v else int(v)
       for k,v in row.items()} for row in csv.DictReader(data.decode().splitlines())]
names=dict(uniform="Uniforme",hotspot="Concentrée",uneven="Déséquilibre",scarcity="Pénurie",critical="Seuil critique",scale="Montée en charge")
types=['FIRST_FIT','MAX_AVAILABLE','SMARTSTOCK']
assert len(rows)==540
summary=[]
for n in (1000,10000,100000):
    for scenario,title in names.items():
        group=[r for r in rows if r['n']==n and r['scenario']==scenario]
        assert len(group)==30
        for seed in range(10):
            run=[r for r in group if r['seed']==seed]
            assert {r['strategy'] for r in run}==set(types) and len({r['initial_available'] for r in run})==1
            assert all(r['accepted']+r['rejected']==n and 0<=r['p50_ns']<=r['p95_ns']<=r['p99_ns'] for r in run)
        for strategy in types:
            sample=sorted([r for r in group if r['strategy']==strategy],key=lambda x:x['seed'])
            stats_row={k:round(stats.mean(r[k] for r in sample),6) for k in sample[0] if k not in ('strategy','scenario','seed','n')}
            stats_row['sd_pct']=round(stats.stdev(r['success_pct'] for r in sample),5)
            summary.append(dict(n=n,scenario=scenario,label=title,strategy=strategy,**stats_row))
(ART/'smartstock_benchmark.csv').write_bytes(data)
(ART/'smartstock_benchmark.json').write_text(json.dumps(dict(synthetic=True,seed_count=10,weights=[.30,.15,.15,.15,.10,.15],
    threshold=.20,csv_sha256=hashlib.sha256(data).hexdigest(),summary=summary,runs=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
for metric,title in [('success_pct','Demandes satisfaites (%)'),('critical_crossings','Franchissements critiques'),('p95_ns','Latence du moteur p95 (ns)'),('cv','Dispersion finale (CV)')]:
    lines=['<svg xmlns="http://www.w3.org/2000/svg" width="920" height="640" viewBox="0 0 920 640">',
           '<rect width="920" height="640" fill="#f3f8f6" rx="18"/>',
           '<g font-family="Arial,sans-serif" fill="#103c39" font-size="15">',
           f'<text x="30" y="46" font-size="24" font-weight="bold">{title}</text>',
           '<text x="30" y="75">100 000 demandes synthétiques · moyenne de 10 graines</text>']
    colors=['#829caa','#3274bd','#08775f']
    for i,typ in enumerate(types):
        lines.append(f'<text x="{30+i*245}" y="110" fill="{colors[i]}" font-weight="bold">{typ}</text>')
    subset=[r for r in summary if r['n']==100000]
    limit=100 if metric=='success_pct' else max(r[metric] for r in subset) or 1
    for i,r in enumerate(subset):
        y=138+81*(i//3)+20*(i%3)
        if i%3==0:
            lines.append(f'<text x="30" y="{y+30}">{r["label"]}</text>')
        width=r[metric]*590/limit
        lines.append(f'<rect x="193" y="{y}" width="{width:.2f}" height="13" rx="3" fill="{colors[i%3]}"/>')
        lines.append(f'<text x="{203+width:.2f}" y="{y+12}">{r[metric]:.3f}</text>')
    (OUT/(metric+'.svg')).write_text('\n'.join(lines+['</g></svg>'])+'\n',encoding='utf8')
