"""Every question the app, the agent and the measurement ask, as Cypher on the Relate store."""
import functools, math, re
import relate
import walk

# the river walk itself is in walk.py (one statement over the MAIN/SIDE tree); these are the statements around it
SITE = '''
MATCH (b:BathingWater {id: $id})
OPTIONAL MATCH (b)-[s:SAMPLED_AT]->(r:Reach)
OPTIONAL MATCH (b)-[:NEAR_MOUTH]->(m:Reach)
RETURN b.id AS id, b.kind AS kind, r.i AS reach, s.along AS along, collect(m.i) AS mouths
'''
# lake sites: a lake mixes, so the whole lake counts (every lake reach joined to the site's along MAIN), with all that
# flows into it. MAIN is a tree, so this undirected path pattern has one path per reach.
LAKE_STARTS = '''
MATCH (r:Reach {i: $i})
MATCH (r)((:Reach {form: 'lake'})-[:MAIN]-(:Reach {form: 'lake'}))*(l:Reach)
RETURN DISTINCT l.i AS i
'''
LINES = 'UNWIND $ids AS i MATCH (u:Reach {i: i}) RETURN u.i AS i, u.line AS line, u.ctry AS ctry, u.len AS len'
CIRCLE = '''
MATCH (b:BathingWater {id: $id})
MATCH (o:Overflow) WHERE point.distance(o.loc, b.loc) <= $r
OPTIONAL MATCH (o)-[:SPILLS_INTO]->(q:Reach)
RETURN o.uid AS uid, round(point.distance(o.loc, b.loc)) AS m, q IS NOT NULL AS on_river
'''
CIRCLE_AT = '''
MATCH (o:Overflow) WHERE point.distance(o.loc, point({longitude: $lon, latitude: $lat})) <= $r
OPTIONAL MATCH (o)-[:SPILLS_INTO]->(q:Reach)
RETURN o.uid AS uid, round(point.distance(o.loc, point({longitude: $lon, latitude: $lat}))) AS m, q IS NOT NULL AS on_river
'''
# outfalls straight into the sea or an estuary (on no mapped river) near a coastal or estuary site
DIRECT = '''
MATCH (b:BathingWater {id: $id})
MATCH (o:Overflow) WHERE point.distance(o.loc, b.loc) <= $r
  AND (NOT (o)-[:SPILLS_INTO]->(:Reach) OR (o.receiving =~ $sea AND NOT o.receiving =~ $trib))
RETURN o.uid AS uid, round(point.distance(o.loc, b.loc)) AS m
'''
# a receiving water named as the sea, a bay, a harbour or an estuary (not a stream that flows into one)
SEA = r'(?i).*\b(SEA|CHANNEL|BAY|HARBOUR|SOLENT|ESTUARY|OCEAN|TIDAL WATERS?)\b.*'
TRIB = r'(?i)^\s*(TRIB|STREAM|DITCH|DRAIN|SW |SURFACE WATER).*'
LISTED = 'MATCH (o:Overflow)-[:LISTED_FOR]->(:BathingWater {id: $id}) RETURN o.uid AS uid'
SITES = '''
MATCH (b:BathingWater)
OPTIONAL MATCH (b)-[s:SAMPLED_AT]->(r:Reach)
OPTIONAL MATCH (b)-[:NEAR_MOUTH]->(m:Reach)
RETURN b.id AS id, b.name AS name, b.kind AS kind, b.classification AS classification, b.district AS district,
       b.loc.longitude AS lon, b.loc.latitude AS lat, r.i AS reach, r.name AS river, count(m) AS mouths
ORDER BY name
'''
OVERFLOWS = '''
UNWIND $uids AS u MATCH (o:Overflow {uid: u})
OPTIONAL MATCH (o)-[sp:SPILLS_INTO]->(r:Reach)
RETURN o.uid AS uid, o.site AS site, o.company AS company, o.receiving AS receiving, o.spills AS spills, o.hours AS hours,
       o.edm_pct AS edm_pct, o.loc.longitude AS lon, o.loc.latitude AS lat, r.name AS river, sp.snap_m AS snap_m,
       o.status AS status, o.status_since AS status_since, o.last_end AS last_end
'''
NEAR_REACHES = '''
MATCH (r:Reach) WHERE point.distance(r.loc, point({longitude: $lon, latitude: $lat})) <= $r
OPTIONAL MATCH (p:Reach)-[:FLOWS_TO]->(r)
WITH r, max(p.up_km) AS fed
RETURN r.i AS i, r.name AS name, r.form AS form, r.line AS line, r.d_out AS d_out, r.ctry AS ctry, r.root AS root,
       CASE WHEN fed > r.up_km THEN fed ELSE r.up_km END AS up_km
'''


def decode_polyline(s):
    pts, i, lat, lon = [], 0, 0, 0
    while i < len(s):
        for k in range(2):
            shift = res = 0
            while True:
                b = ord(s[i]) - 63; i += 1
                res |= (b & 0x1f) << shift; shift += 5
                if b < 0x20: break
            d = ~(res >> 1) if res & 1 else res >> 1
            if k == 0: lat += d
            else: lon += d
        pts.append((lon / 1e5, lat / 1e5))
    return pts


def encode_polyline(pts):
    out, plat, plon = [], 0, 0
    for lon, lat in pts:
        la, lo = round(lat * 1e5), round(lon * 1e5)
        for d in (la - plat, lo - plon):
            v = ~(d << 1) if d < 0 else d << 1
            while v >= 0x20: out.append(chr((0x20 | (v & 0x1f)) + 63)); v >>= 5
            out.append(chr(v + 63))
        plat, plon = la, lo
    return ''.join(out)


def cut_line(s, along):
    """The part of an encoded line from its upper end to the fraction along (the river above a point on it)."""
    pts = decode_polyline(s)
    if len(pts) < 2 or along >= 1: return s
    lat0 = pts[0][1]; kx = 111320 * math.cos(math.radians(lat0)); ky = 110540
    seg = [math.hypot((pts[k + 1][0] - pts[k][0]) * kx, (pts[k + 1][1] - pts[k][1]) * ky) for k in range(len(pts) - 1)]
    goal, acc, out = max(0.0, along) * sum(seg), 0.0, [pts[0]]
    for k, L in enumerate(seg):
        if acc + L >= goal:
            t = (goal - acc) / L if L else 0
            out.append((pts[k][0] + t * (pts[k + 1][0] - pts[k][0]), pts[k][1] + t * (pts[k + 1][1] - pts[k][1])))
            break
        out.append(pts[k + 1]); acc += L
    return encode_polyline(out if len(out) > 1 else out * 2)


def nearest_on_line(pts, lon, lat):
    """(metres to the line, fraction along it, (lon, lat) of the nearest point) on a local flat projection."""
    kx = 111320 * math.cos(math.radians(lat)); ky = 110540
    P = [((x - lon) * kx, (y - lat) * ky) for x, y in pts]
    seg = [math.hypot(P[k + 1][0] - P[k][0], P[k + 1][1] - P[k][1]) for k in range(len(P) - 1)]
    total = sum(seg) or 1; best = (1e18, 0, pts[0]); acc = 0
    for k, L in enumerate(seg):
        (ax, ay), (bx, by) = P[k], P[k + 1]
        t = 0 if L == 0 else max(0, min(1, -(ax * (bx - ax) + ay * (by - ay)) / (L * L)))
        d = math.hypot(ax + t * (bx - ax), ay + t * (by - ay))
        if d < best[0]: best = (d, (acc + t * L) / total, (lon + (ax + t * (bx - ax)) / kx, lat + (ay + t * (by - ay)) / ky))
        acc += L
    return best


class Store:
    def __init__(self, path, read_only=True):
        self.conn = relate.connect(path, read_only=read_only)
        self.n = 0          # statements run, so the app can show how much work a walk took

    def q(self, cypher, **params):
        self.n += 1
        return self.conn.execute(cypher, params).fetchall()

    @functools.lru_cache(maxsize=2048)
    def site(self, sid):
        rows = self.q(SITE, id=sid)
        return rows[0] if rows else None

    def starts(self, sid):
        """Where the walk starts for a site: its own reach (rivers), the whole lake (lakes), river mouths (coast)."""
        s = self.site(sid)
        if s is None: return [], None, None
        if s['reach'] is not None:
            st = [s['reach']]
            if s['kind'] == 'lake':   # the whole stretch of lake counts, not only what is above the sampling point
                st += [r['i'] for r in self.q(LAKE_STARTS, i=s['reach']) if r['i'] != s['reach']]
                return st, s['reach'], None
            if s['kind'] == 'estuary':   # an estuary site also gets the rivers that end in the estuary near it
                st += [m for m in s['mouths'] or [] if m != s['reach']]
            return st, s['reach'], s['along']
        return list(s['mouths'] or []), None, None

    def walk(self, sid, cap):
        st, reach, along = self.starts(sid)
        if not st: return {}, {}
        return walk.overflows_upstream(self.q, st, cap, reach, along)

    def upstream(self, site, cap):
        return self.walk(site['id'], cap)[0]

    def far(self, sid, uids, cap=200000):
        """Which of these overflows drain to the site from further up than the walk looked (up to 200 km)."""
        st, reach, along = self.starts(sid)
        return walk.upstream_of(self.q, uids, st, cap, reach, along)

    def far_point(self, reach, along, uids, cap=200000):
        return walk.upstream_of(self.q, uids, [reach], cap, reach, along)

    def circle(self, site, radius):
        return {r['uid']: r for r in self.q(CIRCLE, id=site['id'], r=float(radius))}

    def direct(self, site, radius):
        return {r['uid']: r['m'] for r in self.q(DIRECT, id=site['id'], r=float(radius), sea=SEA, trib=TRIB)}

    def listed(self, site):
        return {r['uid'] for r in self.q(LISTED, id=site['id'])}

    def sites(self):
        return self.q(SITES)

    def overflows(self, uids):
        return self.q(OVERFLOWS, uids=list(uids))

    def lines(self, reach_ids, cut=None):
        """Each reach's line; cut = (reach, along) keeps only the part of that reach above the point."""
        rows = [dict(r) for r in self.q(LINES, ids=list(reach_ids))]
        if cut and cut[1] is not None:
            for r in rows:
                if r['i'] == cut[0]: r['line'] = cut_line(r['line'], cut[1])
        return rows

    def snap_point(self, lon, lat, radius=600.0, alt_radius=1200.0):
        """The river reach nearest a clicked point, how far along it the point sits, and up to two bigger rivers nearby
        (a tap beside a side stream or ditch usually means the main river)."""
        near = []
        for r in self.q(NEAR_REACHES, lon=float(lon), lat=float(lat), r=max(float(radius), alt_radius) + 3000):
            d, along, p = nearest_on_line(decode_polyline(r['line']), lon, lat)
            if d <= max(radius, alt_radius): near.append((d, along, p, r))
        near.sort(key=lambda c: c[0])
        if not near or near[0][0] > radius: return None
        cands = near   # snap to the nearest within radius; bigger rivers up to alt_radius away are offered as alternatives
        d, along, p, r = cands[0]
        alts, seen = [], {(r['name'], r['root'])}
        for d2, a2, p2, r2 in cands[1:]:   # nearest first, so each river is offered at its closest point
            key = (r2['name'], r2['root'])
            if key in seen or (r2['up_km'] or 0) < max(20, 5 * (r['up_km'] or 0)): continue
            seen.add(key)
            alts.append(dict(name=r2['name'], snap_m=round(d2), up_km=r2['up_km'], lon=round(p2[0], 5), lat=round(p2[1], 5)))
        alts = sorted(alts, key=lambda a: -(a['up_km'] or 0))[:2]
        return dict(i=r['i'], name=r['name'], form=r['form'], along=round(along, 3), snap_m=round(d), lon=round(p[0], 5), lat=round(p[1], 5), up_km=r['up_km'], ctry=r['ctry'], alts=alts)

    def snap_big(self, lon, lat, radius=1200.0, prefer=None):
        """For a place (a town's centre or a postcode), not a tap: the biggest river within radius, at its nearest point.
        Braids of the same river count as the same size, so the named channel wins over an unnamed one beside it."""
        near = []
        for r in self.q(NEAR_REACHES, lon=float(lon), lat=float(lat), r=radius + 3000):
            d, along, p = nearest_on_line(decode_polyline(r['line']), lon, lat)
            if d <= radius: near.append((d, p, r))
        if not near: return None
        pw = re.sub(r'^(river|the)\s+', '', (prefer or '').strip().lower())
        named = [c for c in near if pw and c[2]['name'] and pw in c[2]['name'].lower()]
        if named:      # the question names the river ("the Calder at Hebden Bridge"): the nearest reach of that river
            d, p, r = min(named, key=lambda c: c[0])
            return dict(name=r['name'], snap_m=round(d), lon=round(p[0], 5), lat=round(p[1], 5))
        top = max(c[2]['up_km'] or 0 for c in near)
        big = [c for c in near if (c[2]['up_km'] or 0) >= 0.8 * top]
        d, p, r = min(big, key=lambda c: (not c[2]['name'], c[0]))
        return dict(name=r['name'], snap_m=round(d), lon=round(p[0], 5), lat=round(p[1], 5))

    def walk_point(self, reach, along, cap):
        return walk.overflows_upstream(self.q, [reach], cap, reach, along)

    def circle_at(self, lon, lat, radius):
        return {r['uid']: r for r in self.q(CIRCLE_AT, lon=float(lon), lat=float(lat), r=float(radius))}
