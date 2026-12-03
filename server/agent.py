"""The question box: a small tool-using agent whose memory and evidence live in the Relate graph.

The model never sees the data directly. It calls tools that run Cypher on the embedded store (the same three tools
Relate's own MCP server offers, get_schema and read_cypher, plus the river walk and a place lookup), and every answer
is written back into the graph:
  (:Question {text, answer, model, at, steps})-[:ABOUT]->(:BathingWater)
so the next person who asks the same thing about the same place gets it at once, with the queries that produced it,
even when the model is unavailable.

LLM: any OpenAI-compatible chat endpoint (OPENAI_BASE_URL, OPENAI_API_KEY, MODEL). The live demo uses a capped relay
that serves gpt-6-luna; no key is needed to run anything else in this repo."""
import json, os, re, time, urllib.request, urllib.parse

BASE = os.environ.get('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
KEY = os.environ.get('OPENAI_API_KEY', '')
MODEL = os.environ.get('MODEL', 'gpt-6-luna')
MAX_ROUNDS = 6

SYSTEM = """You answer questions from swimmers, rowers and paddlers in England about storm overflows (sewage spills)
that drain into a river, lake or bathing water. You can only know what the tools return; never guess numbers.

The data is a Relate graph database (Cypher):
(:Reach {i, name, form, len, d_out, up_km, ctry})-[:FLOWS_TO]->(:Reach)   stretches of river from OS Open Rivers, following
   the water. d_out: metres along the river to the sea. up_km: km of river above. ctry: E, W (Wales) or S (Scotland).
(:Reach)-[:MAIN]->(:Reach)   a spanning tree of FLOWS_TO (each reach's link on its longest route to the sea); every other
   link is (:Reach)-[:SIDE]->(:Reach). A quantified path pattern is allowed over MAIN only, and must bound d_out, e.g.
   MATCH (r:Reach {i: $i})(()<-[:MAIN]-(x:Reach) WHERE x.d_out - r.d_out <= 25000)*(u:Reach) RETURN count(u)
(:Overflow {uid, site, company, receiving, spills, hours, status, status_since, last_end})-[:SPILLS_INTO {along}]->(:Reach)
   hours/spills: 2025 annual return. status: 1 spilling now, 0 not spilling, -1 monitor offline, null no live feed.
   status_since and last_end are epoch milliseconds: show them with datetime({epochMillis: o.status_since}) in Cypher,
   never by your own arithmetic. The upstream tools give spilling_since_utc ready to use.
(:Overflow)-[:HAD]->(:Spill {start, end, first_seen})   spills the server saw start in the live feeds. start and end are
   epoch milliseconds (end null while it goes on), first_seen epoch seconds. Compare them as numbers, e.g.
   WHERE s.start >= timestamp() - 7 * 86400000; never against datetime(). The history only covers what the server
   has watched (since min(first_seen)), so say so, and for an overflow spilling now also use its status_since.
(:BathingWater {id, name, kind, classification, district})-[:SAMPLED_AT]->(:Reach)   kind: 'river', 'lake', 'coast' or
   'estuary'. "River bathing waters" means kind 'river' (and 'lake' if the user means inland water): filter on kind.
(:Overflow)-[:DRAINS_TO {river_m, direct}]->(:BathingWater)    precomputed: the overflow is upstream within 25 km of river,
   or (direct) straight into the sea or estuary within 2 km of a coastal site
(:Company {name})-[:OPERATES]->(:Overflow)   o.company holds the same name. The names, exactly: Anglian Water, Dwr Cymru
   Welsh Water, Northumbrian Water, Severn Trent Water, South West Water, Southern Water, Thames Water, United Utilities,
   Wessex Water, Yorkshire Water
(:FeedRun {at, sources, changed})                               each live refresh (at: epoch seconds)

How to work:
- Questions about one place (the one the user is looking at, or one they name) are answered with upstream (a bathing
  water id) or upstream_at (a place or postcode, through find_place). Its result already ranks the overflows by 2025
  hours (most_hours) and by distance (nearest). Never answer a question about one place from a query that is not
  filtered to that place.
- "Is overflow X upstream of Y, and how far?": find X's uid (find), then drains_to. Never walk the river yourself in
  read_cypher for this. "Where does X drain to / which swim spots are downstream of X?": drains_to with only its uid
  (looks 200 km down the river; say so).
- For a town or postcode, call upstream_at with place set to its name; if the question names a river there ("the
  Calder at Hebden Bridge"), also set river, so the answer starts on that river.
- If a tool or read_cypher returns an error, read it, fix the call and try again; never answer "the data doesn't say"
  after one failed query.
- Reach names repeat: several rivers are called River Ouse or River Avon. Group rivers by name and root (r.root), and
  say where each one is (a company or district), never add separate rivers together.
- "Spilled the most" means the most hours, unless the question asks for the number of spills; give both.
- Use find to turn a name into a bathing water id. Use read_cypher for questions across England (counts, rankings,
  companies). DRAINS_TO reaches 25 km up the river, so say "within 25 km of river" when you use it. For example, swim
  spots with an overflow spilling upstream right now:
  MATCH (o:Overflow {status: 1})-[:DRAINS_TO]->(b:BathingWater)
  RETURN b.name AS swim_spot, count(DISTINCT o) AS spilling ORDER BY spilling DESC LIMIT 30
  and for how many there are: MATCH (o:Overflow {status: 1})-[:DRAINS_TO]->(b:BathingWater) RETURN count(DISTINCT b)
- Use names exactly as stored (e.g. 'Severn Trent Water', not 'Severn Trent'). If a query filtered on a name returns no
  rows or a zero, check the name (find, or a CONTAINS match) before you say there are none.
- An overflow is on the river map when it has a SPILLS_INTO link. Count overflows with count(DISTINCT o), never reaches.
- At most 30 rows come back from read_cypher, so the number of rows is never a total: count totals with count().
- One overflow can drain to several bathing waters: when you sum or count overflows across DRAINS_TO, use
  WITH DISTINCT o first, or you count it once per bathing water.
- Live status: "none spilling" only when every overflow has status 0. Say how many have a monitor offline (-1) or no
  live feed (null, live_unknown); for those, nobody knows.
- The overflow data is England's only. If the river above a place runs through Wales or Scotland (outside_england_km
  above 0, or ctry W or S), say that overflows there are not in the data.
- Always say how far up the river you looked ("within 25 km of river"); the tools take km up to 50 if asked further.
- On a tidal river, estuary or beach (tidal: true), say that tides move water both ways there.
- Before find_place, always call find with the place's name: if it returns a bathing water there, answer with upstream on
  that bathing water id, not upstream_at on the town, so the answer matches the place's own page.
- Say an overflow spills into the water named in its receiving (or into) field (e.g. "into Leaton Brook"), never into the
  river of the place asked about unless that is its receiving water; give the river distance as "km upstream of".
- Answer every part of the question (e.g. both what is upstream and whether any of it is spilling). Give a share as
  a percentage too.
- Answer in at most 3 short sentences of plain English, with the numbers from the tools; no filler sentences. Give distances along the river.
  Round hours to whole numbers. Plain text only: no markdown, no asterisks, no lists.
- If asked whether it is safe to swim: say the data shows sewage spills only, not water tests, rainfall or dilution,
  and never promise that water is safe.
- If a question is not about rivers, swimming, overflows or this data, say what you can help with instead."""

TOOLS = [
    {'name': 'find', 'description': 'Search bathing waters, rivers and overflows by name (full-text). Returns ids.',
     'parameters': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'find_place', 'description': 'Look up an English town, village or postcode. Returns latitude and longitude. For a swim spot or bathing water ("Sandy Lane, Chester"), use find first.',
     'parameters': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'upstream', 'description': 'Walk the river upstream from a bathing water: every storm overflow that drains into it within km of river, with 2025 hours and live status.',
     'parameters': {'type': 'object', 'properties': {'bathing_water_id': {'type': 'string'}, 'km': {'type': 'number'}}, 'required': ['bathing_water_id']}},
    {'name': 'upstream_at', 'description': 'Walk upstream from a town, village or postcode (place: its name, looked up the same way as find_place) or a point (lat, lon): starts on the biggest river within 1.2 km, or on the river you name in river (e.g. "Calder" for "the River Calder at Hebden Bridge"), exactly as the search box does. Every storm overflow that drains there within km of river.',
     'parameters': {'type': 'object', 'properties': {'place': {'type': 'string'}, 'lat': {'type': 'number'}, 'lon': {'type': 'number'}, 'river': {'type': 'string'}, 'km': {'type': 'number'}}}},
    {'name': 'drains_to', 'description': 'Does one overflow (uid) drain to a bathing water (or a river point), and how many km up the river is it? Looks up to 200 km. With only overflow_uid: every bathing water it drains to, up to 200 km down the river.',
     'parameters': {'type': 'object', 'properties': {'overflow_uid': {'type': 'string'}, 'bathing_water_id': {'type': 'string'}, 'lat': {'type': 'number'}, 'lon': {'type': 'number'}}, 'required': ['overflow_uid']}},
    {'name': 'read_cypher', 'description': 'Run one read-only Cypher statement on the graph (no writes; quantified path patterns only over MAIN). At most 30 rows come back; 3 s time limit.',
     'parameters': {'type': 'object', 'properties': {'statement': {'type': 'string'}, 'parameters': {'type': 'object'}}, 'required': ['statement']}},
    {'name': 'get_schema', 'description': 'Node labels, their properties, and relationship types in the graph.',
     'parameters': {'type': 'object', 'properties': {}}},
]

WRITES = re.compile(r'\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|LOAD|FOREACH|IN\s+TRANSACTIONS)\b', re.I)
VARLEN = re.compile(r'\[[^\]]*\*[^\]]*\]|\)\s*\{\s*\d*\s*,?\s*\d*\s*\}|\)\s*[+*]|shortestPath|SHORTEST', re.I)
UNTYPED = re.compile(r'-\[\s*\w*\s*(\{[^}]*\})?\s*\]-|<?--|-->?\s*\(|\)\s*<?--', re.I)
CALLS = re.compile(r'\bCALL\b(?!\s+db\.(labels|relationshipTypes|propertyKeys|schema\.|index\.fulltext\.queryNodes))', re.I)


def guard(statement):
    """The same policy Relate's MCP read_cypher applies (reads only), plus no unbounded walks: the store sits in a
    512 MB machine and a path pattern over a braided river can enumerate millions of paths."""
    if WRITES.search(statement): return 'Only reads are allowed here.'
    if VARLEN.search(statement) and (re.search(r'FLOWS_TO|SIDE|shortestPath|SHORTEST', statement, re.I) or UNTYPED.search(statement)):
        return ('Variable-length patterns are allowed only over MAIN (a tree, so one path per reach), with a d_out bound: '
                'over FLOWS_TO a braided river has millions of paths. Or use the upstream tool to walk a river.')
    if CALLS.search(statement): return 'Only db.labels, db.relationshipTypes, db.propertyKeys, db.schema.* and full-text search can be called.'
    return None


STOP = {'in', 'at', 'on', 'of', 'the', 'and', 'to', 'by', 'for', 'a', 'an', 'is', 'it', 'or', 'with', 'into'}   # the index drops these, so ANDing them finds nothing


def lucene(text):
    words = [w for w in re.findall(r"\w+", text or '') if len(w) > 1 and w.lower() not in STOP][:6]    # "Sheep's Green" -> Sheep* AND Green*
    return ' AND '.join(w + '*' if len(w) > 2 else w for w in words) or '*'


def place(text, limit=5):
    t = re.sub(r'^(?:the\s+)?(?:town|village|city|centre|center)\s+of\s+', '', (text or '').strip(), flags=re.I)
    if ',' in t and not re.fullmatch(r'[A-Za-z]{1,2}\d[A-Za-z\d]?\s*\d[A-Za-z]{2}', t):   # "Bakewell, Derbyshire": the place, in that area
        head, area = t.split(',', 1)[0].strip(), t.split(',', 1)[1].strip().lower()
        rs = place(head, 30)
        if area in ('england', 'uk', 'united kingdom', 'great britain'): return rs[:5]
        return [r for r in rs if area in (r.get('area_all') or '').lower()][:5]   # none there: say so, rather than a place of that name elsewhere
    pc = re.fullmatch(r'([A-Za-z]{1,2}\d[A-Za-z\d]?)\s*(\d[A-Za-z]{2})?', t)
    try:
        if pc and pc.group(2):
            u = 'https://api.postcodes.io/postcodes/' + urllib.parse.quote(t)
            r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'upstream-demo'}), timeout=8))['result']
            return [dict(name=r['postcode'], lat=r['latitude'], lon=r['longitude'], area=r.get('admin_district'))]
        if pc:
            u = 'https://api.postcodes.io/outcodes/' + urllib.parse.quote(t)
            r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'upstream-demo'}), timeout=8))['result']
            return [dict(name=r['outcode'], lat=r['latitude'], lon=r['longitude'], area=', '.join(r.get('admin_district') or []))]
        u = 'https://api.postcodes.io/places?' + urllib.parse.urlencode({'q': t, 'limit': limit})
        rs = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'upstream-demo'}), timeout=8))['result'] or []
        return [dict(name=r['name_1'], lat=r['latitude'], lon=r['longitude'], area=r.get('district_borough') or r.get('county_unitary'), type=r.get('local_type'),
                     area_all=' '.join(filter(None, [r.get('district_borough'), r.get('county_unitary'), r.get('region'), r.get('name_2')])))
                for r in rs if r.get('country') == 'England']
    except Exception:
        return []


class Agent:
    def __init__(self, run_db, store_ops):
        self.run_db = run_db          # run_db(fn, *args) runs fn on the store's own thread
        self.ops = store_ops          # dict of callables that use the store

    def tool(self, name, args):
        if name == 'find':
            return self.run_db(self.ops['find'], lucene(args.get('text')))
        if name == 'find_place':
            return place(args.get('text'))
        if name == 'upstream':
            return self.run_db(self.ops['upstream'], str(args.get('bathing_water_id')), float(args.get('km') or 25))
        if name == 'upstream_at':
            lat, lon, where = args.get('lat'), args.get('lon'), None
            if args.get('place'):
                ps = place(args['place'])
                if not ps: return {'error': 'no place in England called ' + str(args['place'])}
                lat, lon, where = ps[0]['lat'], ps[0]['lon'], '%s (%s)' % (ps[0]['name'], ps[0].get('area') or '')
            if lat is None or lon is None: return {'error': 'give place, or lat and lon'}
            out = self.run_db(self.ops['upstream_at'], float(lat), float(lon), float(args.get('km') or 25), args.get('river'))
            if where and isinstance(out, dict): out['looked_up'] = where
            return out
        if name == 'drains_to':
            lat, lon = args.get('lat'), args.get('lon')
            return self.run_db(self.ops['drains_to'], str(args.get('overflow_uid')), args.get('bathing_water_id'),
                               float(lat) if lat is not None else None, float(lon) if lon is not None else None)
        if name == 'read_cypher':
            st = str(args.get('statement') or '')
            bad = guard(st)
            if bad: return {'error': bad}
            return self.run_db(self.ops['cypher'], st, args.get('parameters') or {})
        if name == 'get_schema':
            return self.run_db(self.ops['schema'])
        return {'error': 'unknown tool ' + name}

    def chat(self, messages, tools=True):
        body = {'model': MODEL, 'messages': messages, 'max_tokens': 900}
        if tools: body['tools'] = [{'type': 'function', 'function': t} for t in TOOLS]
        req = urllib.request.Request(BASE + '/chat/completions', data=json.dumps(body).encode(),
                                     headers={'Authorization': 'Bearer ' + KEY, 'Content-Type': 'application/json', 'User-Agent': 'upstream-demo'})
        for attempt in range(3):     # the relay allows 30 calls a minute: wait out a 429 twice, then give up
            try:
                with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 2: raise
                time.sleep(min(20, float(e.headers.get('retry-after') or 5)))

    def ask(self, question, context=None):
        """Returns {answer, steps, model}. Raises on model errors (the caller falls back to the graph's memory)."""
        if not KEY: raise RuntimeError('no model key configured')
        ctx = ''
        if context and context.get('site'): ctx = '\nThe user is looking at bathing water id %s (%s).' % (context['site'], context.get('name') or '')
        elif context and context.get('lat') is not None: ctx = '\nThe user is looking at the river point lat %.5f, lon %.5f.' % (context['lat'], context['lon'])
        msgs = [{'role': 'system', 'content': SYSTEM + ctx + '\nNow: ' + time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())},
                {'role': 'user', 'content': question[:500]}]
        steps, model = [], MODEL
        for _ in range(MAX_ROUNDS):
            r = self.chat(msgs); model = r.get('model') or model
            m = r['choices'][0]['message']
            calls = m.get('tool_calls') or []
            if not calls:
                return dict(answer=(m.get('content') or '').strip(), steps=steps, model=model)
            msgs.append({'role': 'assistant', 'content': m.get('content'), 'tool_calls': calls})
            for c in calls:
                name = c['function']['name']
                try: args = json.loads(c['function'].get('arguments') or '{}')
                except ValueError: args = {}
                t0 = time.perf_counter()
                try: out = self.tool(name, args)
                except Exception as e: out = {'error': str(e)[:300]}
                ms = round((time.perf_counter() - t0) * 1000)
                text = json.dumps(out, default=str)[:6000]
                steps.append(dict(tool=name, args=args, ms=ms, rows=len(out) if isinstance(out, list) else (len(out.get('overflows', [])) if isinstance(out, dict) and 'overflows' in out else None),
                                  error=out.get('error') if isinstance(out, dict) else None))
                msgs.append({'role': 'tool', 'tool_call_id': c['id'], 'content': text})
        # out of steps: answer from what the tools already returned, without more calls
        msgs.append({'role': 'user', 'content': 'Stop calling tools. Answer now from the tool results above, following the same rules; if they are not enough, say what is missing.'})
        try:
            r = self.chat(msgs, tools=False); m = r['choices'][0]['message']
            if (m.get('content') or '').strip() and not m.get('tool_calls'):
                return dict(answer=m['content'].strip(), steps=steps, model=r.get('model') or model)
        except Exception: pass
        return dict(answer='I could not finish that in a few steps. Try a narrower question.', steps=steps, model=model, failed=True)
