# Upstream

What drains into your swim spot? Upstream traces every storm overflow upstream of an English river, lake or bathing water along the river network, in an embedded Relate graph that also keeps the live spill status and an AI agent's answers.

**Live:** https://hk-relate.fly.dev · **Video:** VIDEO_URL

**The number** (from [`numbers.json`](numbers.json), measured by [`scripts/measure.py`](scripts/measure.py) on the committed store): the usual way to ask what's near a swim spot is a circle. Around England's 36 river and lake bathing waters, a 5 km circle flags 406 storm overflows, and **252 of them (62%) sit downstream or on another river**, where their sewage can't reach the swim spot; 85 more are on streams the river map doesn't hold. Following the river instead finds 231 overflows that can, within 25 km of river (67,663 spill hours in 2025). As a check, the water companies' own 2025 returns link 61 overflows to these sites; the graph places 52 of them upstream.

## Use case

Wild swimmers, rowers and paddlers check a river before getting in. Public maps show storm overflows as dots, and "what's near my swim spot?" gets answered with a distance. Water doesn't flow by distance: an overflow 1 km downstream can't reach you, and one 15 km upstream can. Upstream answers "what drains into this water, and is any of it spilling now?" for England's 464 designated bathing waters and for any point on a river you tap or find by town or postcode. Beaches and estuaries, where tides move water both ways, get the rivers reaching the sea nearby and the outfalls straight into the water. A question box answers anything else ("which overflow upstream spilled most in 2025?") by querying the same graph.

Example: [Wharfe at Cromwheel, Ilkley](https://hk-relate.fly.dev/#/s/uke4100-08901), England's first designated river bathing water. 12 overflows drain into it within 25 km of river (1,648 spill hours in 2025). A 5 km circle flags 14, and 8 of those are downstream or on other streams.

## How it uses Relate

**Mode:** embedded, single file, read and write. The web server opens `store/upstream.rl` in its own process with the Python client (`relate-db`); there is no database server. The same file works with the `relate` CLI and with `relate serve --mcp` for any agent.

**Why this mode:** the store is three things at once, and all three want to live next to the code that uses them:

1. **The river graph.** England's mapped rivers and every storm overflow fit in one ~70 MB file that ships in the repo and the container. Judges get exactly the graph the app runs on.
2. **Live state.** Every 10 minutes the server reads the nine water companies' storm overflow feeds and writes only what changed into the graph in one transaction ([`server/live.py`](server/live.py)): the overflow's status, a `(:Spill)` node when a spill starts and its end when it stops, and a `(:FeedRun)` node for provenance.
3. **An agent's tool surface and memory.** The question box ([`server/agent.py`](server/agent.py)) is a tool-using LLM agent whose only view of the world is Cypher on this store: `get_schema` and a guarded `read_cypher` (the same two read tools Relate's MCP server offers), plus the upstream walk, full-text search over names and a place lookup. Each answer is written back as `(:Question {text, answer, model, at, steps})-[:ABOUT]->(:BathingWater)`, so a repeat question comes back from the graph without calling the model, with the queries that produced it, and the demo still answers from stored questions when its model budget runs out.

Outside the app, the same file is an MCP server: [`docs/mcp-session.md`](docs/mcp-session.md) is a real, unedited Claude Code session answering "what drains into Windermere, and is any of it spilling?" through `relate serve --mcp` in safe mode, including the two queries Relate refused for having no LIMIT.

**What the graph models:**

```
(:Reach {i, name, form, len, d_out, sea, loc: point, line})-[:FLOWS_TO]->(:Reach)    95,732 river stretches, 97,299 edges, following the water
(:Overflow {uid, site, company, receiving, spills, hours, edm_pct, loc,              14,302 overflows (2025 returns), 10,037 placed on a river
            status, status_since, last_end, checked})                               live status: 1 spilling, 0 not, -1 monitor offline
      -[:SPILLS_INTO {snap_m, along}]->(:Reach)
      -[:HAD]->(:Spill {start, end, first_seen})                                     spills seen starting in the live feeds
      -[:DRAINS_TO {river_m, direct}]->(:BathingWater)                              the walk's answer, written back: upstream within 25 km of river
      -[:LISTED_FOR]->(:BathingWater)                                               the links the companies declared in their 2025 returns
(:BathingWater {id, name, kind, classification, district, loc})
      -[:SAMPLED_AT {snap_m, along}]->(:Reach)  |  -[:NEAR_MOUTH]->(:Reach)          inland sites | coastal sites: rivers reaching the sea within 3 km
(:Company {name})-[:OPERATES]->(:Overflow)
(:FeedRun {at, sources, changed})   (:Question {text, answer, model, at, steps})-[:ABOUT]->(:BathingWater)
POINT INDEX on Reach.loc, Overflow.loc, BathingWater.loc · FULLTEXT INDEX names on BathingWater and Overflow
```

`d_out` is the longest route along the river from the end of each reach to the end of the network (the sea, for most rivers). It rises along every FLOWS_TO edge, so a difference in `d_out` is a distance along the river.

**The walk, and what it taught us about path patterns.** The first version walked upstream with one quantified path pattern, `(r)(()<-[:FLOWS_TO]-(x) WHERE x.d_out - r.d_out <= $cap){0,400}(u)`. That is correct, but it enumerates every path to every reach, and a braided river has a lot of them: after we repaired the river map's side channels, the Thames above Oxford splits and rejoins dozens of times. The 25 km walk from Wolvercote ran past 6 GB and was killed; `ANY SHORTEST` took 4.2 s and 1.15 GB for 50 km from Wallingford, and the unbounded walk ran out of memory. A river walk needs each reach once, not each path, so [`server/walk.py`](server/walk.py) runs one hop per statement and keeps every reach the first time it sees it:

```cypher
UNWIND $frontier AS i
MATCH (:Reach {i: i})<-[:FLOWS_TO]-(x:Reach)
WHERE x.d_out - $base <= $cap
RETURN DISTINCT x.i AS i
```

A 50 km walk is now 40 to 70 of these small statements and takes 12 to 30 ms on a river (measured on Wallingford, Wolvercote, Ham, Ilkley and Cambridge); walking the whole Thames above Kingston, 5,956 reaches, takes 0.17 s. The server, writes included, peaked at 275 MB in local tests. Every page shows how many statements and reaches its walk took. The question box's `read_cypher` refuses variable-length patterns for the same reason, and has a 3 s statement timeout.

## Setup and run

Needs Python 3.10+.

```bash
git clone https://github.com/ToukoUrsin/upstream && cd upstream
pip install -r requirements.txt          # relate-db 1.5.0
python server/app.py                     # http://localhost:8080 ; LIVE=0 skips the live company feeds
```

The server copies the store to `/tmp/upstream.rl` (`STORE_RW`) and writes there, so the committed file stays as built.

**LLM (question box only):** any OpenAI-compatible chat endpoint with tool calling. Set `OPENAI_API_KEY`, and optionally `OPENAI_BASE_URL` (default `https://api.openai.com/v1`) and `MODEL` (default `gpt-6-luna`), before starting the server. Without a key, everything else works and the question box answers only questions already stored in the graph. The live demo uses `gpt-6-luna` through a spending-capped, rate-limited proxy.

Look at the graph without the app, with the [relate CLI](https://relatedb.ai/docs/get-started/install/) (`curl -sSfL https://relatedb.ai/install.sh | bash`):

```bash
relate --database store/upstream.rl --read-only \
  "MATCH (o:Overflow)-[d:DRAINS_TO]->(:BathingWater {name: 'Wharfe at Cromwheel, Ilkley'})
   RETURN o.site AS overflow, round(d.river_m) AS metres_by_river, o.hours AS hours_2025, o.status AS now
   ORDER BY metres_by_river"
```

Ask an agent: `relate serve --database store/upstream.rl --read-only --mcp stdio --safe` is an MCP server with `get_schema` and `read_cypher`. Add it to any MCP client (Claude Code, Claude Desktop, Cursor) as a stdio server; [`docs/mcp-session.md`](docs/mcp-session.md) shows the exact config and a full session. In Neo4j Browser: `relate serve --database store/upstream.rl --read-only --bolt 7687`, then connect https://browser.neo4j.io to `bolt://localhost:7687`.

Rebuild everything from the public sources (about 5 minutes, ~100 MB download):

```bash
pip install shapely pyproj
python scripts/fetch.py          # OS Open Rivers, EA overflow returns 2025, live company feeds, EA bathing waters -> data/raw/
python scripts/prepare.py        # river network, flow repairs, snapping -> data/build/*.json
python scripts/build_store.py    # -> store/upstream.rl
python scripts/link_sites.py     # walk every bathing water, write DRAINS_TO
python scripts/export_web.py     # site list and live-feed id map for the app
python scripts/measure.py        # -> numbers.json
python scripts/seed_questions.py # optional, needs an LLM key: store answers to the suggested questions
```

## Where the data lives

- `store/upstream.rl`: the Relate store (single file, committed): the river graph, the live status as of the build, and the stored questions. Everything the app, the agent and `measure.py` query.
- `server/live_map.json`: live-feed monitor id to annual-return overflow id (matched within 75 m by `prepare.py`).
- `web/sites.json`, `web/numbers.json`: small static copies so the first screen renders before any query.
- `data/` (not committed): raw downloads and intermediate tables, rebuilt by the scripts above.

All data is real and public:

- Rivers: [OS Open Rivers](https://www.ordnancesurvey.co.uk/products/os-open-rivers), Open Government Licence. Contains OS data © Crown copyright and database right.
- Overflows and 2025 spill hours: Environment Agency [Event Duration Monitoring annual returns](https://environment.data.gov.uk/dataset/21e15f12-0df8-4bfc-b763-45226c16a8ac), Open Government Licence.
- Live status: the storm overflow activity feeds of the nine English water and sewerage companies (published through the National Storm Overflow Hub).
- Bathing waters: Environment Agency [bathing water data](https://environment.data.gov.uk/bwq/), Open Government Licence.
- Places and postcodes: [postcodes.io](https://postcodes.io) (Ordnance Survey and ONS open data).

Nothing is synthetic or simulated.

## Architecture

```
public sources -> fetch.py -> prepare.py (flow repairs, snapping) -> build_store.py -> link_sites.py -> store/upstream.rl (Relate)
                                                                                                             |
browser (static HTML/CSS/JS, MapLibre + OpenFreeMap tiles) <-> server/app.py (Python stdlib HTTP + relate-db, embedded, one writer thread)
                                                                 ^ company feeds every 10 min (live.py)     ^ question box agent (agent.py) <-> LLM
```

Deployed on Fly.io (one shared-cpu machine, 512 MB, stops when idle). The static shell is served before the store finishes opening; a woken machine shows the status from its last check until it has read the feeds again, and the page says how old it is.

## Limits

- OS Open Rivers has breaks. `prepare.py` reverses links drawn against the flow where that lets them reach the sea (227), joins dead ends to the river they stop short of (3,993) and false "outlets" inland (593), and joins side channels that leave a river back to it (3,286). Links with no route to the sea drop from 12,245 to 3,086; the rest are mostly ponds, drains and fragments, still walked upstream but possibly missing water that arrives through a break. Where a company lists an overflow for a site that the map can't connect, the page says so.
- An overflow is placed on a river only within 250 m of one; overflows on small unmapped streams are shown as unmapped, not guessed.
- A lake site counts the stretch of lake within 2 km of its sampling point and everything flowing into it, because a lake mixes.
- Distance along the river stands in for impact. Dilution, rainfall and travel time are not modelled, and this is not a water test.
- Coast and estuaries are tidal, so their pages list what drains in nearby rather than "upstream".
- Live status is as current as each company's feed; offline monitors are counted separately, not as "not spilling". 2025 hours are the companies' returns to the EA.
- The question box's model can be wrong. Each answer shows the tool calls and Cypher it used.

## How it was built

Built by Touko Ursin with AI agents (Claude): the agents wrote the data pipeline, the Cypher, the server, the question box and the UI, and measured the result. Third-party tools: Relate (relate-db and the relate CLI), MapLibre GL JS, OpenFreeMap tiles, postcodes.io, an OpenAI-compatible LLM endpoint (gpt-6-luna) for the question box, Shapely and pyproj (build only), Libre Caslon Text and Public Sans fonts (SIL OFL).

MIT licence for the code (LICENSE). Data under the Open Government Licence as listed above.
