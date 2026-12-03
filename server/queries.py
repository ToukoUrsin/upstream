"""Every question the app, the agent and the measurement ask, as Cypher on the Relate store."""
import functools, math
import relate
import walk

# the river walk itself is in walk.py (one hop per statement); these are the statements around it
SITE = '''
MATCH (b:BathingWater {id: $id})
OPTIONAL MATCH (b)-[s:SAMPLED_AT]->(r:Reach)
OPTIONAL MATCH (b)-[:NEAR_MOUTH]->(m:Reach)
RETURN b.id AS id, b.kind AS kind, r.i AS reach, s.along AS along, collect(m.i) AS mouths
'''
# lake sites: a lake mixes, so the stretch of lake within 2 km of the sampling point counts, with all that flows into it
LAKE_STARTS = '''
MATCH (b:BathingWater {id: $id})
MATCH (r:Reach {form: 'lake'}) WHERE point.distance(r.loc, b.loc) <= $r
RETURN r.i AS i
'''
LINES = 'UNWIND $ids AS i MATCH (u:Reach {i: i}) RETURN u.i AS i, u.line AS line'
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
MATCH (o:Overflow) WHERE point.distance(o.loc, b.loc) <= $r AND NOT (o)-[:SPILLS_INTO]->(:Reach)
RETURN o.uid AS uid, round(point.distance(o.loc, b.loc)) AS m
'''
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
RETURN r.i AS i, r.name AS name, r.form AS form, r.line AS line, r.d_out AS d_out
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


def nearest_on_line(pts, lon, lat):
    """(metres to the line, fraction along it) on a local flat projection: fine at these distances."""
    kx = 111320 * math.cos(math.radians(lat)); ky = 110540
    P = [((x - lon) * kx, (y - lat) * ky) for x, y in pts]
    seg = [math.hypot(P[k + 1][0] - P[k][0], P[k + 1][1] - P[k][1]) for k in range(len(P) - 1)]
    total = sum(seg) or 1; best = (1e18, 0); acc = 0
    for k, L in enumerate(seg):
        (ax, ay), (bx, by) = P[k], P[k + 1]
        t = 0 if L == 0 else max(0, min(1, -(ax * (bx - ax) + ay * (by - ay)) / (L * L)))
        d = math.hypot(ax + t * (bx - ax), ay + t * (by - ay))
        if d < best[0]: best = (d, (acc + t * L) / total)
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
        """Where the walk starts for a site: its own reach (rivers), the lake within 2 km (lakes), river mouths (coast)."""
        s = self.site(sid)
        if s is None: return [], None, None
        if s['reach'] is not None:
            st = [s['reach']]
            if s['kind'] == 'lake':   # the whole stretch of lake counts, not only what is above the sampling point
                st += [r['i'] for r in self.q(LAKE_STARTS, id=sid, r=2000.0) if r['i'] != s['reach']]
                return st, s['reach'], None
            return st, s['reach'], s['along']
        return list(s['mouths'] or []), None, None

    def walk(self, sid, cap):
        st, reach, along = self.starts(sid)
        if not st: return {}, {}
        return walk.overflows_upstream(self.q, st, cap, reach, along)

    def upstream(self, site, cap):
        return self.walk(site['id'], cap)[0]

    @functools.lru_cache(maxsize=1024)
    def upstream_any(self, sid):
        return self.walk(sid, 1e9)[0]

    def circle(self, site, radius):
        return {r['uid']: r for r in self.q(CIRCLE, id=site['id'], r=float(radius))}

    def direct(self, site, radius):
        return {r['uid']: r['m'] for r in self.q(DIRECT, id=site['id'], r=float(radius))}

    def listed(self, site):
        return {r['uid'] for r in self.q(LISTED, id=site['id'])}

    def sites(self):
        return self.q(SITES)

    def overflows(self, uids):
        return self.q(OVERFLOWS, uids=list(uids))

    def lines(self, reach_ids):
        return self.q(LINES, ids=list(reach_ids))

    def snap_point(self, lon, lat, radius=600.0):
        """The river reach nearest a clicked point, and how far along it the point sits."""
        best = None
        for r in self.q(NEAR_REACHES, lon=float(lon), lat=float(lat), r=float(radius) + 3000):
            d, along = nearest_on_line(decode_polyline(r['line']), lon, lat)
            if d <= radius and (best is None or d < best[0]): best = (d, along, r)
        if best is None: return None
        d, along, r = best
        return dict(i=r['i'], name=r['name'], form=r['form'], along=round(along, 3), snap_m=round(d))

    def walk_point(self, reach, along, cap):
        return walk.overflows_upstream(self.q, [reach], cap, reach, along)

    def circle_at(self, lon, lat, radius):
        return {r['uid']: r for r in self.q(CIRCLE_AT, lon=float(lon), lat=float(lat), r=float(radius))}
