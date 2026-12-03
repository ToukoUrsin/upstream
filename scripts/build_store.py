#!/usr/bin/env python3
"""Stage 2: load data/build/*.json into the Relate store store/upstream.rl.

Graph model
  (:Reach {i, name, form, len, d_out, sea, loc: point, line: encoded polyline})-[:FLOWS_TO]->(:Reach)
  (:Overflow {uid, site, company, receiving, spills, hours, edm_pct, loc: point})-[:SPILLS_INTO {snap_m, along}]->(:Reach)
  (:BathingWater {id, name, kind, classification, district, loc: point})-[:SAMPLED_AT {snap_m, along}]->(:Reach)   inland sites
  (:BathingWater)-[:NEAR_MOUTH]->(:Reach)                                                                       coastal sites: river mouths within 3 km
  (:Overflow)-[:LISTED_FOR]->(:BathingWater)    the link the water company declared in its 2025 return
  (:Company {name})-[:OPERATES]->(:Overflow)
Only river systems that hold at least one overflow or bathing water are loaded (that drops most of Scotland)."""
import json, os, sys, time, collections, shutil
import relate
ROOT = os.path.join(os.path.dirname(__file__), '..')
B = os.path.join(ROOT, 'data', 'build')
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'store', 'upstream.rl')
ld = lambda n: json.load(open(os.path.join(B, n + '.json')))
reaches, flows, ovf, bws = ld('reaches'), ld('flows'), ld('overflows'), ld('bathing')

# keep only river systems (weakly connected components) that matter
parent = list(range(len(reaches)))
def find(x):
    while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
    return x
for a, b in flows:
    ra, rb = find(a), find(b)
    if ra != rb: parent[ra] = rb
keep_roots = set()
for o in ovf:
    if o.get('reach') is not None: keep_roots.add(find(o['reach']))
for b in bws:
    if b.get('reach') is not None: keep_roots.add(find(b['reach']))
    for m in b.get('mouths') or []: keep_roots.add(find(m))
keep = {r['i'] for r in reaches if find(r['i']) in keep_roots}
print('reaches kept', len(keep), 'of', len(reaches), file=sys.stderr)

def polyline(flat):
    """Google encoded polyline (precision 5) of a flat [lon, lat, ...] list: about 6x smaller than a float list."""
    out, plat, plon = [], 0, 0
    for k in range(0, len(flat), 2):
        lat, lon = int(round(flat[k + 1] * 1e5)), int(round(flat[k] * 1e5))
        for v in (lat - plat, lon - plon):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20: out.append(chr((0x20 | (v & 0x1f)) + 63)); v >>= 5
            out.append(chr(v + 63))
        plat, plon = lat, lon
    return ''.join(out)

if os.path.exists(OUT): os.remove(OUT)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
t0 = time.time()
conn = relate.connect(OUT)
def run(q, p=None): return conn.execute(q, p or {}).fetchall()
def batched(q, rows, n=5000):
    for k in range(0, len(rows), n):
        run(q, {'rows': rows[k:k + n]})

run('CREATE CONSTRAINT reach_i IF NOT EXISTS FOR (r:Reach) REQUIRE r.i IS UNIQUE')
run('CREATE CONSTRAINT ovf_uid IF NOT EXISTS FOR (o:Overflow) REQUIRE o.uid IS UNIQUE')
run('CREATE CONSTRAINT bw_id IF NOT EXISTS FOR (b:BathingWater) REQUIRE b.id IS UNIQUE')

rows = [dict(i=r['i'], name=r['name'], form=r['form'], len=r['len'], d_out=r['d_out'], sea=r['ends_at_sea'], lon=r['lon'], lat=r['lat'], geom=polyline(r['geom']))
        for r in reaches if r['i'] in keep]
batched('UNWIND $rows AS r CREATE (:Reach {i: r.i, name: r.name, form: r.form, len: r.len, d_out: r.d_out, sea: r.sea, '
        'loc: point({longitude: r.lon, latitude: r.lat}), line: r.geom})', rows)
print('reaches', time.time() - t0, file=sys.stderr)
fl = [[a, b] for a, b in flows if a in keep]
batched('UNWIND $rows AS p MATCH (a:Reach {i: p[0]}), (b:Reach {i: p[1]}) CREATE (a)-[:FLOWS_TO]->(b)', fl, 10000)
print('flows', len(fl), time.time() - t0, file=sys.stderr)

orow = [dict(uid=o['uid'], site=o['site'], company=o['company'], receiving=o['receiving'] or '', spills=o['spills'], hours=o['hours'],
             edm_pct=o['edm_pct'], lon=o['lon'], lat=o['lat']) for o in ovf if o['lon'] is not None]
batched('UNWIND $rows AS o CREATE (:Overflow {uid: o.uid, site: o.site, company: o.company, receiving: o.receiving, spills: o.spills, '
        'hours: o.hours, edm_pct: o.edm_pct, loc: point({longitude: o.lon, latitude: o.lat})})', orow)
run('UNWIND $names AS n CREATE (:Company {name: n})', {'names': sorted({o['company'] for o in orow if o['company']})})
run('MATCH (c:Company), (o:Overflow) WHERE o.company = c.name CREATE (c)-[:OPERATES]->(o)')
srow = [dict(uid=o['uid'], reach=o['reach'], snap_m=o['snap_m'], along=o['along']) for o in ovf if o.get('reach') is not None]
batched('UNWIND $rows AS s MATCH (o:Overflow {uid: s.uid}), (r:Reach {i: s.reach}) CREATE (o)-[:SPILLS_INTO {snap_m: s.snap_m, along: s.along}]->(r)', srow)
print('overflows', len(orow), 'snapped', len(srow), time.time() - t0, file=sys.stderr)

brow = [dict(id=b['id'], name=b['name'], kind=b['kind'], cls=b['classification'], district=b['district'], lon=b['lon'], lat=b['lat']) for b in bws]
batched('UNWIND $rows AS b CREATE (:BathingWater {id: b.id, name: b.name, kind: b.kind, classification: b.cls, district: b.district, '
        'loc: point({longitude: b.lon, latitude: b.lat})})', brow)
sa = [dict(id=b['id'], reach=b['reach'], snap_m=b.get('snap_m'), along=b.get('along')) for b in bws if b.get('reach') is not None]
batched('UNWIND $rows AS s MATCH (b:BathingWater {id: s.id}), (r:Reach {i: s.reach}) CREATE (b)-[:SAMPLED_AT {snap_m: s.snap_m, along: s.along}]->(r)', sa)
nm = [dict(id=b['id'], reach=m) for b in bws for m in (b.get('mouths') or [])]
batched('UNWIND $rows AS s MATCH (b:BathingWater {id: s.id}), (r:Reach {i: s.reach}) CREATE (b)-[:NEAR_MOUTH]->(r)', nm)
byname = collections.defaultdict(list)
for b in bws: byname[(b['name'] or '').lower().strip()].append(b['id'])
lf = [dict(uid=o['uid'], id=i) for o in ovf for n in o['official_bw'] for i in byname.get(n.lower().strip(), [])]
batched('UNWIND $rows AS s MATCH (o:Overflow {uid: s.uid}), (b:BathingWater {id: s.id}) CREATE (o)-[:LISTED_FOR]->(b)', lf)
# live status at build time (the server keeps it current: see server/live.py)
meta = json.load(open(os.path.join(B, 'meta.json')))
live = [dict(uid=l['overflow'], s=l['status'], since=l['status_start'], end=l['last_end']) for l in ld('live') if l.get('overflow')]
for k in range(0, len(live), 5000):
    run('UNWIND $rows AS r MATCH (o:Overflow {uid: r.uid}) SET o.status = r.s, o.status_since = r.since, o.last_end = r.end, o.checked = $t',
        {'rows': live[k:k + 5000], 't': meta['live_fetched']})
run('UNWIND $rows AS r WITH r WHERE r.s = 1 AND r.since IS NOT NULL MATCH (o:Overflow {uid: r.uid}) '
    'CREATE (o)-[:HAD]->(:Spill {uid: r.uid, start: r.since, first_seen: $t})', {'rows': live, 't': meta['live_fetched']})
run('CREATE (:FeedRun {at: $t, sources: $n, changed: $c, note: "snapshot at build time"})', {'t': meta['live_fetched'], 'n': 9, 'c': len(live)})
run('CREATE POINT INDEX ovf_loc IF NOT EXISTS FOR (o:Overflow) ON (o.loc)')
run('CREATE POINT INDEX bw_loc IF NOT EXISTS FOR (b:BathingWater) ON (b.loc)')
run('CREATE POINT INDEX reach_loc IF NOT EXISTS FOR (r:Reach) ON (r.loc)')
# names of swim spots and overflows (not every river reach: that index would cost the 512 MB server ~140 MB)
run("CREATE FULLTEXT INDEX names IF NOT EXISTS FOR (n:BathingWater|Overflow) ON EACH [n.name, n.site, n.receiving, n.district]")
print('bathing', len(brow), 'sampled', len(sa), 'mouth links', len(nm), 'listed_for', len(lf), time.time() - t0, file=sys.stderr)
conn.close()
print('store', OUT, os.path.getsize(OUT), 'bytes', time.time() - t0, file=sys.stderr)
