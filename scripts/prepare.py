#!/usr/bin/env python3
"""Stage 1: turn the raw public data into clean node/edge tables (data/build/*.json).
Rivers: OS Open Rivers links -> Reach nodes, FLOWS_TO edges following flow direction.
Overflows: EA storm overflow returns 2025 + live company status, snapped to the nearest reach.
Bathing waters: EA designated sites, snapped to a reach (rivers, lakes, estuaries) or to river mouths (coast)."""
import json, os, re, sqlite3, struct, math, sys, collections
from shapely import wkb
from shapely.strtree import STRtree
from shapely.geometry import Point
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
    links.append(dict(i=len(links), id=lid, s=s, e=e, len=length or geom.length, form=form, name=name or alt or '', geom=geom))
outlets = {nid for nid, cat in c.execute("select id, hydro_node_category from hydro_node") if cat == 'outlet'}
by_start = collections.defaultdict(list)
for L in links: by_start[L['s']].append(L['i'])
flows = [(L['i'], j) for L in links for j in by_start.get(L['e'], []) if j != L['i']]
print('reaches', len(links), 'flows_to', len(flows), file=sys.stderr)
# distance from the downstream end of each reach to the sea/outlet, following the shortest downstream route
down = collections.defaultdict(list)
for a, b in flows: down[a].append(b)
import heapq
up = collections.defaultdict(list)
for a, b in flows: up[b].append(a)
d_out = [math.inf] * len(links)
pq = []
for L in links:
    if not down[L['i']]:  # reach with no downstream reach: an outlet or the end of the network
        d_out[L['i']] = 0.0; pq.append((0.0, L['i']))
heapq.heapify(pq)
while pq:
    d, i = heapq.heappop(pq)
    if d > d_out[i]: continue
    for a in up[i]:
        nd = d + links[i]['len']
        if nd < d_out[a]: d_out[a] = nd; heapq.heappush(pq, (nd, a))
# reach geometry: simplified, WGS84, for the map
reach_rows = []
for L in links:
    gs = L['geom'].simplify(15)
    xs, ys = to_wgs(*zip(*gs.coords)) if len(gs.coords) else ([], [])
    coords = [round(v, 5) for xy in zip(xs, ys) for v in xy]
    mid = L['geom'].interpolate(0.5, normalized=True)
    mx, my = to_wgs(mid.x, mid.y)
    reach_rows.append(dict(i=L['i'], name=L['name'], form=L['form'], len=round(L['len'], 1), d_out=round(d_out[L['i']], 1) if d_out[L['i']] < math.inf else -1,
                           ends_at_sea=L['e'] in outlets, lon=round(mx, 5), lat=round(my, 5), geom=coords))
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

STOP = {'river', 'the', 'at', 'in', 'above', 'below', 'and', 'meadow', 'beach', 'park', 'mill', 'stream', 'lake', 'water', 'country'}
def snap_bathing(x, y, kind, name):
    """River: the main channel of the named river near the sampling point (largest upstream network among
    name-matching reaches within SNAP_BATHING_M), else the nearest reach.
    Lake: the nearest 'lake' centreline within SNAP_WIDE_M, followed downstream to the lake's outlet, so
    everything that drains into the lake counts. Estuary: nearest reach within SNAP_WIDE_M (tidal)."""
    p = Point(x, y)
    maxd = SNAP_BATHING_M if kind == 'river' else SNAP_WIDE_M
    cands = [(links[int(i)]['geom'].distance(p), int(i)) for i in tree.query(p.buffer(maxd))]
    cands = [c for c in cands if c[0] <= maxd]
    if not cands: return None, None
    if kind == 'lake':
        lk = sorted(c for c in cands if links[c[1]]['form'] == 'lake')
        if not lk: return None, None
        i = lk[0][1]; steps = 0
        while steps < 500:
            nxt = [j for j in down[i] if links[j]['form'] == 'lake']
            if not nxt: break
            i = nxt[0]; steps += 1
        return i, dict(snap_m=round(lk[0][0], 1), along=1.0, lake_outlet=True)
    if kind == 'river':
        toks = [t for t in re.findall(r"[a-z]+", name.lower()) if t not in STOP and len(t) > 2]
        named = [c for c in cands if links[c[1]]['name'] and any(t in links[c[1]]['name'].lower() for t in toks)]
        if named:
            best = max(named, key=lambda c: (upstream_count(c[1]), -c[0]))
        else:
            best = min(cands)
    else:
        best = min(cands)
    i = best[1]
    frac = links[i]['geom'].project(p, normalized=True)
    return i, dict(snap_m=round(best[0], 1), along=round(frac, 3))

bws = []
mouths = [L for L in links if L['e'] in outlets]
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
    row = dict(id=b.get('eubwidNotation'), name=v(b.get('name')), kind=kind, classification=cls, district=v((b.get('district') or [{}])[0].get('label') if isinstance(b.get('district'), list) and b['district'] and isinstance(b['district'][0], dict) else None),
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
