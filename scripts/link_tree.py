#!/usr/bin/env python3
"""Stage 2a: join side channels to the river they leave, give the river graph a spanning tree, and mark which country
each reach is in.

Side channels: a mill stream or backwater that leaves a river is often drawn starting a few metres from it, with no link,
so nothing upstream of the split reaches it (the Castle Mill Stream through Oxford starts 60 m from the Thames).
A reach with nothing flowing into it whose start is within SPLIT_M of a river at least 10 times bigger, and whose route
to the sea is within ROUTE_M of the river's own from that point (so it rejoins the same river, not another catchment),
gets a FLOWS_TO {repair: 'split'} link from that river. Canals and lake centrelines are left alone.

(:Reach)-[:MAIN]->(:Reach): each reach's link on its longest route to the end of the network (the sea, for most rivers).
(:Reach)-[:SIDE]->(:Reach): every other FLOWS_TO link (side channels, braids, splits).
A path pattern over MAIN has one path per reach, so the upstream walk (server/walk.py) is one statement that cannot blow up.
Reach.up_km: length of river above the reach along MAIN (how big a river it is; the app prefers big rivers when a tap is
  ambiguous). Reach.root: the reach where its MAIN route ends (which river system it belongs to).
Reach.ctry: E, W or S, from the ONS country boundaries (data/raw/countries.geojson). The overflow data is England's only.
Run: python scripts/link_tree.py [store]"""
import os, sys, json, time, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
from queries import Store
from shapely.geometry import shape, Point
from shapely.prepared import prep
ROOT = os.path.join(os.path.dirname(__file__), '..')
s = Store(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'store', 'upstream.rl'), read_only=False)
q = s.q
t0 = time.time()
q('MATCH ()-[m:MAIN]->() DELETE m'); q('MATCH ()-[m:SIDE]->() DELETE m'); q("MATCH ()-[f:FLOWS_TO {repair: 'split'}]->() DELETE f")
reach = {r['i']: r for r in q('MATCH (r:Reach) RETURN r.i AS i, r.len AS len, r.d_out AS d_out, r.form AS form, r.loc.longitude AS lon, r.loc.latitude AS lat')}
links = q('MATCH (a:Reach)-[:FLOWS_TO]->(b:Reach) RETURN a.i AS a, b.i AS b')


def tree(links):
    best = {}
    for l in links:
        b = reach[l['b']]; k = (b['len'] + b['d_out'], -l['b'])
        if l['a'] not in best or k > best[l['a']][0]: best[l['a']] = (k, l['b'])
    main = {a: v[1] for a, v in best.items()}
    return main, up_along(main)


def up_along(main):
    """Length of river above each reach along MAIN, summed in tree order (a reach after everything that flows into it;
    d_out order is not enough, because a MAIN link can lead to a reach with a longer route to the sea)."""
    up = {i: r['len'] for i, r in reach.items()}
    indeg = collections.Counter(main.values())
    todo = [i for i in reach if indeg[i] == 0]
    while todo:
        i = todo.pop()
        if i in main:
            j = main[i]; up[j] += up[i]; indeg[j] -= 1
            if indeg[j] == 0: todo.append(j)
    return up


# ---- side channels that start beside a bigger river ----
from shapely.geometry import LineString
from shapely.strtree import STRtree
import math
from queries import decode_polyline, nearest_on_line
SPLIT_M = 75
ROUTE_M = 3000
_, up0 = tree(links)
has_in = {l['b'] for l in links}
down = {}
for l in links: down.setdefault(l['a'], []).append(l['b'])
geo = {r['i']: decode_polyline(r['line']) for r in q('MATCH (r:Reach) RETURN r.i AS i, r.line AS line')}
ids = list(geo); lines = [LineString(geo[i]) if len(geo[i]) > 1 else LineString(geo[i] * 2) for i in ids]
tree_idx = STRtree(lines)
def downstream(a, limit=20000):
    seen, st = {a}, [a]
    while st and len(seen) < limit:
        for b in down.get(st.pop(), []):
            if b not in seen: seen.add(b); st.append(b)
    return seen
added = []
for i in ids:
    if i in has_in or reach[i]['d_out'] < 0 or reach[i]['form'] in ('canal', 'lake'): continue
    lon, lat = geo[i][0]
    best = None
    for k in tree_idx.query(Point(lon, lat).buffer(SPLIT_M / 70000)):
        j = ids[k]
        if j == i or reach[j]['d_out'] < 0 or reach[j]['form'] in ('canal', 'lake') or up0[j] < 10 * up0[i] or up0[j] < 20000: continue
        d, along, _ = nearest_on_line(geo[j], lon, lat)
        route_here = reach[j]['d_out'] + reach[j]['len'] * (1 - along)
        if abs(reach[i]['d_out'] + reach[i]['len'] - route_here) > ROUTE_M: continue
        if d <= SPLIT_M and (best is None or d < best[0]): best = (d, j)
    if best and best[1] not in downstream(i):
        added.append([best[1], i])
for a, b in added:
    q("MATCH (a:Reach {i: $a}), (b:Reach {i: $b}) CREATE (a)-[:FLOWS_TO {repair: 'split'}]->(b)", a=a, b=b)
    links.append({'a': a, 'b': b}); down.setdefault(a, []).append(b)
print('side channels joined to the river they leave:', len(added), file=sys.stderr)
# d_out stays as built: a joined channel's route to the sea is within ROUTE_M of the river's, so distances along the
# river change by at most that much, and only for walks that cross a joined split.
best = {}
for l in links:
    b = reach[l['b']]; k = (b['len'] + b['d_out'], -l['b'])
    if l['a'] not in best or k > best[l['a']][0]: best[l['a']] = (k, l['b'])
main = {a: v[1] for a, v in best.items()}
# reaches with no route to the sea (d_out -1) can sit on loops: drop any MAIN link that closes one
state = {}
for a0 in list(main):
    path, a = [], a0
    while a in main and a not in state:
        state[a] = 1; path.append(a); a = main[a]
        if state.get(a) == 1: main.pop(path[-1]); break
    for p in path: state[p] = 2
side = [[l['a'], l['b']] for l in links if main.get(l['a']) != l['b']]
for rel, L in (('MAIN', [[a, b] for a, b in main.items()]), ('SIDE', side)):
    for k in range(0, len(L), 5000):
        q(f'UNWIND $p AS p MATCH (a:Reach {{i: p[0]}}), (b:Reach {{i: p[1]}}) CREATE (a)-[:{rel}]->(b)', p=L[k:k + 5000])
# river above each reach along MAIN, and the end of its MAIN route
up = up_along(main)
root = {}
for i in reach:
    path, a = [], i
    while a in main and a not in root: path.append(a); a = main[a]
    r = root.get(a, a)
    for p in path: root[p] = r
    root[a] = r
shapes = {f['properties']['CTRY23NM']: prep(shape(f['geometry'])) for f in json.load(open(os.path.join(ROOT, 'data', 'raw', 'countries.geojson')))['features']}
raw = {f['properties']['CTRY23NM']: shape(f['geometry']) for f in json.load(open(os.path.join(ROOT, 'data', 'raw', 'countries.geojson')))['features']}
code = {'England': 'E', 'Wales': 'W', 'Scotland': 'S', 'Northern Ireland': 'N'}
def ctry(lon, lat):
    p = Point(lon, lat)
    for n, g in shapes.items():
        if g.contains(p): return code[n]
    return code[min(raw, key=lambda n: raw[n].distance(p))]      # estuary and sea reaches: the nearest country
rows = [[i, round(up[i] / 1000, 1), root[i], ctry(r['lon'], r['lat'])] for i, r in reach.items()]
for k in range(0, len(rows), 5000):
    q('UNWIND $p AS p MATCH (r:Reach {i: p[0]}) SET r.up_km = p[1], r.root = p[2], r.ctry = p[3]', p=rows[k:k + 5000])
s.conn.close()
from collections import Counter
print('MAIN', len(main), 'SIDE', len(side), 'countries', dict(Counter(r[3] for r in rows)), round(time.time() - t0, 1), 's', file=sys.stderr)
