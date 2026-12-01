"""Every question the app and the measurement ask, as Cypher on the Relate store."""
import relate

UPSTREAM = '''
MATCH (b:BathingWater {id: $id})-[s:SAMPLED_AT]->(r:Reach)
MATCH (r)(()<-[:FLOWS_TO]-(x:Reach) WHERE x.d_out - r.d_out <= $cap){0,400}(u:Reach)
WITH DISTINCT b, s, r, u
MATCH (o:Overflow)-[sp:SPILLS_INTO]->(u)
WHERE u <> r OR sp.along <= s.along + 0.02
RETURN o.uid AS uid, round(u.d_out - r.d_out + u.len * (1 - sp.along)) AS river_m
'''
# coastal sites: the rivers that reach the sea within 3 km of the beach, and everything upstream of them
UPSTREAM_COAST = '''
MATCH (b:BathingWater {id: $id})-[:NEAR_MOUTH]->(r:Reach)
MATCH (r)(()<-[:FLOWS_TO]-(x:Reach) WHERE x.d_out - r.d_out <= $cap){0,400}(u:Reach)
WITH DISTINCT u, min(u.d_out - r.d_out) AS d
MATCH (o:Overflow)-[sp:SPILLS_INTO]->(u)
RETURN o.uid AS uid, round(min(d + u.len * (1 - sp.along))) AS river_m
'''
CIRCLE = '''
MATCH (b:BathingWater {id: $id})
MATCH (o:Overflow) WHERE point.distance(o.loc, b.loc) <= $r
OPTIONAL MATCH (o)-[:SPILLS_INTO]->(q:Reach)
RETURN o.uid AS uid, round(point.distance(o.loc, b.loc)) AS m, q IS NOT NULL AS on_river
'''
# outfalls straight into the sea or an estuary (on no mapped river) near a coastal or estuary site
DIRECT = '''
MATCH (b:BathingWater {id: $id})
MATCH (o:Overflow) WHERE point.distance(o.loc, b.loc) <= $r AND NOT (o)-[:SPILLS_INTO]->(:Reach)
RETURN o.uid AS uid, round(point.distance(o.loc, b.loc)) AS m
'''
# lake sites: outfalls into the same lake (any lake centreline) within r of the sampling point; a lake mixes, so these count
LAKE_DIRECT = '''
MATCH (b:BathingWater {id: $id})
MATCH (o:Overflow)-[:SPILLS_INTO]->(u:Reach {form: 'lake'}) WHERE point.distance(o.loc, b.loc) <= $r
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
       o.edm_pct AS edm_pct, o.loc.longitude AS lon, o.loc.latitude AS lat, r.name AS river, sp.snap_m AS snap_m
'''
LINES = '''
MATCH (b:BathingWater {id: $id})-[:SAMPLED_AT|NEAR_MOUTH]->(r:Reach)
MATCH (r)(()<-[:FLOWS_TO]-(x:Reach) WHERE x.d_out - r.d_out <= $cap){0,400}(u:Reach)
RETURN DISTINCT u.i AS i, u.line AS line, u.form AS form
'''


class Store:
    def __init__(self, path):
        self.conn = relate.connect(path, read_only=True)

    def q(self, cypher, **params):
        return self.conn.execute(cypher, params).fetchall()

    def upstream(self, site, cap):
        rows = self.q(UPSTREAM if site['reach'] is not None else UPSTREAM_COAST, id=site['id'], cap=float(cap))
        return {r['uid']: r['river_m'] for r in rows if r['river_m'] <= cap}

    def circle(self, site, radius):
        return {r['uid']: r for r in self.q(CIRCLE, id=site['id'], r=float(radius))}

    def direct(self, site, radius):
        return {r['uid']: r['m'] for r in self.q(DIRECT, id=site['id'], r=float(radius))}

    def lake_direct(self, site, radius=2000):
        return {r['uid']: r['m'] for r in self.q(LAKE_DIRECT, id=site['id'], r=float(radius))} if site['kind'] == 'lake' else {}

    def listed(self, site):
        return {r['uid'] for r in self.q(LISTED, id=site['id'])}

    def sites(self):
        return self.q(SITES)

    def overflows(self, uids):
        return self.q(OVERFLOWS, uids=list(uids))

    def lines(self, site, cap):
        return self.q(LINES, id=site['id'], cap=float(cap))
