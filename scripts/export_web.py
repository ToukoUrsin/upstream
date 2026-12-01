#!/usr/bin/env python3
"""Stage 3: small files the app needs beside the store.
web/sites.json: the bathing-water list (read from the Relate store) so the first screen renders before any query.
server/live_map.json: live feed Id -> annual-return overflow uid (matched within 75 m by prepare.py).
server/live_snapshot.json: the live status at build time, used until the first live refresh succeeds."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
from queries import Store
ROOT = os.path.join(os.path.dirname(__file__), '..')
s = Store(os.path.join(ROOT, 'store', 'upstream.rl'))
order = {'river': 0, 'lake': 1, 'estuary': 2, 'coast': 3}
sites = sorted(s.sites(), key=lambda x: (order[x['kind']], x['name']))
import re
raw = json.load(open(os.path.join(ROOT, 'data', 'raw', 'bathing_waters.json')))
cls_year = {}
for b in raw:
    m = re.search(r'/year/(\d{4})', str((b.get('latestComplianceAssessment') or {}).get('_about', '')))
    if m: cls_year[b.get('eubwidNotation')] = int(m.group(1))
rows = [dict(id=x['id'], name=x['name'], kind=x['kind'], cls=x['classification'], cls_year=cls_year.get(x['id']), district=x['district'], lon=round(x['lon'], 5), lat=round(x['lat'], 5),
             river=x['river'] or None, on_network=x['reach'] is not None or x['mouths'] > 0) for x in sites]
json.dump(rows, open(os.path.join(ROOT, 'web', 'sites.json'), 'w'), separators=(',', ':'))
live = json.load(open(os.path.join(ROOT, 'data', 'build', 'live.json')))
meta = json.load(open(os.path.join(ROOT, 'data', 'build', 'meta.json')))
ovf_uids = [o['uid'] for o in json.load(open(os.path.join(ROOT, 'data', 'build', 'overflows.json')))]
json.dump({**{u: u for u in ovf_uids}, **{l['id']: l['overflow'] for l in live if l.get('overflow') and l.get('id')}}, open(os.path.join(ROOT, 'server', 'live_map.json'), 'w'), separators=(',', ':'))
snap = {l['overflow']: [l['status'], l['status_start'], l['last_end']] for l in live if l.get('overflow')}
json.dump({'fetched': meta['live_fetched'], 'status': snap}, open(os.path.join(ROOT, 'server', 'live_snapshot.json'), 'w'), separators=(',', ':'))
print('sites', len(rows), 'live map', len(snap))
