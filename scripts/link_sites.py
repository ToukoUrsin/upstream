#!/usr/bin/env python3
"""Stage 2b: write the walk's answer back into the graph as DRAINS_TO edges, so an agent can ask one-hop questions.
For every bathing water: (:Overflow)-[:DRAINS_TO {river_m, direct}]->(:BathingWater) for each overflow within 25 km of
river upstream (the app's default distance) (the same walk the app runs, server/walk.py), plus outfalls straight into the sea or estuary within 2 km.
'Which swim spots have an overflow spilling upstream right now?' is then
  MATCH (o:Overflow {status: 1})-[:DRAINS_TO]->(b:BathingWater) RETURN b.name, count(o)"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
from queries import Store
ROOT = os.path.join(os.path.dirname(__file__), '..')
CAP = 25000
s = Store(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'store', 'upstream.rl'), read_only=False)
t0 = time.time(); rows = []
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
