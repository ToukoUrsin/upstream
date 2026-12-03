"""The upstream walk, run in Relate one hop per statement.

A single quantified path pattern, (r)(()<-[:FLOWS_TO]-(x) WHERE ...){0,400}(u), enumerates every path to every reach.
On a braided river (the Thames at Oxford splits and rejoins dozens of times) the number of paths explodes: one 50 km
walk from Wallingford took 4 s and 1.1 GB, and an unbounded one ran out of memory. A river walk only needs each reach
once, so this expands the frontier one hop per Cypher statement and keeps every reach the first time it is seen.
Memory stays flat and a 50 km walk takes a few dozen small statements."""

HOP = '''
UNWIND $frontier AS i
MATCH (:Reach {i: i})<-[:FLOWS_TO]-(x:Reach)
WHERE x.d_out - $base <= $cap
RETURN DISTINCT x.i AS i
'''
START = 'UNWIND $ids AS i MATCH (r:Reach {i: i}) RETURN r.i AS i, r.d_out AS d_out'
SPILLS = '''
UNWIND $ids AS i
MATCH (u:Reach {i: i})
MATCH (o:Overflow)-[sp:SPILLS_INTO]->(u)
RETURN o.uid AS uid, u.i AS reach, u.d_out AS d_out, u.len AS len, sp.along AS along
'''
MAX_HOPS = 2000


def reaches_upstream(q, starts, cap):
    """starts: reach ids. Returns {reach id: d_out of the start it was reached from} for every reach whose
    route to a start is at most cap metres along the river (cap measured with d_out, the distance to the network end)."""
    seen = {}
    for s in q(START, ids=list(starts)):
        base = s['d_out']
        frontier = [s['i']]
        if s['i'] not in seen or seen[s['i']] > base: seen[s['i']] = base
        for _ in range(MAX_HOPS):
            if not frontier: break
            nxt = [r['i'] for r in q(HOP, frontier=frontier, base=float(base), cap=float(cap))]
            frontier = [i for i in nxt if i not in seen or seen[i] > base]
            for i in frontier: seen[i] = base
    return seen


def overflows_upstream(q, starts, cap, site_reach=None, site_along=None):
    """{overflow uid: metres along the river from the overflow to the start}. On the site's own reach an overflow counts
    only if it is above the sampling point (along <= site_along + 0.02)."""
    reach_base = reaches_upstream(q, starts, cap)
    out = {}
    if not reach_base: return out, reach_base
    for r in q(SPILLS, ids=list(reach_base)):
        if r['reach'] == site_reach and site_along is not None and r['along'] > site_along + 0.02: continue
        m = r['d_out'] - reach_base[r['reach']] + r['len'] * (1 - r['along'])
        if m <= cap and (r['uid'] not in out or m < out[r['uid']]): out[r['uid']] = round(m)
    return out, reach_base
