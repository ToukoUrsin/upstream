#!/usr/bin/env python3
"""Upstream: a tiny HTTP server around the embedded Relate store.
GET /                      the static app (web/)
GET /api/site/<id>?cap=m   everything upstream of one bathing water, the 5 km circle, the live status
GET /api/health            ok
The static shell is served before the store finishes opening, so a cold start shows the app at once."""
import json, os, sys, time, threading, urllib.request, urllib.parse, mimetypes, gzip, re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import queries
from queries import Store

WEB = os.path.join(ROOT, 'web')
# Relate connections are thread-affine: one worker thread opens the store and runs every query.
from concurrent.futures import ThreadPoolExecutor
db = ThreadPoolExecutor(max_workers=1)
store, SITES = None, {}
def open_store():
    global store, SITES
    store = Store(os.environ.get('STORE', os.path.join(ROOT, 'store', 'upstream.rl')))
    SITES = {x['id']: x for x in store.sites()}
    print('store open', file=sys.stderr)
LIVE_MAP = json.load(open(os.path.join(HERE, 'live_map.json')))
snap = json.load(open(os.path.join(HERE, 'live_snapshot.json')))
live = {'fetched': snap['fetched'], 'status': snap['status'], 'source': 'snapshot'}
SOURCES = json.load(open(os.path.join(ROOT, 'scripts', 'live_sources.json')))
CAPS = {10000, 25000, 50000}

def arcgis(layer):
    out, off = [], 0
    while True:
        q = urllib.parse.urlencode({'where': '1=1', 'outFields': '*', 'resultOffset': off, 'resultRecordCount': 1000, 'returnGeometry': 'false', 'f': 'json'})
        with urllib.request.urlopen(layer.rstrip('/') + '/query?' + q, timeout=30) as r: d = json.load(r)
        if 'error' in d: raise RuntimeError(d['error'])
        fs = d.get('features') or []
        out += [f['attributes'] for f in fs]
        if not fs or not d.get('exceededTransferLimit'): return out
        off += len(fs)

def refresh_live():
    while True:
        status, ok = dict(live['status']), 0
        for name, url in SOURCES.items():
            try:
                for a in arcgis(url):
                    a = {k[:1].upper() + k[1:]: v for k, v in a.items()}  # one feed uses lowerCamel field names
                    uid = LIVE_MAP.get(a.get('Id'))
                    if uid: status[uid] = [a.get('Status'), a.get('StatusStart'), a.get('LatestEventEnd')]
                ok += 1
            except Exception as e:
                print('live source failed', name, e, file=sys.stderr)
        if ok:
            live.update(fetched=time.time(), status=status, source=f'{ok} of {len(SOURCES)} company feeds')
        time.sleep(600)

def site_payload(sid, cap):
    return db.submit(_site_payload, sid, cap).result(timeout=60)

def _site_payload(sid, cap):
    site = SITES.get(sid)
    if not site: return None
    t0 = time.perf_counter()
    if True:
        up = store.upstream(site, cap) if (site['reach'] is not None or site['mouths']) else {}
        circle = store.circle(site, 5000)
        up_any = store.upstream(site, 1e9) if site['reach'] is not None else {}
        if site['kind'] in ('coast', 'estuary'): direct = store.direct(site, 2000)
        else: direct = {u: m for u, m in store.lake_direct(site).items() if u not in up}; up_any.update(direct)
        listed = store.listed(site)
        lines = store.lines(site, cap) if (site['reach'] is not None or site['mouths']) else []
        ids = set(up) | set(circle) | set(direct) | listed
        info = {r['uid']: r for r in store.overflows(ids)}
    ms = round((time.perf_counter() - t0) * 1000)
    def row(u):
        r = dict(info[u]); st = live['status'].get(u)
        r['live'] = st[0] if st else None; r['live_since'] = st[1] if st else None; r['live_last_end'] = st[2] if st else None
        r['river_m'] = up.get(u); r['in_circle'] = u in circle; r['circle_m'] = circle[u]['m'] if u in circle else None
        r['listed'] = u in listed; r['direct'] = u in direct
        if u in up: r['role'] = 'upstream'
        elif u in direct: r['role'] = 'direct'
        elif u in circle and not circle[u]['on_river']: r['role'] = 'unmapped'
        elif u in circle and site['reach'] is not None and u in up_any: r['role'] = 'upstream_far'
        elif u in circle and site['reach'] is not None: r['role'] = 'not_connected'
        else: r['role'] = 'other'
        return r
    rows = sorted((row(u) for u in ids if u in info), key=lambda r: (r['river_m'] if r['river_m'] is not None else 1e12, r['circle_m'] or 0))
    return dict(site=dict(id=site['id'], name=site['name'], kind=site['kind'], classification=site['classification'], district=site['district'],
                          lon=site['lon'], lat=site['lat'], river=site['river'], on_network=site['reach'] is not None or site['mouths'] > 0),
                cap=cap, overflows=rows, lines=[[l['i'], l['line']] for l in lines],
                live=dict(fetched=live['fetched'], source=live['source']), query_ms=ms,
                cypher=(queries.UPSTREAM if site['reach'] is not None else queries.UPSTREAM_COAST).strip())

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ctype, cache='no-store'):
        if 'gzip' in (self.headers.get('Accept-Encoding') or '') and len(body) > 1024:
            body = gzip.compress(body, 6); self.send_response(code); self.send_header('Content-Encoding', 'gzip')
        else: self.send_response(code)
        self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control', cache)
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        p = urllib.parse.urlparse(self.path); path = p.path
        if path == '/api/health': return self.send(200, b'ok', 'text/plain')
        m = re.fullmatch(r'/api/site/([A-Za-z0-9._-]{1,40})', path)
        if m:
            qs = urllib.parse.parse_qs(p.query)
            try: cap = int((qs.get('cap') or ['25000'])[0])
            except ValueError: cap = 25000
            if cap not in CAPS: cap = 25000
            d = site_payload(m.group(1), cap)
            if d is None: return self.send(404, b'{"error":"no such bathing water"}', 'application/json')
            return self.send(200, json.dumps(d, separators=(',', ':')).encode(), 'application/json')
        if path == '/': path = '/index.html'
        f = os.path.normpath(os.path.join(WEB, path.lstrip('/')))
        if not f.startswith(WEB) or not os.path.isfile(f):
            f = os.path.join(WEB, 'index.html')
        ctype = mimetypes.guess_type(f)[0] or 'application/octet-stream'
        if ctype.startswith('text/') or ctype in ('application/javascript', 'application/json'): ctype += '; charset=utf-8'
        cache = 'public, max-age=31536000, immutable' if '/vendor/' in f or '/fonts/' in f else 'no-cache'
        self.send(200, open(f, 'rb').read(), ctype, cache)

if __name__ == '__main__':
    db.submit(open_store)
    if os.environ.get('LIVE', '1') == '1': threading.Thread(target=refresh_live, daemon=True).start()
    port = int(os.environ.get('PORT', '8080'))
    print('listening on', port, file=sys.stderr)
    ThreadingHTTPServer(('0.0.0.0', port), H).serve_forever()
