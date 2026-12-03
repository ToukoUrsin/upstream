#!/usr/bin/env python3
"""Upstream: a small HTTP server around one embedded Relate store, which is both the river graph and the app's memory.

GET  /api/site/<id>?cap=m          every overflow upstream of a bathing water (river walk), the 5 km circle, live status
GET  /api/point?lat=&lon=&cap=m    the same for any point on a river (the reach nearest the point, within 600 m)
GET  /api/snap?lat=&lon=          the biggest river near a place (a town's centre), for "trace the river nearest"
GET  /api/paths?site=<id>|reach=<i>&uids=a,b   the river path (shortest FLOWS_TO path) from each overflow down to the water
GET  /api/asked?site=<id>           the questions already answered about a bathing water ((:Question)-[:ABOUT]->)
GET  /api/now                       bathing waters with an overflow spilling upstream right now (one-hop DRAINS_TO query)
POST /api/ask {q, site|lat,lon}     the question box: a tool-using agent over the graph (server/agent.py), with similar
                                    questions the graph already holds (full-text index over Question.text)
GET  /api/health

Writes into the same store while it serves: every 10 minutes the live feeds are diffed into it (server/live.py), and
every answered question is stored as a (:Question) node. Relate connections are thread-affine and a file has one
writer, so one worker thread owns the connection and runs every statement. The static shell is served before the
store finishes opening, so a cold start shows the app at once."""
import json, os, sys, time, threading, urllib.parse, mimetypes, gzip, re, shutil, collections
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import queries, walk, live, agent
from queries import Store

WEB = os.path.join(ROOT, 'web')
CAPS = {10000, 25000, 50000}
db = ThreadPoolExecutor(max_workers=1)
ready = threading.Event()
S = {'store': None, 'sites': {}}


def on_db(fn, *a):
    return db.submit(fn, *a).result(timeout=90)


def open_store():
    src = os.environ.get('STORE', os.path.join(ROOT, 'store', 'upstream.rl'))
    path = os.environ.get('STORE_RW', '/tmp/upstream.rl')   # the image's copy stays pristine; the server writes to its own
    if not os.path.exists(path): shutil.copyfile(src, path)
    st = Store(path, read_only=False)
    S['store'], S['sites'] = st, {x['id']: x for x in st.sites()}
    ready.set()
    st.q("CREATE FULLTEXT INDEX questions IF NOT EXISTS FOR (x:Question) ON EACH [x.text]")   # finds similar stored questions
    print('store open', path, file=sys.stderr)


FEED = 'MATCH (f:FeedRun) RETURN f.at AS at, f.sources AS sources, f.changed AS changed, f.note AS note ORDER BY f.at DESC LIMIT 1'


def feed():
    r = S['store'].q(FEED)
    return r[0] if r else None


def rows_for(st, ids, up, circle, direct, listed, far, on_network):
    info = {r['uid']: r for r in st.overflows(ids)}
    out = []
    for u in ids:
        if u not in info: continue
        r = dict(info[u])
        r['river_m'] = up.get(u); r['in_circle'] = u in circle; r['circle_m'] = circle[u]['m'] if u in circle else None
        r['listed'] = u in listed; r['direct'] = u in direct; r['far_m'] = far.get(u)
        on_river = r['river'] is not None
        if u in up: r['role'] = 'upstream'
        elif u in direct: r['role'] = 'direct'
        elif not on_river: r['role'] = 'unmapped'
        elif on_network and u in far: r['role'] = 'upstream_far'
        elif on_network: r['role'] = 'not_connected'
        else: r['role'] = 'other'
        out.append(r)
    out.sort(key=lambda r: (r['river_m'] if r['river_m'] is not None else 1e12, r['far_m'] or 1e12, r['circle_m'] or 0))
    return out


def walk_info(st, n0, base, t0):
    return dict(statements=st.n - n0, reaches=len(base), ms=round((time.perf_counter() - t0) * 1000), cypher=walk.UP.strip())


NAMES = {'W': 'Wales', 'S': 'Scotland', 'N': 'Northern Ireland'}
COUNTRIES = json.load(open(os.path.join(HERE, 'countries.json')))      # simplified ONS outlines (scripts/export_web.py)


def country_at(lon, lat):
    def inside(ring):
        c, j = False, len(ring) - 1
        for i in range(len(ring)):
            (xi, yi), (xj, yj) = ring[i], ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi: c = not c
            j = i
        return c
    for name, rings in COUNTRIES.items():
        if any(inside(r) for r in rings): return name
    return None


def outside(lines):
    """River walked outside England, where the overflow data (EA returns, English companies' feeds) has nothing."""
    o = [l for l in lines if l['ctry'] not in ('E', None)]
    if not o: return None
    return dict(km=round(sum(l['len'] or 0 for l in o) / 1000, 1), countries=sorted({NAMES[l['ctry']] for l in o}))


def _site(sid, cap):
    st, site = S['store'], S['sites'].get(sid)
    if not site: return None
    t0, n0 = time.perf_counter(), st.n
    up, base = st.walk(sid, cap)
    w = walk_info(st, n0, base, t0)
    on_network = site['reach'] is not None or site['mouths'] > 0
    direct = st.direct(site, 2000) if site['kind'] in ('coast', 'estuary') else {}
    direct = {u: m for u, m in direct.items() if u not in up}
    circle, listed = st.circle(site, 5000), st.listed(site)
    far = st.far(sid, [u for u in set(circle) | listed if u not in up and u not in direct]) if on_network else {}
    rows = rows_for(st, set(up) | set(circle) | set(direct) | listed, up, circle, direct, listed, far, on_network)
    _, sreach, salong = st.starts(sid)
    lines = st.lines(base, cut=(sreach, salong))
    # the company says these drain here, the river map says they cannot: a break in the map, or a wrong list
    broken = [r['uid'] for r in rows if r['listed'] and r['role'] == 'not_connected']
    return dict(site=dict(id=site['id'], name=site['name'], kind=site['kind'], classification=site['classification'], district=site['district'],
                          lon=site['lon'], lat=site['lat'], river=site['river'], on_network=on_network),
                cap=cap, overflows=rows, lines=[[l['i'], l['line']] for l in lines], walk=w, outside=outside(lines),
                broken=broken, feed=feed(), query_ms=round((time.perf_counter() - t0) * 1000))


def _point(lat, lon, cap, big=False, river=None):
    """big: the point is a place (a town's centre, from the agent), not a tap, so start where the search box would:
    the biggest river within 1.2 km (or the river the question names), at its nearest point."""
    st = S['store']
    t0, n0 = time.perf_counter(), st.n
    if big:
        b = st.snap_big(lon, lat, prefer=river)
        if b: lat, lon = b['lat'], b['lon']
    snap = st.snap_point(lon, lat)
    circle = st.circle_at(lon, lat, 5000)
    if snap is None:
        rows = rows_for(st, set(circle), {}, circle, {}, set(), {}, False)
        near = st.snap_point(lon, lat, radius=5000.0)
        nearest = dict(name=near['name'], lon=near.get('lon'), lat=near.get('lat'), snap_m=near['snap_m']) if near and near.get('lon') is not None else None
        country = country_at(lon, lat) or (NAMES.get(near['ctry'], 'England') if near else 'England')
        return dict(point=dict(lat=lat, lon=lon, river=None, nearest=nearest, country=country), cap=cap, overflows=rows, lines=[], walk=None, broken=[], feed=feed(),
                    query_ms=round((time.perf_counter() - t0) * 1000))
    up, base = st.walk_point(snap['i'], snap['along'], cap)
    w = walk_info(st, n0, base, t0)
    far = st.far_point(snap['i'], snap['along'], [u for u in circle if u not in up])
    rows = rows_for(st, set(up) | set(circle), up, circle, {}, set(), far, True)
    lines = st.lines(base, cut=(snap['i'], snap['along']))
    return dict(point=dict(lat=lat, lon=lon, river=snap['name'], form=snap['form'], snap_m=snap['snap_m'], reach=snap['i'],
                           country=NAMES.get(snap['ctry'], 'England'), alts=snap['alts']),
                cap=cap, overflows=rows, lines=[[l['i'], l['line']] for l in lines], walk=w, outside=outside(lines), broken=[], feed=feed(),
                query_ms=round((time.perf_counter() - t0) * 1000))


def _snap(lat, lon):
    """Where to start for a place rather than a tap: the biggest river within 1.2 km."""
    b = S['store'].snap_big(lon, lat)
    return dict(lat=b['lat'], lon=b['lon'], river=b['name'], snap_m=b['snap_m']) if b else dict(lat=lat, lon=lon, river=None)


NOW = '''
MATCH (o:Overflow)-[d:DRAINS_TO]->(b:BathingWater) WHERE o.status IN [1, -1]
RETURN b.id AS id, sum(CASE WHEN o.status = 1 THEN 1 ELSE 0 END) AS spilling, sum(CASE WHEN o.status = -1 THEN 1 ELSE 0 END) AS offline,
       min(CASE WHEN o.status = 1 THEN d.river_m END) AS nearest_m
'''


MEMORY = '''MATCH (x:Question) WITH count(x) AS questions
OPTIONAL MATCH (f:FeedRun) RETURN questions, count(f) AS feed_runs, min(f.at) AS first_feed'''


def _now():
    m = S['store'].q(MEMORY)[0]
    return dict(sites=S['store'].q(NOW), feed=feed(), cypher=NOW.strip(), memory=dict(m, booted=BOOTED))


# ---- tools the question box's agent can call (each runs on the db thread) ----
FIND = '''CALL db.index.fulltext.queryNodes('names', $q) YIELD node, score
RETURN labels(node)[0] AS type, node.id AS id, node.uid AS uid, coalesce(node.name, node.site) AS name,
       node.company AS company, node.district AS district, node.kind AS kind
ORDER BY CASE WHEN 'BathingWater' IN labels(node) THEN 0 ELSE 1 END, score DESC LIMIT 8'''


def _utc(ms):
    return time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(ms / 1000)) if ms else None


def compact(d, km):
    if d is None: return {'error': 'no such bathing water'}
    up = [r for r in d['overflows'] if r['role'] in ('upstream', 'direct')]
    st = lambda s: {1: 'spilling now', 0: 'not spilling', -1: 'monitor offline'}.get(s, 'no live feed')
    head = d.get('site') or d.get('point')
    return dict(place=head.get('name') or head.get('river'), river=head.get('river'), km=km,
                overflows_upstream=len(up), hours_2025=int(sum(r['hours'] or 0 for r in up) + 0.5),   # half up, as the page rounds
                live_unknown=sum(1 for r in up if r['status'] is None), outside_england_km=(d.get('outside') or {}).get('km', 0),
                spilling_now=[dict(site=r['site'], company=r['company'], into=r['receiving'], river_km=round((r['river_m'] or 0) / 1000, 1), spilling_since_utc=_utc(r['status_since'])) for r in up if r['status'] == 1],
                monitors_offline=sum(1 for r in up if r['status'] == -1),
                nearest=[dict(site=r['site'], company=r['company'], into=r['receiving'], river_km=round((r['river_m'] or 0) / 1000, 1), hours_2025=r['hours'], spills_2025=r['spills'], now=st(r['status'])) for r in up[:12]],
                most_hours=[dict(site=r['site'], company=r['company'], into=r['receiving'], river_km=round((r['river_m'] or 0) / 1000, 1), hours_2025=r['hours'], spills_2025=r['spills'], now=st(r['status']))
                            for r in sorted(up, key=lambda r: -(r['hours'] or 0))[:5]],
                companies=sorted({r['company'] for r in up if r['company']}),
                company_listed_not_connected=len(d.get('broken') or []),
                feed_checked_utc=_utc(((d.get('feed') or {}).get('at') or 0) * 1000), tidal=(head.get('form') == 'tidalRiver' or head.get('kind') in ('coast', 'estuary')))


def t_cypher(statement, params):
    c = S['store'].conn
    c.statement_timeout = 3          # seconds: Relate cancels the statement and the connection stays usable
    try:
        cur = c.execute(statement, params)
        return [dict(r) for r in cur.fetchmany(30)]
    finally:
        c.statement_timeout = None


DOWN = '''MATCH (o:Overflow {uid: $uid})-[:SPILLS_INTO]->(a:Reach)
MATCH (a)(()-[:MAIN]->(x:Reach) WHERE a.d_out - x.d_out <= 200000)*(r:Reach)
MATCH (b:BathingWater)-[:SAMPLED_AT]->(r)
RETURN DISTINCT b.id AS id
UNION
MATCH (o:Overflow {uid: $uid})-[:DRAINS_TO]->(b:BathingWater) RETURN b.id AS id'''


def t_drains(uid, sid, lat, lon):
    """Does this overflow drain to this bathing water (or river point), and how far up the river is it (up to 200 km)?
    With neither: every bathing water it drains to, up to 200 km down the river."""
    st = S['store']
    o = st.overflows([uid])
    if not o: return {'error': 'no overflow with uid ' + str(uid)}
    o = o[0]
    if not sid and (lat is None or lon is None):
        found = []
        for r in st.q(DOWN, uid=uid):
            m = st.far(r['id'], [uid]).get(uid) if r['id'] in S['sites'] else None
            if m is not None: found.append(dict(bathing_water=S['sites'][r['id']]['name'], id=r['id'], river_km=round(m / 1000, 1)))
        return dict(overflow=o['site'], company=o['company'], into=o.get('receiving'), looked_km=200,
                    bathing_waters_downstream=sorted(found, key=lambda f: f['river_km']),
                    note='every bathing water this overflow drains to within 200 km down the river, nearest first')
    if sid:
        if sid not in S['sites']: return {'error': 'no bathing water with id ' + str(sid)}
        far = st.far(sid, [uid])
        place = S['sites'][sid]['name']
    else:
        snap = st.snap_point(lon, lat)
        if snap is None: return {'error': 'no river within 600 m of that point'}
        far = st.far_point(snap['i'], snap['along'], [uid])
        place = snap['name'] or 'unnamed river'
    m = far.get(uid)
    return dict(overflow=o['site'], company=o['company'], place=place, drains_here=m is not None,
                river_km=round(m / 1000, 1) if m is not None else None,
                note=None if m is not None else 'not upstream within 200 km of river on the river map (downstream, another river, or not on a mapped river)')


def t_schema():
    q = S['store'].q
    return dict(labels=[r['label'] for r in q('CALL db.labels()')], relationships=[r['relationshipType'] for r in q('CALL db.relationshipTypes()')],
                properties=[r['propertyKey'] for r in q('CALL db.propertyKeys()')])


OPS = dict(
    find=lambda lq: S['store'].q(FIND, q=lq),
    upstream=lambda sid, km: compact(_site(sid, int(max(1, min(km, 50)) * 1000)), min(km, 50)),
    upstream_at=lambda lat, lon, km, river=None: compact(_point(lat, lon, int(max(1, min(km, 50)) * 1000), big=True, river=river), min(km, 50)),
    cypher=t_cypher, schema=t_schema, drains_to=lambda uid, sid, lat, lon: t_drains(uid, sid, lat, lon))
AG = agent.Agent(on_db, OPS)

REMEMBER = '''CREATE (x:Question {key: $key, ctx: $ctx, text: $text, answer: $answer, model: $model, at: $at, steps: $steps})
WITH x OPTIONAL MATCH (b:BathingWater {id: $site})
FOREACH (_ IN CASE WHEN b IS NULL THEN [] ELSE [1] END | CREATE (x)-[:ABOUT]->(b))'''
# similar questions already answered in the same place (full-text over Question.text), and the questions asked about one
# bathing water
# Only questions the agent answered with the graph (it called a tool) are offered, and only plain questions: visitors'
# text is shown to other visitors, so anything that looks like instructions, code or a link is left out.
RELATED = '''CALL db.index.fulltext.queryNodes('questions', $q) YIELD node, score
WITH node, score WHERE score >= 0.5 AND node.ctx = $ctx AND node.key <> $key AND node.steps <> '[]'
WITH node.text AS text, max(score) AS s RETURN text ORDER BY s DESC LIMIT 10'''
ASKED = '''MATCH (x:Question)-[:ABOUT]->(:BathingWater {id: $id}) WHERE x.steps <> '[]' WITH x.text AS text, max(x.at) AS at
RETURN text, at ORDER BY at DESC LIMIT 20'''
STOPW = set('a an the of in on at to for from by with and or is are was were be do does did any this that it its there what '
            'which who how many much me my i you your can will would should whats near '
            'storm overflow overflows drain drains into river upstream right now them sewage'.split())   # every question here says these
NOT_SHOWN = re.compile(r'ignore|instruction|prompt|system|password|token|api.?key|http|www\.|\b(create|delete|merge|detach|drop|set|remove)\b|[<>{}\[\]`$\\]', re.I)
def showable(t): return 3 <= len(t) <= 140 and not NOT_SHOWN.search(t)
def content_words(t): return {w[:-1] if len(w) > 3 and w.endswith('s') else w for w in re.findall(r'[a-z0-9]+', t.lower()) if w not in STOPW}
def similar(a, b):
    """Share of content words in common (Jaccard): 'Which upstream overflow spilled the most hours in 2025?' and 'Which
    overflow spilled most in 2025?' share 3 of 5."""
    A, B = content_words(a), content_words(b)
    return len(A & B) / len(A | B) if A and B else 0.0
RECALL = '''MATCH (x:Question {key: $key, ctx: $ctx}) RETURN x.answer AS answer, x.model AS model, x.at AS at, x.steps AS steps
ORDER BY x.at DESC LIMIT 1'''
LIVE_Q = re.compile(r'\b(now|right now|currently|current|today|tonight|live|at the moment|spilling|is it safe)\b', re.I)
LIVE_A = re.compile(r'\b(spilling now|now spilling|right now|currently|at the moment|live (check|status|feed)|monitors? (is |are )?offline|not spilling|reported spilling|are spilling|is spilling)\b', re.I)
BOOTED = time.time()
hits = collections.defaultdict(list)


def limited(ip):
    now = time.time()
    h = hits[ip] = [t for t in hits[ip] if now - t < 600]
    g = hits['*'] = [t for t in hits['*'] if now - t < 3600]
    if len(h) >= 20 or len(g) >= 120: return True
    h.append(now); g.append(now); return False


def parse_q(body):
    text = ' '.join(str(body.get('q') or '').split())[:300]
    site = body.get('site') if body.get('site') in S['sites'] else None
    ctx = {}
    if site: ctx = dict(site=site, name=S['sites'][site]['name'])
    elif body.get('lat') is not None:
        try: ctx = dict(lat=float(body['lat']), lon=float(body['lon']))
        except (TypeError, ValueError): ctx = {}
    key = re.sub(r'[^a-z0-9 ]', '', text.lower())
    ctxk = site or ('%.4f,%.4f' % (ctx['lat'], ctx['lon']) if 'lat' in ctx else '')
    return text, site, ctx, key, ctxk


# the river path from each overflow down to the water (the shortest FLOWS_TO path, one statement), drawn as "the graph
# behind this page"
PATHS = '''UNWIND $uids AS u
MATCH (o:Overflow {uid: u})-[:SPILLS_INTO]->(a:Reach)
MATCH (t:Reach) WHERE t.i IN $starts
MATCH p = shortestPath((a)-[:FLOWS_TO*0..]->(t))
RETURN u AS uid, [n IN nodes(p) | {i: n.i, name: n.name, form: n.form, len: n.len}] AS path'''


def paths(starts, uids):
    t0 = time.time()
    rows = on_db(lambda: S['store'].q(PATHS, uids=uids, starts=starts))
    best = {}
    for r in rows:
        if r['uid'] not in best or len(r['path']) < len(best[r['uid']]): best[r['uid']] = r['path']
    return {'cypher': PATHS, 'ms': round((time.time() - t0) * 1000), 'paths': [{'uid': u, 'path': best[u]} for u in uids if u in best]}


def related(text, key, ctx):
    words = ' '.join(re.findall(r'[A-Za-z0-9]+', text))
    try: rows = on_db(lambda: S['store'].q(RELATED, q=words, key=key, ctx=ctx)) if words else []
    except Exception as e: print('related failed', repr(e)[:200], file=sys.stderr); return []
    return [r['text'] for r in rows if showable(r['text']) and similar(text, r['text']) >= 0.5][:3]


def ask(body, ip):
    code, out = _ask(body, ip)
    if code == 200:     # point to similar questions the graph already holds
        text, _, _, key, ctxk = parse_q(body)
        out['related'] = related(text, key, ctxk)
    return code, out


def _ask(body, ip):
    text, site, ctx, key, ctxk = parse_q(body)
    if len(text) < 3: return 400, {'error': 'Ask a question about a river, lake or beach.'}
    mem = on_db(lambda: S['store'].q(RECALL, key=key, ctx=ctxk))
    # a stored answer is reused for good, unless the question or the answer is about live status and the feeds have been
    # read since it was given
    f = on_db(feed)
    if mem and (not (LIVE_Q.search(text) or LIVE_A.search(mem[0]['answer'] or '')) or mem[0]['at'] >= ((f or {}).get('at') or 0)):
        return 200, dict(mem[0], steps=json.loads(mem[0]['steps']), source='memory')
    if limited(ip):
        if mem: return 200, dict(mem[0], steps=json.loads(mem[0]['steps']), source='memory-stale')
        return 429, {'error': 'Too many questions from here just now. Try again in a few minutes.'}
    try:
        r = AG.ask(text, ctx)
    except Exception as e:
        print('ask failed', repr(e)[:300], file=sys.stderr)
        if mem: return 200, dict(mem[0], steps=json.loads(mem[0]['steps']), source='memory-stale')
        return 503, {'error': 'The language model is not answering right now (this demo has a spending cap and a rate limit). Everything else on the page works without it; try again in a minute.'}
    at = time.time()
    if r.get('failed') or not r['answer'] or not any(not s.get('error') for s in r['steps']): return 200, dict(r, at=at, source='model')     # a failed run, or a reply that read no data (a refusal, an off-topic question, only refused queries), is not remembered
    on_db(lambda: S['store'].q(REMEMBER, key=key, ctx=ctxk, text=text, answer=r['answer'], model=r['model'], at=at,
                                steps=json.dumps(r['steps']), site=site or ''))
    return 200, dict(r, at=at, source='model', stored=not mem)


def refresh_live():
    m = json.load(open(os.path.join(HERE, 'live_map.json')))
    sources = json.load(open(os.path.join(ROOT, 'scripts', 'live_sources.json')))
    ready.wait()
    while True:
        try:
            status, ok = live.fetch(sources, m)
            if ok:
                n = on_db(live.ingest, S['store'], status, ok)
                print('live', ok, 'feeds; changed, started, ended', n, file=sys.stderr)
        except Exception as e:
            print('live refresh failed', repr(e)[:300], file=sys.stderr)
        time.sleep(600)


CACHE = os.path.join(ROOT, 'cache')


def cached(path, qs):
    """The build-time answer (server/precache.py) for the home page or a bathing water's default 25 km page, or None."""
    if path == '/api/now': f = os.path.join(CACHE, 'now.json')
    else:
        m = re.fullmatch(r'/api/site/([A-Za-z0-9._-]{1,40})', path)
        if not m or (qs.get('cap') or ['25000'])[0] != '25000': return None
        f = os.path.join(CACHE, 'site', m.group(1) + '.json')
    try: return open(f, 'rb').read()
    except OSError: return None


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass

    def send(self, code, body, ctype, cache='no-store'):
        if 'gzip' in (self.headers.get('Accept-Encoding') or '') and len(body) > 1024:
            body = gzip.compress(body, 6); self.send_response(code); self.send_header('Content-Encoding', 'gzip')
        else: self.send_response(code)
        self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control', cache)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)

    def js(self, code, d):
        return self.send(code, json.dumps(d, separators=(',', ':'), default=str).encode(), 'application/json')

    def ip(self):
        return self.headers.get('Fly-Client-IP') or self.client_address[0]

    def do_GET(self):
        p = urllib.parse.urlparse(self.path); path = p.path; qs = urllib.parse.parse_qs(p.query)
        if path == '/api/health': return self.send(200, b'ok', 'text/plain')
        if path.startswith('/api/'):
            if not ready.is_set():          # waking from sleep: answer from the build-time copy while the store opens
                c = cached(path, qs)
                if c: return self.send(200, c, 'application/json')
            if not ready.wait(30): return self.js(503, {'error': 'starting up'})
            try: cap = int((qs.get('cap') or ['25000'])[0])
            except ValueError: cap = 0
            if cap not in CAPS: return self.js(400, {'error': 'cap must be 10000, 25000 or 50000 (metres of river).'})
            m = re.fullmatch(r'/api/site/([A-Za-z0-9._-]{1,40})', path)
            if m:
                d = on_db(_site, m.group(1), cap)
                return self.js(404, {'error': 'no such bathing water'}) if d is None else self.js(200, d)
            if path == '/api/point':
                try: lat, lon = float(qs['lat'][0]), float(qs['lon'][0])
                except Exception: return self.js(400, {'error': 'Give lat and lon as numbers.'})
                if not (49.8 < lat < 55.9 and -6.5 < lon < 2):
                    return self.js(400, {'error': 'This point is outside England. Upstream covers England, where the storm overflow data comes from.'})
                return self.js(200, on_db(_point, lat, lon, cap))
            if path == '/api/now': return self.js(200, on_db(_now))
            if path == '/api/snap':
                try: lat, lon = float(qs['lat'][0]), float(qs['lon'][0])
                except Exception: return self.js(400, {'error': 'Give lat and lon as numbers.'})
                return self.js(200, on_db(_snap, lat, lon))
            if path == '/api/paths':
                uids = [u for u in (qs.get('uids') or [''])[0].split(',') if re.fullmatch(r'[A-Za-z0-9_-]{1,40}', u)][:20]
                sid = (qs.get('site') or [''])[0]
                if sid:
                    if sid not in S['sites']: return self.js(404, {'error': 'no such bathing water'})
                    starts = on_db(lambda: S['store'].starts(sid))[0]
                else:
                    try: starts = [int((qs.get('reach') or [''])[0])]
                    except ValueError: return self.js(400, {'error': 'Give a site or a reach.'})
                if not uids or not starts: return self.js(200, {'paths': []})
                return self.js(200, paths(starts, uids))
            if path == '/api/asked':
                sid = (qs.get('site') or [''])[0]
                if sid not in S['sites']: return self.js(404, {'error': 'no such bathing water'})
                return self.js(200, [r for r in on_db(lambda: S['store'].q(ASKED, id=sid)) if showable(r['text'])][:5])
            return self.js(404, {'error': 'no such endpoint'})
        if path == '/': path = '/index.html'
        f = os.path.normpath(os.path.join(WEB, path.lstrip('/')))
        if not f.startswith(WEB) or not os.path.isfile(f):
            if '.' in os.path.basename(path): return self.send(404, b'not found', 'text/plain')
            f = os.path.join(WEB, 'index.html')
        ctype = mimetypes.guess_type(f)[0] or 'application/octet-stream'
        if ctype.startswith('text/') or ctype in ('application/javascript', 'application/json'): ctype += '; charset=utf-8'
        cache = 'public, max-age=31536000, immutable' if '/vendor/' in f or '/fonts/' in f else 'no-cache'
        self.send(200, open(f, 'rb').read(), ctype, cache)

    def do_HEAD(self):
        return self.do_GET()

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        n = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(min(n, 4096)) if n else b''
        if path != '/api/ask': return self.js(404, {'error': 'no such endpoint'})
        if not ready.wait(30): return self.js(503, {'error': 'starting up'})
        try: body = json.loads(raw or b'{}'); assert isinstance(body, dict)
        except Exception: return self.js(400, {'error': 'send JSON: {"q": "..."}'})
        code, d = ask(body, self.ip())
        return self.js(code, d)


if __name__ == '__main__':
    db.submit(open_store)
    if os.environ.get('LIVE', '1') == '1': threading.Thread(target=refresh_live, daemon=True).start()
    port = int(os.environ.get('PORT', '8080'))
    print('listening on', port, file=sys.stderr)
    ThreadingHTTPServer(('0.0.0.0', port), H).serve_forever()
