"""Accuracy of the question box's agent on held-out questions with known answers.

Each question's right answer is computed here from the graph (the same store and the same walk the pages use), then the
agent answers it through its tools, exactly as on the site, and a plain check looks for the right number, name or yes/no
in its reply. None of these questions is among the suggested questions or the examples in the agent's prompt.

  OPENAI_BASE_URL=... OPENAI_API_KEY=... python scripts/agent_eval.py [--truth-only]   -> docs/agent-eval.json
"""
import json, os, re, shutil, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = os.path.join(tempfile.mkdtemp(), 'eval.rl')
os.environ['STORE_RW'] = tmp
sys.path.insert(0, os.path.join(ROOT, 'server'))
import app

app.db.submit(app.open_store).result()
q = lambda st, **p: app.on_db(lambda: app.S['store'].q(st, **p))
site = lambda sid: app.on_db(app._site, sid, 25000)

GENERIC = set('stw wwtw wrc wtw cso sps sts sso cs ps st stws storm tank overflow overflows sewage sewer treatment works pumping station '
              'road lane street rd the at and of on in combined outfall emergency bridge mtrs metres downstream upstream river north south east west'.split())
def tokens(name):
    return [w for w in re.findall(r'[a-z]{4,}', (name or '').lower()) if w not in GENERIC]

QS = []
# 1-2. one place: how many drain in, and which spilled most (sites picked by rule: inland, 3+ overflows upstream)
inland = [s for s in app.S['sites'].values() if s['kind'] in ('river', 'lake')]
picked = []
for s in sorted(inland, key=lambda s: s['id']):
    d = site(s['id']); up = [o for o in d['overflows'] if o['role'] in ('upstream', 'direct')]
    if len(up) >= 3: picked.append((s, d, up))
picked = picked[::max(1, len(picked) // 8)][:8]
for i, (s, d, up) in enumerate(picked):
    QS.append(dict(kind='count_upstream', q='How many storm overflows drain into %s within 25 km of river?' % s['name'], truth=len(up)))
    if i % 2 == 0:
        top = max(up, key=lambda o: o['hours'] or 0)
        QS.append(dict(kind='most_hours_upstream', q='Which overflow upstream of %s spilled for the most hours in 2025?' % s['name'], truth=top['site'], truth_tokens=tokens(top['site'])[:1]))
# 3. yes/no: an overflow upstream, and one in the 5 km circle that the river says can't reach
yn = []
for i, (s, d, up) in enumerate(picked):
    nc = [o for o in d['overflows'] if o['role'] == 'not_connected' and tokens(o['site'])]
    want = 'yes' if i % 2 else 'no'
    if want == 'no' and not nc: want = 'yes'
    o = up[-1] if want == 'yes' else nc[0]
    if sum(1 for x in yn if x['truth'] == want) < 2: yn.append(dict(kind='is_upstream', q='Does the %s overflow drain into %s?' % (o['site'], s['name']), truth=want))
QS += yn
# 4. England-wide counts and rankings
for c in ['Severn Trent Water', 'Anglian Water', 'Southern Water']:
    n = q("MATCH (:Company {name: $c})-[:OPERATES]->(o:Overflow) RETURN count(o) AS n", c=c)
    if n and n[0]['n']: QS.append(dict(kind='company_count', q='How many storm overflows does %s run?' % c, truth=n[0]['n']))
r = q("MATCH (c:Company)-[:OPERATES]->(o:Overflow) RETURN c.name AS c, sum(o.hours) AS h ORDER BY h DESC LIMIT 1")[0]
QS.append(dict(kind='company_most_hours', q='Which water company\'s overflows spilled for the most hours in 2025?', truth=r['c'], truth_tokens=[r['c'].lower()]))
r = q("MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater) WHERE b.kind IN ['river', 'lake'] RETURN count(DISTINCT b) AS n")[0]
QS.append(dict(kind='sites_with_upstream', q='How many river or lake bathing waters have at least one storm overflow within 25 km upstream?', truth=r['n']))
# 5. two hops: which company runs most of the overflows draining into a place
for s, d, up in picked[::3][:3]:
    by = {}
    for o in up: by[o['company']] = by.get(o['company'], 0) + 1
    best = sorted(by.items(), key=lambda kv: -kv[1])
    if len(best) == 1 or best[0][1] > best[1][1]:
        QS.append(dict(kind='company_upstream', q='Which water company runs most of the storm overflows that drain into %s?' % s['name'], truth=best[0][0], truth_tokens=[best[0][0].lower()]))

WORDS = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split())}
def check(x, a):
    t = (a or '').lower()
    if not t or t.startswith('error'): return False
    if isinstance(x['truth'], int):
        nums = {int(n.replace(',', '')) for n in re.findall(r'\d[\d,]*', t)} | {WORDS[w] for w in re.findall(r'[a-z]+', t) if w in WORDS}
        return x['truth'] in nums
    if x['truth'] in ('yes', 'no'):
        neg = re.search(r"\b(no|not|doesn't|does not|isn't|is not|can't|cannot|won't|downstream of)\b", t[:160])
        return (x['truth'] == 'no') == bool(neg)
    return any(w in t for w in x['truth_tokens'])

if '--truth-only' in sys.argv:
    print(json.dumps(QS, indent=1)); sys.stdout.flush(); os._exit(0)
out = []
for x in QS:
    t0 = time.time()
    try: r = app.AG.ask(x['q'], {})
    except Exception as e: r = dict(answer='ERROR ' + repr(e)[:200], steps=[], model=None)
    ok = check(x, r['answer'])
    out.append(dict(x, answer=r['answer'], correct=ok, tools=[s['tool'] for s in r['steps']], model=r.get('model'), seconds=round(time.time() - t0, 1)))
    print('OK ' if ok else 'BAD', x['q'][:90], '->', (r['answer'] or '')[:160].replace('\n', ' '), file=sys.stderr)
    time.sleep(6)   # the demo's relay allows 30 model calls a minute
res = dict(measured=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), model=out[0]['model'], n=len(out), correct=sum(o['correct'] for o in out),
           by_kind={k: '%d/%d' % (sum(o['correct'] for o in out if o['kind'] == k), sum(1 for o in out if o['kind'] == k)) for k in dict.fromkeys(o['kind'] for o in out)},
           how='Answers checked by a plain rule: the right number appears, a distinctive word of the right name appears, or the reply starts yes or no correctly. Truth from the same store.',
           questions=out)
json.dump(res, open(os.path.join(ROOT, 'docs', 'agent-eval.json'), 'w'), indent=1)
print(res['correct'], '/', res['n'], res['by_kind'], file=sys.stderr)
shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
sys.stdout.flush(); sys.stderr.flush(); os._exit(0)   # skip the store's destructor at interpreter exit
