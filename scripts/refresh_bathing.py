#!/usr/bin/env python3
"""Refresh the bathing water classifications in the store from the Environment Agency (they publish each year's in
November). Re-downloads data/raw/bathing_waters.json and sets BathingWater.classification; run export_web.py after it.
python scripts/refresh_bathing.py [--dry]"""
import json, os, sys, urllib.request, collections
import relate
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
RAW = os.path.join(ROOT, 'data', 'raw', 'bathing_waters.json')
props = 'name,eubwidNotation,type.label,samplingPoint.lat,samplingPoint.long,samplingPoint.easting,samplingPoint.northing,latestComplianceAssessment.complianceClassification.name,yearDesignated.label,district.label'
url = 'https://environment.data.gov.uk/doc/bathing-water.json?_pageSize=700&_properties=' + props
items = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'upstream-hackathon/1.0'}), timeout=120))['result']['items']
v = lambda x: x.get('_value') if isinstance(x, dict) else x
new = {}
for b in items:
    lca = b.get('latestComplianceAssessment') or {}
    cc = lca.get('complianceClassification') if isinstance(lca, dict) else None
    new[b.get('eubwidNotation')] = (v(cc.get('name')) if isinstance(cc, dict) else v(cc)) if cc else None
conn = relate.connect(os.path.join(ROOT, 'store', 'upstream.rl'), read_only='--dry' in sys.argv)
old = {r['id']: (r['c'], r['k']) for r in conn.execute('MATCH (b:BathingWater) RETURN b.id AS id, b.classification AS c, b.kind AS k', {}).fetchall()}
changed = [(i, old[i][0], new[i], old[i][1]) for i in old if i in new and new[i] != old[i][0]]
print('sites', len(old), 'in EA list', sum(i in new for i in old), 'changed', len(changed), collections.Counter(k for *_, k in changed))
for c in changed[:60]: print(' ', *c)
if '--dry' in sys.argv: sys.stdout.flush(); os._exit(0)
conn.execute('UNWIND $rows AS r MATCH (b:BathingWater {id: r.id}) SET b.classification = r.c', {'rows': [dict(id=i, c=n) for i, _, n, _ in changed]})
json.dump(items, open(RAW, 'w'))
print('written'); sys.stdout.flush(); os._exit(0)
