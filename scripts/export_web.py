#!/usr/bin/env python3
"""Stage 3: small files the app needs beside the store.
web/sites.json: the bathing-water list (read from the Relate store) so the first screen renders before any query.
server/live_map.json: live feed Id -> annual-return overflow uid (matched within 75 m by prepare.py).
web/rivers.json: named rivers for the search box, with where each ends (postcodes.io) and its bounding box.
(The live status itself lives in the graph: build_store.py loads the build-time snapshot, server/live.py keeps it current.)"""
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
print('sites', len(rows), 'live map', sum(1 for l in live if l.get('overflow')))
# server/countries.json: simplified country outlines (ONS), so a tapped point far from any loaded river still says which country it is in
from shapely.geometry import shape, mapping
cj = {}
for f in json.load(open(os.path.join(ROOT, 'data', 'raw', 'countries.geojson')))['features']:
    g = shape(f['geometry']).simplify(0.005, preserve_topology=True)
    polys = [g] if g.geom_type == 'Polygon' else list(g.geoms)
    cj[f['properties']['CTRY23NM']] = [[[round(x, 4), round(y, 4)] for x, y in p.exterior.coords] for p in polys if p.area > 1e-5]
json.dump(cj, open(os.path.join(ROOT, 'server', 'countries.json'), 'w'), separators=(',', ':'))

# web/rivers.json: named rivers for the search box (name, where it ends, root reach, km mapped, bounding box)
import urllib.request, time
from collections import defaultdict
from queries import decode_polyline
# one entry per river: a reach joins the next reach of the same name downstream of it, so a river stays one entry across
# weirs and reservoirs while two rivers that share a name (the Derbyshire and the Yorkshire Derwent) stay apart
reach = {r['i']: r for r in s.q("MATCH (r:Reach) WHERE r.name IS NOT NULL AND r.name <> '' RETURN r.i AS i, r.name AS name, r.root AS root, r.len AS len, r.d_out AS d_out, r.line AS line, r.ctry AS ctry")}
nxt = defaultdict(list)
for l in s.q('MATCH (a:Reach)-[:FLOWS_TO]->(b:Reach) RETURN a.i AS a, b.i AS b'): nxt[l['a']].append(l['b'])
parent = {i: i for i in reach}
def find(i):
    while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
    return i
for a in reach:      # down to the next reach of the same name within 30 links (past weirs, reservoirs, braids and lock cuts)
    front, seen = list(nxt[a]), set()
    for _ in range(30):
        nf = []
        for c in front:
            if c in seen: continue
            seen.add(c)
            if c in reach and reach[c]['name'] == reach[a]['name']: parent[find(a)] = find(c); continue
            nf += nxt[c]
        front = nf
        if not front: break
groups = defaultdict(list)
for i, r in reach.items(): groups[find(i)].append(r)
riv = []
for rs in groups.values():
    name = rs[0]['name']
    if sum(x['len'] for x in rs) < 3000 or not any(x['ctry'] == 'E' for x in rs): continue
    pts = [p for x in rs for p in decode_polyline(x['line'])]
    end = min(rs, key=lambda x: x['d_out'])          # the lowest reach: where the river ends
    root = end['root']
    e = decode_polyline(end['line'])[-1]
    riv.append([name, '', root, round(sum(x['len'] for x in rs) / 1000), round(min(p[0] for p in pts), 4), round(min(p[1] for p in pts), 4),
                round(max(p[0] for p in pts), 4), round(max(p[1] for p in pts), 4), e])
def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json', 'User-Agent': 'upstream-hackathon/1.0'})
    with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)['result']
for k in range(0, len(riv), 100):        # where each river ends, as a district name (postcodes.io reverse geocoding)
    res = post('https://api.postcodes.io/postcodes', {'geolocations': [dict(longitude=x[8][0], latitude=x[8][1], radius=2000, limit=1) for x in riv[k:k + 100]]})
    for x, r in zip(riv[k:k + 100], res):
        if r['result']: x[1] = r['result'][0]['admin_district'] or ''
    time.sleep(0.2)
for x in riv:
    if not x[1]:
        try:
            with urllib.request.urlopen(urllib.request.Request('https://api.postcodes.io/outcodes?lon=%f&lat=%f&radius=25000&limit=1' % tuple(x[8]), headers={'User-Agent': 'upstream-hackathon/1.0'}), timeout=30) as r:
                o = json.load(r)['result']
            if o: x[1] = (o[0].get('admin_district') or [''])[0]
        except Exception: pass
    x.pop()
riv.sort(key=lambda x: -x[3])
json.dump(riv, open(os.path.join(ROOT, 'web', 'rivers.json'), 'w'), separators=(',', ':'))
print('rivers', len(riv), sum(1 for x in riv if x[1]), 'with a place')
