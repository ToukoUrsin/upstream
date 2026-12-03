#!/usr/bin/env python3
"""Stage 5 (optional, after link_sites.py): ask the question box's suggested questions once and store the answers in the store, so the
deployed demo can still show real answers (marked with their date) when its model budget runs out.
Needs OPENAI_BASE_URL / OPENAI_API_KEY / MODEL like the server. Writes (:Question)-[:ABOUT]->(:BathingWater)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
os.environ.setdefault('STORE_RW', os.path.join(os.path.dirname(__file__), '..', 'store', 'upstream.rl'))
import app

HOME = ['Which swim spots are spilling now?', 'Which company spilled most in 2025?', 'What drains into Windermere?']   # the app's chips
SITE = ['Is anything spilling upstream now?', 'Which overflow spilled most in 2025?', 'Who runs the overflows upstream?']
SITES = sys.argv[1:] or ['ukj1402-11946', 'uke4100-08901', 'ukd1203-45700', 'uki2203-11942', 'ukh1201-09801', 'ukj1403-11947', 'ukd1230-45775']

app.db.submit(app.open_store).result()
app.on_db(lambda st: st.q('MATCH (q:Question) DETACH DELETE q'), app.S['store'])   # answers from an older store are not kept
# answer from the current live status, as the server would
import json, live
m = json.load(open(os.path.join(app.HERE, 'live_map.json')))
status, ok = live.fetch(json.load(open(os.path.join(app.ROOT, 'scripts', 'live_sources.json'))), m)
print('live', ok, 'feeds; changed, started, ended', app.on_db(live.ingest, app.S['store'], status, ok), file=sys.stderr)
EXTRA = [('Is Bicester STW upstream of Wallingford Beach, and how far by river?', {'site': 'ukj1403-11947'})]   # shown in the demo film
jobs = [(q, {}) for q in HOME] + [(q, {'site': s}) for s in SITES for q in SITE] + EXTRA
for q, ctx in jobs:
    app.hits.clear()
    code, d = app.ask(dict(q=q, **ctx), 'seed')
    print(code, ctx.get('site', 'home'), q, '->', (d.get('answer') or d.get('error') or '')[:160].replace('\n', ' '), file=sys.stderr)
    time.sleep(0 if d.get('source') == 'memory' else 8)   # the relay allows 30 requests a minute
app.db.submit(lambda: app.S['store'].conn.close()).result()
