"""Live overflow status, written into the graph.
Every 10 minutes the server reads the nine water companies' public storm overflow feeds (ArcGIS), compares each
monitor with what the graph holds, and writes only the changes in one Relate transaction:
  SET o.status, o.status_since, o.last_end, o.checked     on each (:Overflow) whose status changed
  (:Overflow)-[:HAD]->(:Spill {start, first_seen, end})   one node per spill the server has seen start
  (:FeedRun {at, sources, changed})                        one node per refresh, for provenance
status: 1 spilling, 0 not spilling, -1 monitor offline (the feeds' own codes)."""
import json, time, urllib.request, urllib.parse, sys

def arcgis(layer):
    out, off = [], 0
    while True:
        q = urllib.parse.urlencode({'where': '1=1', 'outFields': '*',
                                    'resultOffset': off, 'resultRecordCount': 2000, 'returnGeometry': 'false', 'f': 'json'})
        req = urllib.request.Request(layer.rstrip('/') + '/query?' + q, headers={'User-Agent': 'upstream-demo'})
        with urllib.request.urlopen(req, timeout=30) as r: d = json.load(r)
        if 'error' in d: raise RuntimeError(d['error'])
        fs = d.get('features') or []
        out += [f['attributes'] for f in fs]
        if not fs or not d.get('exceededTransferLimit'): return out
        off += len(fs)


def fetch(sources, live_map):
    """{overflow uid: (status, status_since, last_end)} from every feed that answers, and how many answered."""
    status, ok = {}, 0
    for name, url in sources.items():
        try:
            for a in arcgis(url):
                a = {k[:1].upper() + k[1:]: v for k, v in a.items()}  # one feed uses lowerCamel field names
                uid = live_map.get(a.get('Id'))
                if uid: status[uid] = (a.get('Status'), a.get('StatusStart'), a.get('LatestEventEnd'))
            ok += 1
        except Exception as e:
            print('live source failed', name, e, file=sys.stderr)
    return status, ok


CURRENT = 'MATCH (o:Overflow) WHERE o.checked IS NOT NULL RETURN o.uid AS uid, o.status AS s, o.status_since AS since, o.last_end AS e'
WRITE_STATUS = 'UNWIND $rows AS r MATCH (o:Overflow {uid: r.uid}) SET o.status = r.s, o.status_since = r.since, o.last_end = r.e, o.checked = $t'
SPILL_START = '''UNWIND $rows AS r MATCH (o:Overflow {uid: r.uid})
MERGE (o)-[:HAD]->(e:Spill {uid: r.uid, start: r.since}) ON CREATE SET e.first_seen = $t'''
SPILL_END = '''UNWIND $rows AS r MATCH (:Overflow {uid: r.uid})-[:HAD]->(e:Spill) WHERE e.end IS NULL SET e.end = coalesce(r.e, $now)'''
RUN = 'CREATE (:FeedRun {at: $t, sources: $ok, changed: $n})'


def ingest(store, status, ok, now=None):
    """Write the differences in one transaction. Returns how many overflows changed."""
    now = now or time.time()
    cur = {r['uid']: (r['s'], r['since'], r['e']) for r in store.q(CURRENT)}
    changed = [dict(uid=u, s=v[0], since=v[1], e=v[2]) for u, v in status.items() if cur.get(u) != tuple(v)]
    started = [r for r in changed if r['s'] == 1 and r['since'] is not None and (cur.get(r['uid']) or (None,))[0] != 1]
    ended = [r for r in changed if r['s'] != 1 and (cur.get(r['uid']) or (None,))[0] == 1]
    c = store.conn
    c.autocommit = False
    try:
        for k in range(0, len(changed), 500):
            c.execute(WRITE_STATUS, {'rows': changed[k:k + 500], 't': now})
        if started: c.execute(SPILL_START, {'rows': started, 't': now})
        if ended: c.execute(SPILL_END, {'rows': ended, 'now': now * 1000})
        c.execute(RUN, {'t': now, 'ok': ok, 'n': len(changed)})
        c.commit()
    except Exception:
        c.rollback(); raise
    finally:
        c.autocommit = True
    return len(changed), len(started), len(ended)
