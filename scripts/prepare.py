#!/usr/bin/env python3
"""Stage 1: turn the raw public data into clean node/edge tables (data/build/*.json).
Rivers: OS Open Rivers links -> Reach nodes, FLOWS_TO edges following flow direction.
Overflows: EA storm overflow returns 2025 + live company status, snapped to the nearest reach.
Bathing waters: EA designated sites, snapped to a reach (rivers, lakes, estuaries) or to river mouths (coast)."""
import json, os, re, sqlite3, struct, math, sys, collections
from shapely import wkb
from shapely.strtree import STRtree
from shapely.geometry import LineString, Point
from pyproj import Transformer
ROOT = os.path.join(os.path.dirname(__file__), '..')
RAW = os.path.join(ROOT, 'data', 'raw'); OUT = os.path.join(ROOT, 'data', 'build')
os.makedirs(OUT, exist_ok=True)
to_wgs = Transformer.from_crs(27700, 4326, always_xy=True).transform
to_bng = Transformer.from_crs(4326, 27700, always_xy=True).transform
SNAP_OVERFLOW_M = 250   # outfall -> river reach
SNAP_BATHING_M = 500    # river bathing water -> reach
SNAP_WIDE_M = 2000     # lakes and estuaries: the centreline can be far from the sampling point
COAST_MOUTH_M = 3000    # coastal bathing water -> river mouths within this distance

def gpkg_geom(b):
    flags = b[3]; env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    return wkb.loads(bytes(b[8 + env:]))

# ---------- rivers ----------
c = sqlite3.connect(os.path.join(RAW, 'oprvrs_gb.gpkg'))
links = []
for fid, g, lid, fd, length, form, name, alt, s, e in c.execute('select fid, geometry, id, flow_direction, length, form, watercourse_name, watercourse_name_alternative, start_node, end_node from watercourse_link'):
    geom = gpkg_geom(g)
    if fd == 'in opposite direction': s, e = e, s; geom = geom.reverse()
    if name and alt and name.startswith('Afon '): name = alt   # English name for rivers that cross into England (Afon Hafren -> River Severn)
    links.append(dict(i=len(links), id=lid, s=s, e=e, len=length or geom.length, form=form, name=name or alt or '', geom=geom))
outlets = {nid for nid, cat in c.execute("select id, hydro_node_category from hydro_node") if cat == 'outlet'}
# ---------- network repair ----------
# OS Open Rivers has breaks: links digitised against the flow (two links of one river ending at a node, none leaving it)
# and small gaps where a river's last link stops short of the next one. Unrepaired, everything above a break looks cut off
# from the water below it. Two conservative fixes, repeated until nothing changes:
# 1) at a node where 2+ links end and none start, reverse the one link that shares its name with another link ending
#    there and whose far end joins a route to the sea (the shortest such route);
# 2) join a dead end (no outflow, not an outlet) to the start of the nearest link within REPAIR_GAP_M that reaches the sea;
# 3) at a node where 2+ links start, reverse a same-named one that dead-ends with no way on (a side channel drawn backwards);
# 4) an inland 'outlet' (the Thames has one in Oxford) where a same-named link starts within REPAIR_GAP_M: join them;
# 5) a link with nothing flowing in whose start lies within DIV_M of a same-named river's line: a side channel fed by it.
# Every join is checked not to make a loop.
import heapq
REPAIR_GAP_M = 150
DIV_M = 75              # a channel starting this close to a same-named river's line is a side channel of it
bridges = []; reversed_ids = []; false_outlets = set(); n_div = 0
DBG = int(os.environ.get('DBG', -1))
def reaches_down(a, b, limit=20000):
    """True if b is reachable from a going downstream (so an edge b -> a would make a loop)."""
    st = [a]; seen = {a}
    while st and len(seen) < limit:
        x = st.pop()
        if x == b: return True
        for y in dn[x]:
            if y not in seen: seen.add(y); st.append(y)
    return False
def sea_routes():
    bs = collections.defaultdict(list)
    for L in links: bs[L['s']].append(L['i'])
    dn = collections.defaultdict(list); ug = collections.defaultdict(list)
    for L in links:
        for j in bs.get(L['e'], []):
            if j != L['i']: dn[L['i']].append(j); ug[j].append(L['i'])
    for a, b in bridges: dn[a].append(b); ug[b].append(a)
    ds = [math.inf] * len(links); pq = []
    for L in links:
        if L['e'] in outlets: ds[L['i']] = 0.0; pq.append((0.0, L['i']))
    heapq.heapify(pq)
    while pq:
        d, i = heapq.heappop(pq)
        if d > ds[i]: continue
        for a in ug[i]:
            nd = d + links[i]['len']
            if nd < ds[a]: ds[a] = nd; heapq.heappush(pq, (nd, a))
    return ds, bs, dn
ds, bs, dn = sea_routes()
no_route_before, n_rev = sum(x == math.inf for x in ds), 0
for _ in range(5):
    be = collections.defaultdict(list)
    for L in links: be[L['e']].append(L['i'])
    rev = 0
    for N, js in be.items():
        if N in outlets or bs.get(N) or len(js) < 2: continue
        best = None
        for j in js:
            if not any(k != j and links[k]['name'] and links[k]['name'] == links[j]['name'] for k in js): continue
            outs = [k for k in bs.get(links[j]['s'], []) if k != j and ds[k] < math.inf]
            if not outs: continue
            d = min(ds[k] + links[k]['len'] for k in outs)
            if best is None or d < best[0]: best = (d, j)
        if best:
            L = links[best[1]]; L['s'], L['e'] = L['e'], L['s']; L['geom'] = L['geom'].reverse(); rev += 1; reversed_ids.append(best[1])
    ds, bs, dn = sea_routes()
    starts = [(i, Point(links[i]['geom'].coords[0])) for i in range(len(links)) if ds[i] < math.inf]
    stree = STRtree([p for _, p in starts]); br = 0
    for L in links:
        i = L['i']
        if ds[i] < math.inf or dn[i] or L['e'] in outlets: continue
        p = Point(L['geom'].coords[-1])
        cand = [(starts[int(k)][1].distance(p), starts[int(k)][0]) for k in stree.query(p.buffer(REPAIR_GAP_M))]
        cand = [c for c in cand if c[0] <= REPAIR_GAP_M and c[1] != i]
        if cand: bridges.append((i, min(cand)[1])); br += 1
    ds, bs, dn = sea_routes()
    # 3) a node where 2+ links start: a same-named one that dead-ends with no way on was digitised backwards
    #    (a side channel drawn from where it leaves the river). Reverse it so it flows into that node.
    be = collections.defaultdict(list)
    for L in links: be[L['e']].append(L['i'])
    for N, js in list(bs.items()):
        if len(js) < 2: continue
        for j in js:
            L = links[j]
            if ds[j] < math.inf or dn[j] or L['e'] in outlets or not L['name']: continue
            if not any(k != j and links[k]['name'] == L['name'] and ds[k] < math.inf for k in js): continue
            L['s'], L['e'] = L['e'], L['s']; L['geom'] = L['geom'].reverse(); rev += 1; reversed_ids.append(j)
    ds, bs, dn = sea_routes()
    be = collections.defaultdict(list)
    for L in links: be[L['e']].append(L['i'])
    targets = {b for _, b in bridges}
    named_lines = [i for i in range(len(links)) if links[i]['name'] and ds[i] < math.inf]
    ltree = STRtree([links[i]['geom'] for i in named_lines])
    for L in links:
        i = L['i']
        if not L['name']: continue
        # 4) false outlet: a river 'outlet' inland where the same river carries on from a link starting within REPAIR_GAP_M
        if L['e'] in outlets and not bs.get(L['e']) and i not in false_outlets:
            p = Point(L['geom'].coords[-1])
            cand = [(starts[int(k)][1].distance(p), starts[int(k)][0]) for k in stree.query(p.buffer(REPAIR_GAP_M))]
            cand = sorted(c for c in cand if c[0] <= REPAIR_GAP_M and c[1] != i and links[c[1]]['name'] == L['name'] and not reaches_down(c[1], i))
            if cand: bridges.append((i, cand[0][1])); false_outlets.add(i); br += 1; continue
            # ...or ends on the line of the same-named river: a side channel. Which way it flows is not in the data;
            # take the way that runs downhill in distance to the sea (from the river if the river point is farther out).
            cand = [(links[named_lines[int(k)]]['geom'].distance(p), named_lines[int(k)]) for k in ltree.query(p.buffer(DIV_M))]
            cand = sorted(c for c in cand if c[0] <= DIV_M and c[1] != i and links[c[1]]['name'] == L['name'])
            outs = [k for k in bs.get(L['s'], []) if k != i and ds[k] < math.inf]
            if i == DBG: print('DBG', i, cand[:3], outs, file=sys.stderr)
            if not cand or not outs: continue
            k = cand[0][1]; K = links[k]
            touch = ds[k] + K['len'] * (1 - K['geom'].project(p, normalized=True))
            here = min(ds[o] + links[o]['len'] for o in outs)
            if touch > here and not any(reaches_down(o, k) for o in outs):
                L['s'], L['e'] = L['e'], L['s']; L['geom'] = L['geom'].reverse(); reversed_ids.append(i); rev += 1
                bridges.append((k, i)); false_outlets.add(i); n_div += 1; br += 1
            elif touch <= here and not reaches_down(k, i):
                bridges.append((i, k)); false_outlets.add(i); br += 1
        # 5) distributary: a link with nothing flowing in whose start sits on the line of a same-named river takes water from it
        elif not be.get(L['s']) and i not in targets and ds[i] < math.inf:
            p = Point(L['geom'].coords[0])
            cand = [(links[named_lines[int(k)]]['geom'].distance(p), named_lines[int(k)]) for k in ltree.query(p.buffer(DIV_M))]
            cand = sorted(c for c in cand if c[0] <= DIV_M and c[1] != i and links[c[1]]['name'] == L['name'] and not reaches_down(i, c[1]))
            if cand: bridges.append((cand[0][1], i)); targets.add(i); n_div += 1; br += 1
    ds, bs, dn = sea_routes(); n_rev += rev
    if not rev and not br: break
print('repair: reversed', n_rev, 'bridged', len(bridges), 'false outlets', len(false_outlets), 'side channels', n_div, 'links with no route to the sea', no_route_before, '->', sum(x == math.inf for x in ds), file=sys.stderr)
json.dump(dict(reversed=n_rev, bridged=len(bridges), false_outlets=len(false_outlets), side_channels=n_div, gap_m=REPAIR_GAP_M, side_channel_m=DIV_M, no_route_before=no_route_before, no_route_after=sum(x == math.inf for x in ds)),
          open(os.path.join(OUT, 'repair.json'), 'w'))
by_start = bs
flows = [(L['i'], j) for L in links for j in by_start.get(L['e'], []) if j != L['i']] + bridges
print('reaches', len(links), 'flows_to', len(flows), file=sys.stderr)
# distance from the downstream end of each reach to the sea/outlet, following the shortest downstream route
down = collections.defaultdict(list)
for a, b in flows: down[a].append(b)
up = collections.defaultdict(list)
for a, b in flows: up[b].append(a)
def dist_from(seeds):
    d = [math.inf] * len(links); pq = [(0.0, i) for i in seeds]
    for _, i in pq: d[i] = 0.0
    heapq.heapify(pq)
    while pq:
        dd, i = heapq.heappop(pq)
        if dd > d[i]: continue
        for a in up[i]:
            nd = dd + links[i]['len']
            if nd < d[a]: d[a] = nd; heapq.heappush(pq, (nd, a))
    return d
# d_out: the longest route from a reach's downstream end to the end of the network. Longest (not shortest) keeps it
# rising along every FLOWS_TO edge, so u.d_out - r.d_out is a safe river distance even where a side channel ends early
# at an inland dead end. Loops (digitising errors) are cut where a depth-first walk meets them.
n = len(links); d_out = [0.0] * n; state = bytearray(n)
for root in range(n):
    if state[root]: continue
    state[root] = 1; stack = [(root, iter(down[root]))]
    while stack:
        u, it = stack[-1]; nx = next(it, None)
        if nx is None:
            d_out[u] = max((links[s]['len'] + d_out[s] for s in down[u] if state[s] == 2), default=0.0); state[u] = 2; stack.pop()
        elif state[nx] == 0:
            state[nx] = 1; stack.append((nx, iter(down[nx])))
# reach geometry: simplified, WGS84, for the map
reach_rows = []
for L in links:
    gs = L['geom'].simplify(15)
    xs, ys = to_wgs(*zip(*gs.coords)) if len(gs.coords) else ([], [])
    coords = [round(v, 5) for xy in zip(xs, ys) for v in xy]
    mid = L['geom'].interpolate(0.5, normalized=True)
    mx, my = to_wgs(mid.x, mid.y)
    reach_rows.append(dict(i=L['i'], name=L['name'], form=L['form'], len=round(L['len'], 1), d_out=round(d_out[L['i']], 1) if d_out[L['i']] < math.inf else -1,
                           ends_at_sea=L['e'] in outlets and L['i'] not in false_outlets, lon=round(mx, 5), lat=round(my, 5), geom=coords))
tree = STRtree([L['geom'] for L in links])

def snap(x, y, maxd, prefer_name=None):
    p = Point(x, y)
    idx = tree.query(p.buffer(maxd))
    best = None
    for i in idx:
        d = links[i]['geom'].distance(p)
        if d > maxd: continue
        score = d
        if prefer_name and links[i]['name'] and links[i]['name'].lower() in prefer_name.lower(): score = d * 0.3
        if best is None or score < best[0]: best = (score, i, d)
    if not best: return None, None
    i = int(best[1])
    frac = links[i]['geom'].project(p, normalized=True)
    return i, dict(snap_m=round(best[2], 1), along=round(frac, 3))

# ---------- overflows ----------
LET = 'ABCDEFGHJKLMNOPQRSTUVWXYZ'
def ngr(s):
    s = re.sub(r'\s', '', s or '').upper()
    m = re.match(r'^([A-Z]{2})(\d+)$', s)
    if not m or len(m.group(2)) % 2: return None
    l1, l2 = LET.index(m.group(1)[0]), LET.index(m.group(1)[1])
    e100 = ((l1 - 2) % 5) * 5 + (l2 % 5); n100 = (19 - (l1 // 5) * 5) - (l2 // 5)
    d = m.group(2); h = len(d) // 2
    scale = 10 ** (5 - h)
    return e100 * 100000 + int(d[:h]) * scale, n100 * 100000 + int(d[h:]) * scale
edm = json.load(open(os.path.join(RAW, 'edm_2025.json')))
ovf = []
for f in edm:
    a = f['attributes']
    xy = (a['ngr_easting'], a['ngr_northing']) if a.get('ngr_valid') and a.get('ngr_easting') else ngr(a.get('outlet_discharge_ngr_calculated') or a.get('outlet_discharge_ngr_condat'))
    if not xy: continue
    x, y = float(xy[0]), float(xy[1])
    if not (0 < x < 700000 and 0 < y < 1300000): continue
    hrs = a.get('total_spill_duration_hrs_calculated')
    if hrs is None and a.get('total_duration_hhmmss_12_24hr'):
        try: h_, m_, s_ = (a['total_duration_hhmmss_12_24hr'].split(':') + ['0', '0'])[:3]; hrs = int(h_) + int(m_) / 60
        except Exception: hrs = None
    lon, lat = to_wgs(x, y)
    bw = (a.get('bathing_water') or '').strip()
    rw = a.get('receiving_water_environment_common_name_ea_condat') or ''
    ri, sn = snap(x, y, SNAP_OVERFLOW_M, rw)
    ovf.append(dict(uid=a.get('unique_id') or f"EDM{a['OBJECTID']}", site=(a.get('site_name_wasc_op_name') or a.get('site_name_ea_condat') or '').strip(),
                    company=a.get('water_company_name'), receiving=rw, spills=a.get('counted_spills_12_24hr_calculated'),
                    hours=round(hrs, 1) if hrs is not None else None, edm_pct=a.get('edm_operation_percent_calculated'),
                    official_bw=[] if bw.lower() in ('', 'not applicable', 'n/a', 'na', 'no') else [s.strip() for s in bw.split(';') if s.strip()],
                    x=round(x), y=round(y), lon=round(lon, 5), lat=round(lat, 5), reach=ri, **(sn or {})))
print('overflows', len(ovf), 'snapped', sum(o['reach'] is not None for o in ovf), file=sys.stderr)

# live status: attach to the annual-return overflow with the same id, else the nearest within 75 m, else keep as its own monitor
live = json.load(open(os.path.join(RAW, 'live.json')))
otree = STRtree([Point(o['x'], o['y']) for o in ovf])
live_rows = []; matched = 0
uids = {o['uid'] for o in ovf}
for f in live['features']:
    a = {k[:1].upper() + k[1:]: v for k, v in f['attributes'].items()}  # South West Water's feed uses lowerCamel field names
    a['_source'] = f['attributes'].get('_source')
    if a.get('Longitude') is None or a.get('Latitude') is None: continue
    x, y = to_bng(a['Longitude'], a['Latitude'])
    idx = otree.query(Point(x, y).buffer(75))
    best = min(((Point(ovf[i]['x'], ovf[i]['y']).distance(Point(x, y)), i) for i in idx), default=None)
    row = dict(id=a.get('Id'), company=a.get('_source'), status=a.get('Status'), status_start=a.get('StatusStart'), last_start=a.get('LatestEventStart'),
               last_end=a.get('LatestEventEnd'), updated=a.get('LastUpdated'), receiving=a.get('ReceivingWaterCourse'), lon=round(a['Longitude'], 5), lat=round(a['Latitude'], 5))
    if a.get('Id') in uids: row['overflow'] = a['Id']; matched += 1   # most feeds reuse the EA permit-site id
    elif best: row['overflow'] = ovf[best[1]]['uid']; matched += 1
    else:
        ri, sn = snap(x, y, SNAP_OVERFLOW_M, a.get('ReceivingWaterCourse') or '')
        row['reach'] = ri; row.update(sn or {}); row['x'] = round(x); row['y'] = round(y)
    live_rows.append(row)
print('live', len(live_rows), 'matched to annual', matched, file=sys.stderr)

# ---------- bathing waters ----------
def v(x):
    if isinstance(x, dict): return x.get('_value', x.get('label', x.get('name')))
    if isinstance(x, list): return v(x[0]) if x else None
    return x
def upstream_count(i, cap=25000):
    seen = {i: 0.0}; pq = [(0.0, i)]
    while pq:
        d, x = heapq.heappop(pq)
        if d > seen[x]: continue
        for a in up[x]:
            nd = d + links[a]['len']
            if nd <= cap and nd < seen.get(a, math.inf): seen[a] = nd; heapq.heappush(pq, (nd, a))
    return len(seen)

def district_of(b):
    d = b.get('district')
    if isinstance(d, list): d = d[0] if d else None
    if isinstance(d, dict): return v(d.get('name')) or v(d.get('label'))
    return v(d)

STOP = {'river', 'the', 'at', 'in', 'above', 'below', 'and', 'meadow', 'beach', 'park', 'mill', 'stream', 'lake', 'water', 'country'}
def snap_bathing(x, y, kind, name):
    """River: the main channel of the named river near the sampling point (largest upstream network among
    name-matching reaches within SNAP_BATHING_M), else the nearest reach.
    Lake: the nearest 'lake' centreline within SNAP_WIDE_M, at the point nearest the sampling point, unless a named river lies between them; outfalls straight
    into the same lake nearby are added at query time (LAKE_DIRECT). Estuary: nearest reach within SNAP_WIDE_M (tidal)."""
    p = Point(x, y)
    maxd = SNAP_BATHING_M if kind == 'river' else SNAP_WIDE_M
    cands = [(links[int(i)]['geom'].distance(p), int(i)) for i in tree.query(p.buffer(maxd))]
    cands = [c for c in cands if c[0] <= maxd]
    if not cands: return None, None
    if kind == 'lake':
        lk = sorted(c for c in cands if links[c[1]]['form'] == 'lake')
        if not lk: return None, None
        # OS Open Rivers draws each inflow across the lake to its main line: prefer the main line (largest upstream
        # network) among lake centrelines within 800 m of the nearest one
        d, i = max((c for c in lk if c[0] <= lk[0][0] + 800), key=lambda c: (upstream_count(c[1]), -c[0]))
        # a lake line across a named river is another lake (Colwick's West Lake would snap over the Trent to the
        # Holme Pierrepont regatta lake): leave the site off the river map
        g = links[i]['geom']; q_ = g.interpolate(g.project(p)); seg = LineString([(x, y), (q_.x, q_.y)])
        if any(links[int(j)]['name'] and links[int(j)]['form'] != 'lake' and links[int(j)]['geom'].intersects(seg) for j in tree.query(seg)):
            return None, None
        return i, dict(snap_m=round(d, 1), along=round(links[i]['geom'].project(p, normalized=True), 3))
    if kind == 'river':
        toks = [t for t in re.findall(r"[a-z]+", name.lower()) if t not in STOP and len(t) > 2]
        named = [c for c in cands if links[c[1]]['name'] and any(t in links[c[1]]['name'].lower() for t in toks)]
        if named:   # the main channel: largest upstream network among named reaches within 100 m of the nearest one
            near = min(named)[0]
            best = max((c for c in named if c[0] <= near + 100), key=lambda c: (upstream_count(c[1]), -c[0]))
        else:
            best = min(cands)
    else:
        best = min(cands)
    i = best[1]
    frac = links[i]['geom'].project(p, normalized=True)
    return i, dict(snap_m=round(best[0], 1), along=round(frac, 3))

bws = []
mouths = [L for L in links if L['e'] in outlets and L['i'] not in false_outlets]
mtree = STRtree([Point(L['geom'].coords[-1]) for L in mouths])
for b in json.load(open(os.path.join(RAW, 'bathing_waters.json'))):
    sp = b.get('samplingPoint') or {}
    kinds = [v(t.get('label')) for t in b.get('type', []) if isinstance(t, dict)]
    kind = 'river' if 'InlandBathingWater' in kinds else 'lake' if 'LakeBathingWater' in kinds else 'estuary' if 'TransitionalBathingWater' in kinds else 'coast'
    x, y = sp.get('easting'), sp.get('northing')
    if x is None and sp.get('lat'): x, y = to_bng(sp['long'], sp['lat'])
    if x is None: continue
    x, y = float(x), float(y); lon, lat = to_wgs(x, y)
    cls = None
    lca = b.get('latestComplianceAssessment') or {}
    cc = lca.get('complianceClassification') if isinstance(lca, dict) else None
    if cc: cls = v(cc.get('name')) if isinstance(cc, dict) else v(cc)
    row = dict(id=b.get('eubwidNotation'), name=v(b.get('name')), kind=kind, classification=cls, district=district_of(b),
               x=round(x), y=round(y), lon=round(lon, 5), lat=round(lat, 5))
    if kind == 'coast':
        idx = mtree.query(Point(x, y).buffer(COAST_MOUTH_M))
        row['mouths'] = sorted({int(mouths[i]['i']) for i in idx if Point(mouths[i]['geom'].coords[-1]).distance(Point(x, y)) <= COAST_MOUTH_M})
        row['reach'] = None
    else:
        ri, sn = snap_bathing(x, y, kind, row['name'] or ''); row['reach'] = ri; row.update(sn or {})
    bws.append(row)
print('bathing', len(bws), collections.Counter(b['kind'] for b in bws), 'inland snapped', sum(1 for b in bws if b['kind'] != 'coast' and b['reach'] is not None), file=sys.stderr)
for name, data in [('reaches', reach_rows), ('flows', flows), ('overflows', ovf), ('live', live_rows), ('bathing', bws)]:
    with open(os.path.join(OUT, name + '.json'), 'w') as f: json.dump(data, f, separators=(',', ':'))
json.dump({'live_fetched': live['fetched']}, open(os.path.join(OUT, 'meta.json'), 'w'))
print('done', file=sys.stderr)
