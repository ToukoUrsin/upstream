"""The upstream walk: one Cypher statement over a spanning tree of the river network.

FLOWS_TO joins 95,732 river reaches with 98,615 links. Braided rivers split and rejoin, so a quantified path pattern over
FLOWS_TO, (r)(()<-[:FLOWS_TO]-(x) WHERE ...){0,400}(u), enumerates every path to every reach: 4 s and 1.1 GB for 50 km
from Wallingford on the Thames, and out of memory unbounded. A river walk needs each reach once, not each path.

scripts/link_tree.py gives the graph a spanning tree. Each reach's MAIN link is the one on its longest route to the sea
(94,930 links); the other 3,437 links are SIDE. On a tree there is exactly one path from a reach to each reach above it,
so the same path pattern over MAIN returns each reach once. Water also arrives through side channels: a reach on a side
channel gets what was above the split through a SIDE link. The statement walks the tree, then four times collects the
SIDE links into what it has seen and walks the tree above each new one once (each reach is kept once, so the work grows
with the reaches, not with the paths). scripts/check_walk.py compares it with an exact walk over every FLOWS_TO link, one hop
per statement (reaches_by_hops below)."""


# every reach upstream of the starts within $cap metres along the river, with the reaches it flows into
ROUNDS = 4
_STAGE = '''OPTIONAL MATCH (y:Reach)<-[:SIDE]-(z:Reach) WHERE y IN seen AND NOT z IN seen AND z.d_out - r.d_out <= $cap
WITH r, seen, collect(DISTINCT z) AS zs
UNWIND (CASE WHEN zs = [] THEN [null] ELSE zs END) AS z
OPTIONAL MATCH (z)(()<-[:MAIN]-(x:Reach) WHERE x.d_out - r.d_out <= $cap)*(u:Reach)
WITH r, seen, collect(DISTINCT u) AS more
WITH r, seen + [m IN more WHERE NOT m IN seen] AS seen
'''
UP = ('''UNWIND $starts AS s
MATCH (r:Reach {i: s})
MATCH (r)(()<-[:MAIN]-(x:Reach) WHERE x.d_out - r.d_out <= $cap)*(u:Reach)
WITH r, collect(u) AS seen
''' + _STAGE * ROUNDS + '''UNWIND seen AS u
OPTIONAL MATCH (u)-[:FLOWS_TO]->(p:Reach)
RETURN u.i AS i, u.d_out AS d_out, collect(DISTINCT p.i) AS down''')
# the other direction, for a few overflows: is a start downstream of the overflow at all (up to $cap, e.g. 200 km)?
# The same walk down the tree: each reach has one MAIN link down, plus SIDE links into side channels.
_DSTAGE = '''UNWIND (CASE WHEN seen = [] THEN [null] ELSE seen END) AS y
OPTIONAL MATCH (y)-[:SIDE]->(z:Reach) WHERE NOT z IN seen AND z.d_out >= x.d_out - $cap
WITH x, os, seen, collect(DISTINCT z) AS zs
UNWIND (CASE WHEN zs = [] THEN [null] ELSE zs END) AS z
OPTIONAL MATCH (z)(()-[:MAIN]->(y:Reach) WHERE y.d_out >= x.d_out - $cap)*(u:Reach)
WITH x, os, seen, collect(DISTINCT u) AS more
WITH x, os, seen + [m IN more WHERE NOT m IN seen] AS seen
'''
DOWN = ('''UNWIND $uids AS uid
MATCH (o:Overflow {uid: uid})-[sp:SPILLS_INTO]->(x:Reach)
WITH x, collect({uid: uid, along: sp.along}) AS os
MATCH (x)(()-[:MAIN]->(y:Reach) WHERE y.d_out >= x.d_out - $cap)*(u:Reach)
WITH x, os, collect(u) AS seen
''' + _DSTAGE * 2 + '''UNWIND seen AS s
WITH x, os, s WHERE s.i IN $starts
UNWIND os AS o
RETURN o.uid AS uid, x.i AS reach, s.i AS start, o.along AS along, x.d_out - s.d_out + x.len * (1 - o.along) AS m''')
SPILLS = '''
UNWIND $ids AS i
MATCH (u:Reach {i: i})
MATCH (o:Overflow)-[sp:SPILLS_INTO]->(u)
RETURN o.uid AS uid, u.i AS reach, u.d_out AS d_out, u.len AS len, sp.along AS along
'''


START = 'UNWIND $ids AS i MATCH (r:Reach {i: i}) OPTIONAL MATCH (r)-[:MAIN]->(p:Reach) RETURN r.i AS i, r.d_out AS d_out, r.len AS len, p.i AS parent'


def reaches_upstream(q, starts, cap):
    """{reach id: d_out of the nearest start below it} for every reach at most cap metres up the river from a start.
    A lake site starts from every reach of the lake. Walking from each would cover the lake's upper reaches many times,
    so the statement starts only from the lowest ones (whose MAIN parent is not a start) and looks further by the lake's
    length; each reach's distance is then counted from the nearest start it flows down to."""
    info = {r['i']: r for r in q(START, ids=list(starts))}
    if not info: return {}
    roots = [i for i, r in info.items() if r['parent'] not in info]
    extent = max(r['d_out'] for r in info.values()) - min(info[i]['d_out'] for i in roots)
    d, down = {}, {}
    for r in q(UP, starts=roots, cap=float(cap + extent)):
        d[r['i']] = r['d_out']; down.setdefault(r['i'], set()).update(r['down'])
    if not extent: return {i: info[roots[0]]['d_out'] for i, x in d.items() if x - info[roots[0]]['d_out'] <= cap} if len(roots) == 1 else _bases(d, down, info, cap)
    return _bases(d, down, info, cap)


def _bases(d, down, info, cap):
    base, state = {}, {}
    for i0 in d:                      # downstream first (iterative depth-first order over the walked reaches)
        if i0 in state: continue
        st = [(i0, 0)]
        while st:
            u, k = st.pop()
            if k == 0:
                if u in state: continue
                state[u] = 1; st.append((u, 1))
                st.extend((v, 0) for v in down.get(u, ()) if v in d and v not in state)
            else:
                state[u] = 2
                b = [base[v] for v in down.get(u, ()) if v in base]
                if u in info: b.append(info[u]['d_out'])
                if b: base[u] = max(b)
    return {i: b for i, b in base.items() if d[i] - b <= cap}


def _offset(q, reach, along):
    """Metres from the point at fraction along a reach down to the reach's lower end (d_out counts from there)."""
    if reach is None or along is None: return 0.0
    r = q(START, ids=[reach])
    return r[0]['len'] * (1 - along) if r else 0.0


def overflows_upstream(q, starts, cap, site_reach=None, site_along=None):
    """{overflow uid: metres along the river from the overflow to the start}. When the start is a point on a reach (a
    sampling point or a tap), distances are measured from that point, and an overflow on the same reach counts only if
    it is above it (along <= site_along + 0.02)."""
    off = _offset(q, site_reach, site_along)
    reach_base = reaches_upstream(q, starts, cap + off)
    out = {}
    if not reach_base: return out, reach_base
    for r in q(SPILLS, ids=list(reach_base)):
        if r['reach'] == site_reach and site_along is not None and r['along'] > site_along + 0.02: continue
        m = max(0.0, r['d_out'] - reach_base[r['reach']] + r['len'] * (1 - r['along']) - off)
        if m <= cap and (r['uid'] not in out or m < out[r['uid']]): out[r['uid']] = round(m)
    return out, reach_base


def upstream_of(q, uids, starts, cap, site_reach=None, site_along=None):
    """{uid: metres along the river} for the given overflows that drain to a start within cap (the far check)."""
    out = {}
    if not uids or not starts: return out
    off = _offset(q, site_reach, site_along)
    for r in q(DOWN, uids=list(uids), starts=list(starts), cap=float(cap)):
        if r['reach'] == site_reach and r['start'] == site_reach and site_along is not None and r['along'] > site_along + 0.02: continue
        m = max(0.0, r['m'] - (off if r['start'] == site_reach else 0))
        if r['uid'] not in out or m < out[r['uid']]: out[r['uid']] = round(m)
    return out


HOP = '''
UNWIND $frontier AS i
MATCH (:Reach {i: i})<-[:FLOWS_TO]-(x:Reach)
WHERE x.d_out - $base <= $cap
RETURN DISTINCT x.i AS i
'''
def reaches_by_hops(q, starts, cap, max_hops=4000):
    """The exact walk, used only to check the one above: every FLOWS_TO link, one hop per statement, each reach kept once."""
    best = {}
    for s in q(START, ids=list(starts)):
        base, seen, frontier = s['d_out'], {s['i']}, [s['i']]
        for _ in range(max_hops):
            if not frontier: break
            frontier = [i for i in (r['i'] for r in q(HOP, frontier=frontier, base=float(base), cap=float(cap))) if i not in seen]
            seen.update(frontier)
        for i in seen:
            if i not in best or base > best[i]: best[i] = base
    return best
