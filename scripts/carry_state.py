#!/usr/bin/env python3
"""After a rebuild: carry what the server learned at run time from the previous store into the new one, so a rebuild
keeps it: each overflow's live status, the (:Spill) history, the (:FeedRun) provenance and the stored questions.
  python scripts/carry_state.py OLD.rl store/upstream.rl"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
from queries import Store
old, new = Store(sys.argv[1]), Store(sys.argv[2], read_only=False)
ov = old.q('MATCH (o:Overflow) RETURN o.uid AS uid, o.status AS s, o.status_since AS since, o.last_end AS e, o.checked AS c')
for k in range(0, len(ov), 5000):
    new.q('UNWIND $rows AS r MATCH (o:Overflow {uid: r.uid}) SET o.status = r.s, o.status_since = r.since, o.last_end = r.e, o.checked = r.c', rows=ov[k:k + 5000])
new.q('MATCH (e:Spill) DETACH DELETE e'); new.q('MATCH (f:FeedRun) DELETE f')
sp = old.q('MATCH (o:Overflow)-[:HAD]->(e:Spill) RETURN o.uid AS uid, properties(e) AS p')
for k in range(0, len(sp), 5000):
    new.q('UNWIND $rows AS r MATCH (o:Overflow {uid: r.uid}) CREATE (o)-[:HAD]->(e:Spill) SET e = r.p', rows=sp[k:k + 5000])
new.q('UNWIND $rows AS r CREATE (f:FeedRun) SET f = r.p', rows=old.q('MATCH (f:FeedRun) RETURN properties(f) AS p'))
qs = old.q('MATCH (x:Question) OPTIONAL MATCH (x)-[:ABOUT]->(b:BathingWater) RETURN properties(x) AS p, b.id AS id')
new.q('MATCH (x:Question) DETACH DELETE x')
new.q('UNWIND $rows AS r CREATE (x:Question) SET x = r.p WITH x, r MATCH (b:BathingWater {id: r.id}) CREATE (x)-[:ABOUT]->(b)', rows=[r for r in qs if r['id']])
new.q('UNWIND $rows AS r CREATE (x:Question) SET x = r.p', rows=[r for r in qs if not r['id']])
print('overflows', len(ov), 'spills', len(sp), 'questions', len(qs), file=sys.stderr)
new.conn.close()
