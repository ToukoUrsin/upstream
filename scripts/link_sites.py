#!/usr/bin/env python3
"""Stage 2b: write the walk's answer back into the graph as DRAINS_TO edges, so an agent can ask one-hop questions.
For every bathing water: (:Overflow)-[:DRAINS_TO {river_m, direct}]->(:BathingWater) for each overflow within 25 km of
river upstream (the app's default distance) (the same walk the app runs, server/walk.py), plus outfalls straight into the sea or estuary within 2 km.
'Which swim spots have an overflow spilling upstream right now?' is then
  MATCH (o:Overflow {status: 1})-[:DRAINS_TO]->(b:BathingWater) RETURN b.name, count(o)"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
import math
from queries import Store, decode_polyline
ROOT = os.path.join(os.path.dirname(__file__), '..')
CAP = 25000
s = Store(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'store', 'upstream.rl'), read_only=False)
t0 = time.time(); rows = []
# estuary sites: the rivers that end within 3 km (the sampling point is often snapped to a side stream: Exmouth sits on
# Littleham Brook, a kilometre from the end of the Exe), the same rule as coastal sites (scripts/prepare.py)
s.q("MATCH (b:BathingWater {kind: 'estuary'})-[n:NEAR_MOUTH]->() DELETE n")
ends = [(r['i'], decode_polyline(r['line'])[-1]) for r in s.q('MATCH (r:Reach {sea: true}) WHERE NOT (r)-[:FLOWS_TO]->() RETURN r.i AS i, r.line AS line')]
nm = []
for x in s.sites():
    if x['kind'] != 'estuary': continue
    k = math.cos(math.radians(x['lat']))
    nm += [dict(id=x['id'], i=i) for i, e in ends if math.hypot((e[0] - x['lon']) * 111320 * k, (e[1] - x['lat']) * 110540) <= 3000]
s.q('UNWIND $rows AS r MATCH (b:BathingWater {id: r.id}), (m:Reach {i: r.i}) CREATE (b)-[:NEAR_MOUTH]->(m)', rows=nm)
print('estuary mouth links', len(nm), file=sys.stderr)
s.q('MATCH ()-[d:DRAINS_TO]->() DELETE d')
for x in s.sites():
    up = s.upstream(x, CAP)
    rows += [dict(uid=u, id=x['id'], m=float(m), d=False) for u, m in up.items()]
    if x['kind'] in ('coast', 'estuary'):
        rows += [dict(uid=u, id=x['id'], m=0.0, d=True) for u in s.direct(x, 2000) if u not in up]
for k in range(0, len(rows), 5000):
    s.q('UNWIND $rows AS r MATCH (o:Overflow {uid: r.uid}), (b:BathingWater {id: r.id}) CREATE (o)-[:DRAINS_TO {river_m: r.m, direct: r.d}]->(b)', rows=rows[k:k + 5000])
s.conn.close()
print('DRAINS_TO', len(rows), round(time.time() - t0, 1), 's', file=sys.stderr)
