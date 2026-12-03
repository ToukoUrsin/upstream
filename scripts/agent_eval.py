"""Accuracy of the question box's agent on held-out questions with known answers.

Each question's right answer is computed here from the graph (the same store and the same walk the pages use), then the
agent answers it through its tools, exactly as on the site, and a plain check looks for the right number, name or yes/no
in its reply. None of these questions is among the suggested questions or the examples in the agent's prompt. The open_cypher
questions have no ready-made tool, so the agent writes its own Cypher; the paraphrases ask the place questions the way a
swimmer would. A baseline asks the same model the same questions with no tools and no graph.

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
# 6. open questions across England that no ready-made tool answers: the agent has to write its own Cypher (read_cypher)
r = q("MATCH (o:Overflow) WHERE o.hours > 2000 RETURN count(o) AS n")[0]
QS.append(dict(kind='open_cypher', q='How many storm overflows in England spilled for more than 2,000 hours in 2025?', truth=r['n']))
r = q("MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater {classification: 'Poor'}) RETURN count(DISTINCT b) AS n")[0]
QS.append(dict(kind='open_cypher', q='How many bathing waters rated Poor have at least one storm overflow draining to them?', truth=r['n']))
r = q("MATCH (o:Overflow)-[d:DRAINS_TO]->(b:BathingWater {kind: 'river'}) WHERE NOT d.direct RETURN b.name AS b, count(DISTINCT o) AS n ORDER BY n DESC LIMIT 2")
if r[0]['n'] > r[1]['n']: QS.append(dict(kind='open_cypher', q='Which river bathing water has the most storm overflows within 25 km upstream?', truth=r[0]['b'], truth_tokens=tokens(r[0]['b'])[:1]))
for c in ['Yorkshire Water', 'Wessex Water']:
    r = q("MATCH (:Company {name: $c})-[:OPERATES]->(o:Overflow) WHERE o.spills > 100 RETURN count(o) AS n", c=c)[0]
    QS.append(dict(kind='open_cypher', q='How many of %s\'s storm overflows spilled more than 100 times in 2025?' % c, truth=r['n']))
r = q("MATCH (c:Company)-[:OPERATES]->(o:Overflow)-[:DRAINS_TO]->(:BathingWater) WITH c, count(DISTINCT o) AS n RETURN c.name AS c, n ORDER BY n DESC LIMIT 2")
if r[0]['n'] > r[1]['n']: QS.append(dict(kind='open_cypher', q='Which water company has the most storm overflows that drain to a bathing water?', truth=r[0]['c'], truth_tokens=[r[0]['c'].lower()]))
# 6b. harder open questions: grouping, sums, averages and top-N lists over the whole graph (a list must name every one)
def topn(st, n, key, **p):
    r = q(st, **p)
    if len(r) > n and r[n - 1]['v'] == r[n]['v']: return None     # a tie at the cut: no clear answer
    return [x[key] for x in r[:n]]
t = topn("MATCH (o:Overflow) WHERE o.receiving IS NOT NULL AND o.receiving <> '' RETURN o.receiving AS k, sum(o.hours) AS v ORDER BY v DESC LIMIT 6", 3, 'k')
if t: QS.append(dict(kind='open_multi', q='Which three receiving waters, as the companies name them, took the most storm overflow spill hours in 2025?', truth=' / '.join(t), truth_all=[tokens(x)[:1] or [x.lower()] for x in t]))
t = topn("MATCH (c:Company)-[:OPERATES]->(o:Overflow) WHERE o.hours IS NOT NULL WITH c, avg(o.hours) AS v RETURN c.name AS k, v ORDER BY v DESC LIMIT 4", 3, 'k')
if t: QS.append(dict(kind='open_multi', q='Which three water companies had the highest average spill hours per overflow in 2025?', truth=' / '.join(t), truth_all=[[x.lower()] for x in t]))
r = q("MATCH (o:Overflow)-[:DRAINS_TO]->(:BathingWater) WHERE o.spills > 50 RETURN count(DISTINCT o) AS n")[0]
QS.append(dict(kind='open_multi', q='How many storm overflows that drain to a bathing water spilled more than 50 times in 2025?', truth=r['n']))
t = topn("MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater {classification: 'Excellent'}) RETURN b.name AS k, count(DISTINCT o) AS v ORDER BY v DESC LIMIT 2", 1, 'k')
if t: QS.append(dict(kind='open_multi', q='Which bathing water rated Excellent has the most storm overflows draining to it?', truth=t[0], truth_tokens=tokens(t[0])[:1]))
r = q("MATCH (o:Overflow) OPTIONAL MATCH (o)-[s:SPILLS_INTO]->() RETURN count(o) AS n, count(s) AS p")[0]
QS.append(dict(kind='open_multi', q='What percentage of storm overflows in the graph are placed on a mapped river? Round to a whole percent.', truth=round(100 * r['p'] / r['n'])))
t = topn("MATCH (c:Company)-[:OPERATES]->(o:Overflow)-[:DRAINS_TO]->(b:BathingWater) WHERE b.kind IN ['river', 'lake'] RETURN c.name AS k, count(DISTINCT o) AS v ORDER BY v DESC LIMIT 2", 1, 'k')
if t: QS.append(dict(kind='open_multi', q='Which water company runs the most storm overflows draining to river or lake bathing waters?', truth=t[0], truth_tokens=[t[0].lower()]))
t = topn("MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater) WITH b.district AS k, count(DISTINCT b) AS v WHERE k IS NOT NULL RETURN k, v ORDER BY v DESC LIMIT 2", 1, 'k')
if t: QS.append(dict(kind='open_multi', q='Which local authority district has the most bathing waters with at least one storm overflow draining to them?', truth=t[0], truth_tokens=[t[0].lower()]))
t = topn("MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater {kind: 'lake'}) RETURN b.name AS k, sum(o.hours) AS v ORDER BY v DESC LIMIT 2", 1, 'k')
if t: QS.append(dict(kind='open_multi', q='Which lake bathing water has the most 2025 spill hours from overflows draining to it?', truth=t[0], truth_tokens=tokens(t[0])[:1]))

# 7. the same place questions, worded the way a swimmer would ask them
for s, d, up in picked[1::2][:4]:
    QS.append(dict(kind='paraphrase', q="I'm swimming at %s this weekend. How many sewage overflows are upstream of me?" % s['name'], truth=len(up)))
    top = max(up, key=lambda o: o['hours'] or 0)
    QS.append(dict(kind='paraphrase', q="What's the worst sewage outfall above %s for hours spilled last year?" % s['name'], truth=top['site'], truth_tokens=tokens(top['site'])[:1]))

WORDS = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split())}
def check(x, a):
    t = (a or '').lower()
    if not t or t.startswith('error'): return False
    if isinstance(x['truth'], int):
        nums = {int(n.replace(',', '')) for n in re.findall(r'\d[\d,]*', t)} | {WORDS[w] for w in re.findall(r'[a-z]+', t) if w in WORDS}
        return x['truth'] in nums
    if x['truth'] in ('yes', 'no'):
        first = re.match(r'\W*(yes|no)\b', t)
        return bool(first) and first.group(1) == x['truth']
    if x.get('truth_all'): return all(any(w in t for w in ws) for ws in x['truth_all'])
    return any(w in t for w in x['truth_tokens'])

if '--truth-only' in sys.argv:
    print(json.dumps(QS, indent=1)); sys.stdout.flush(); os._exit(0)
out = []
for x in QS:
    t0 = time.time()
    try: r = app.AG.ask(x['q'], {})
    except Exception as e: r = dict(answer='ERROR ' + repr(e)[:200], steps=[], model=None)
    ok = check(x, r['answer'])
    out.append(dict(x, answer=r['answer'], correct=ok, cypher=[s['args'].get('statement') for s in r['steps'] if s['tool'] == 'read_cypher'], tools=[s['tool'] for s in r['steps']], model=r.get('model'), seconds=round(time.time() - t0, 1)))
    print('OK ' if ok else 'BAD', x['q'][:90], '->', (r['answer'] or '')[:160].replace('\n', ' '), file=sys.stderr)
    time.sleep(6)   # the demo's relay allows 30 model calls a minute
# baseline: the same model and questions with no tools and no graph, checked by the same rule
import urllib.request
def bare(question):
    body = {'model': app.agent.MODEL, 'max_tokens': 400, 'messages': [
        {'role': 'system', 'content': 'You answer questions about storm overflows (sewage spills) in England from what you know. Give one specific answer (a number, a name, or yes/no) in at most 3 sentences.'},
        {'role': 'user', 'content': question}]}
    req = urllib.request.Request(app.agent.BASE + '/chat/completions', data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + app.agent.KEY, 'Content-Type': 'application/json'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)['choices'][0]['message'].get('content') or ''
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 2: return 'ERROR %d' % e.code
            time.sleep(20)
base = []
for x in QS:
    a = bare(x['q']); base.append(dict(q=x['q'], kind=x['kind'], answer=a, correct=check(x, a)))
    print('base', 'OK ' if base[-1]['correct'] else 'BAD', x['q'][:70], '->', a[:120].replace('\n', ' '), file=sys.stderr)
    time.sleep(3)
res = dict(measured=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), model=out[0]['model'], n=len(out), correct=sum(o['correct'] for o in out),
           by_kind={k: '%d/%d' % (sum(o['correct'] for o in out if o['kind'] == k), sum(1 for o in out if o['kind'] == k)) for k in dict.fromkeys(o['kind'] for o in out)},
           read_cypher_used=sum(1 for o in out if 'read_cypher' in o['tools']),
           baseline_no_graph=dict(correct=sum(b['correct'] for b in base), n=len(base), by_kind={k: '%d/%d' % (sum(b['correct'] for b in base if b['kind'] == k), sum(1 for b in base if b['kind'] == k)) for k in dict.fromkeys(b['kind'] for b in base)},
                                  how='The same model and questions with no tools and no graph, checked by the same rule.', answers=base),
           how='Answers checked by a plain rule: the right number appears, a distinctive word of the right name appears, or the reply starts with the right yes or no. Truth from the same store.',
           questions=out)
json.dump(res, open(os.path.join(ROOT, 'docs', 'agent-eval.json'), 'w'), indent=1)
print(res['correct'], '/', res['n'], res['by_kind'], file=sys.stderr)
shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
sys.stdout.flush(); sys.stderr.flush(); os._exit(0)   # skip the store's destructor at interpreter exit
