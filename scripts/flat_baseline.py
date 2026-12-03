"""A fairer baseline for docs/agent-eval.json: the same model and the same questions, as an agent with SQL over flat tables
of the same data (every overflow with its company, receiving water, 2025 numbers, live status and location; every
bathing water; the links the companies declared) and a distance function, but no river network. This is what an agent
gets from the usual data without a graph: it can ask what is near a place, not what drains into it.

  OPENAI_BASE_URL=... OPENAI_API_KEY=... python scripts/flat_baseline.py   -> adds baseline_flat_tables to docs/agent-eval.json
"""
import json, math, os, sqlite3, sys, tempfile, time, urllib.request, urllib.error
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ['STORE_RW'] = os.path.join(tempfile.mkdtemp(), 'flat.rl'); os.environ['LIVE'] = '0'
sys.path.insert(0, os.path.join(ROOT, 'server')); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app
from evalcheck import check
app.db.submit(app.open_store).result()
q = lambda st: app.on_db(lambda: app.S['store'].q(st))

db = sqlite3.connect(':memory:', check_same_thread=False)
def dist_m(a, b, c, d):
    if None in (a, b, c, d): return None
    p, l = math.radians(c - a), math.radians(d - b)
    h = math.sin(p / 2) ** 2 + math.cos(math.radians(a)) * math.cos(math.radians(c)) * math.sin(l / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))
db.create_function('dist_m', 4, dist_m)
db.execute('CREATE TABLE overflows (uid TEXT, site TEXT, company TEXT, receiving TEXT, spills INT, hours REAL, status INT, lat REAL, lon REAL)')
db.execute('CREATE TABLE bathing_waters (id TEXT, name TEXT, kind TEXT, classification TEXT, district TEXT, lat REAL, lon REAL)')
db.execute('CREATE TABLE listed_for (overflow_uid TEXT, bathing_water_id TEXT)')
db.executemany('INSERT INTO overflows VALUES (?,?,?,?,?,?,?,?,?)', [tuple(r.values()) for r in q(
    'MATCH (o:Overflow) RETURN o.uid, o.site, o.company, o.receiving, o.spills, o.hours, o.status, o.loc.latitude, o.loc.longitude')])
db.executemany('INSERT INTO bathing_waters VALUES (?,?,?,?,?,?,?)', [tuple(r.values()) for r in q(
    'MATCH (b:BathingWater) RETURN b.id, b.name, b.kind, b.classification, b.district, b.loc.latitude, b.loc.longitude')])
db.executemany('INSERT INTO listed_for VALUES (?,?)', [tuple(r.values()) for r in q('MATCH (o:Overflow)-[:LISTED_FOR]->(b:BathingWater) RETURN o.uid, b.id')])
db.commit()

SYSTEM = '''You answer questions about storm overflows (sewage spills) in England with SQL (SQLite) over these tables:
overflows(uid, site, company, receiving, spills, hours, status, lat, lon)   every overflow; spills/hours: 2025 annual return;
   receiving: the water the company says it spills into; status: 1 spilling now, 0 not, -1 monitor offline, null no feed
bathing_waters(id, name, kind, classification, district, lat, lon)          kind: river, lake, coast or estuary
listed_for(overflow_uid, bathing_water_id)                                  links the water companies declared in their 2025 returns
dist_m(lat1, lon1, lat2, lon2) gives the straight-line distance in metres. There is no river network: to judge what drains
into a place, use the receiving water names, the declared links and distances as best you can. At most 30 rows come back.
Answer in at most 3 short sentences with one specific answer (a number, a name, or yes/no first), from the query results.'''
TOOL = {'type': 'function', 'function': {'name': 'run_sql', 'description': 'Run one read-only SQLite query.',
        'parameters': {'type': 'object', 'properties': {'statement': {'type': 'string'}}, 'required': ['statement']}}}
A = app.agent
def chat(msgs, tools=True):
    body = {'model': A.MODEL, 'messages': msgs, 'max_tokens': 900}
    if tools: body['tools'] = [TOOL]
    req = urllib.request.Request(A.BASE + '/chat/completions', data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + A.KEY, 'Content-Type': 'application/json', 'User-Agent': 'upstream-eval'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 2: raise
            time.sleep(20)
def run_sql(st):
    if not st.lstrip().lower().startswith(('select', 'with')): return {'error': 'read-only: SELECT only'}
    try:
        cur = db.execute(st); cols = [c[0] for c in cur.description]
        return {'rows': [dict(zip(cols, r)) for r in cur.fetchmany(30)]}
    except Exception as e: return {'error': str(e)[:300]}
def ask(question):
    msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': question}]
    sql = []
    for _ in range(A.MAX_ROUNDS):     # the same step budget as the graph agent, then the same forced final answer
        m = chat(msgs)['choices'][0]['message']; calls = m.get('tool_calls') or []
        if not calls: return m.get('content') or '', sql
        msgs.append(m)
        for c in calls:
            st = json.loads(c['function']['arguments'] or '{}').get('statement', ''); sql.append(st)
            msgs.append({'role': 'tool', 'tool_call_id': c['id'], 'content': json.dumps(run_sql(st), default=str)[:6000]})
    msgs.append({'role': 'user', 'content': 'Stop calling tools. Answer now from the tool results above.'})
    return chat(msgs, tools=False)['choices'][0]['message'].get('content') or '', sql

path = os.path.join(ROOT, 'docs', 'agent-eval.json')
res = json.load(open(path))
out = []
for x in res['questions']:
    try: a, sql = ask(x['q'])
    except Exception as e: a, sql = 'ERROR ' + repr(e)[:200], []
    out.append(dict(q=x['q'], kind=x['kind'], answer=a, correct=check(x, a), sql=sql))
    print('flat', 'OK ' if out[-1]['correct'] else 'BAD', x['q'][:70], '->', a[:140].replace('\n', ' '), file=sys.stderr)
    time.sleep(4)
kinds = dict.fromkeys(o['kind'] for o in out)
res['baseline_flat_tables'] = dict(correct=sum(o['correct'] for o in out), n=len(out),
    by_kind={k: '%d/%d' % (sum(o['correct'] for o in out if o['kind'] == k), sum(1 for o in out if o['kind'] == k)) for k in kinds},
    how='The same model and questions, as an agent with SQL over flat tables of the same data (overflows with company, receiving water, 2025 numbers, live status and location; bathing waters; the companies\' declared links) and a distance function, but no river network; the same step budget and the same check.',
    measured=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), answers=out)
json.dump(res, open(path, 'w'), indent=1)
print('flat tables', res['baseline_flat_tables']['correct'], '/', len(out), res['baseline_flat_tables']['by_kind'], file=sys.stderr)
sys.stdout.flush(); sys.stderr.flush(); os._exit(0)
