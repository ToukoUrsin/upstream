# Upstream

What drains into your swim spot? Upstream traces the storm overflows upstream of an English river, lake or bathing water along the river network, in an embedded Relate graph that also keeps the live spill status and an AI agent's answers.

**Live:** https://hk-relate.fly.dev · **Video:** https://youtu.be/tMm_uUQu3cM

![Ilkley on the River Wharfe: the river upstream in blue and the 12 storm overflows that drain into the swim spot within 25 km](docs/screenshot-ilkley.png)

**The number** (from [`numbers.json`](numbers.json), measured by [`scripts/measure.py`](scripts/measure.py) on the committed store): the simple way to ask what's near a swim spot is a circle. Around the 35 of England's 38 river and lake bathing waters that sit on the river map, 5 km circles flag 336 different storm overflows, and **215 of them (64%) sit downstream or on another river** on the river map, where their sewage can't reach any of the swim spots they are near; 52 more are on streams the river map doesn't hold. Following the river instead finds 215 overflows (a different set; the two counts match by chance) that drain into these swim spots within 25 km of river (54,572 spill hours in 2025). As a check, the water companies' own 2025 returns link 61 overflows to these sites; the graph places 52 of them upstream (48 within 25 km).

## Use case

Wild swimmers, rowers and paddlers check a river before getting in. Public maps show storm overflows as dots, and "what's near my swim spot?" gets answered with a distance. Water doesn't flow by distance: an overflow 1 km downstream can't reach you, and one 15 km upstream can. Upstream answers "what drains into this water, and is any of it spilling now?" for England's 464 designated bathing waters and for any point on a river you tap or find by town or postcode (a town or postcode starts from the biggest river within 1.2 km and names the nearest bathing water). Beaches and estuaries, where tides move water both ways, get the rivers reaching the sea nearby and the outfalls straight into the water. A question box answers anything else ("which overflow upstream spilled most in 2025?") by querying the same graph.

Example: [Wharfe at Cromwheel, Ilkley](https://hk-relate.fly.dev/#/s/uke4100-08901), England's first designated river bathing water. 12 overflows drain into it within 25 km of river (1,648 spill hours in 2025). A 5 km circle flags 14, and 8 of those are downstream or on other streams.

## How it uses Relate

**Mode:** embedded, single file, read and write. The web server opens `store/upstream.rl` in its own process with the Python client (`relate-db`); there is no database server. The same file works with the `relate` CLI and with `relate serve --mcp` for any agent.

**Why this mode:** the store is three things at once, and all three want to live next to the code that uses them:

1. **The river graph.** England's mapped rivers and storm overflows fit in one ~70 MB file that ships in the repo and the container. Judges get exactly the graph the app runs on.
2. **Live state.** Every 10 minutes the server reads the nine water companies' storm overflow feeds and writes only what changed into the graph in one transaction ([`server/live.py`](server/live.py)): the overflow's status, a `(:Spill)` node when a spill starts and its end when it stops, and a `(:FeedRun)` node for provenance.
3. **An agent's tool surface and memory.** The question box ([`server/agent.py`](server/agent.py)) is a tool-using LLM agent whose only view of the world is Cypher on this store: `get_schema` and a guarded `read_cypher` (the same two read tools Relate's MCP server offers), plus the upstream walk, full-text search over names and a place lookup. Each result page also draws the graph behind its answer: the shortest FLOWS_TO path from each of the nearest overflows down to the water, one `shortestPath` statement for all of them, merged into a tree of river reaches. Each answer is written back as `(:Question {text, answer, model, at, steps})-[:ABOUT]->(:BathingWater)`, so an exact repeat of a question comes back from the graph without calling the model, with the queries that produced it, and the demo still answers from stored questions when its model budget runs out. A full-text index over the stored questions offers the closest ones already answered about the same place, and each bathing water lists the questions asked about it; only questions the agent answered from the graph are offered, and text that looks like instructions, code or a link is never shown to other visitors. **Accuracy:** [`scripts/agent_eval.py`](scripts/agent_eval.py) asks the agent 45 questions that are not in its prompt or the suggestions, with right answers computed from the same store, and checks each reply by a plain rule (the right number appears, a distinctive word of each right name appears, or the reply starts with the right yes or no): 24 about one place or company (how many overflows drain into a place, which spilled most, is overflow X upstream of Y, company totals), 8 of those place questions worded the way a swimmer would ask, 6 open questions across England that no ready-made tool answers, so the agent writes its own Cypher (overflows over 2,000 hours, Poor-rated bathing waters with an overflow draining in), and 7 harder ones that group, sum, average or rank across the whole graph (the three receiving waters with most spill hours, the three companies with the highest average hours per overflow, the share of overflows placed on a river). Result in [`docs/agent-eval.json`](docs/agent-eval.json): 45 of 45 with gpt-6-luna, which wrote its own Cypher for 18 of them (every statement is in the file); the same model with no tools and no graph got 6 of 45, and the same model with the overflow and bathing water data as flat SQL tables (overflows with company, receiving water, 2025 numbers and location; bathing waters; the companies' declared links; a distance function) but no river network got 17 of 45 ([`scripts/flat_baseline.py`](scripts/flat_baseline.py)), none of the 20 that count or rank the overflows upstream of a place. The questions were written for this project, and the agent was fixed along the way: two runs of the first 38 scored 37 (the place lookup took "Sandy Lane, Chester" for a street elsewhere, and the agent once traced a town instead of the bathing water it named), and the first 24-question run scored 14 (search ranked overflows above the bathing water named, and the demo's rate limit cut answers off). An England-wide question that needs many queries used to end at the step cap with no answer; the agent now answers from the rows it has. The model is not deterministic, the set is small, and it leaves out live status.

Outside the app, the same file is an MCP server: [`docs/mcp-session.md`](docs/mcp-session.md) is a real, unedited Claude Code session answering "what drains into Windermere, and is any of it spilling?" through `relate serve --mcp` in safe mode, including the two queries Relate refused for having no LIMIT.

**What the graph models:**

```
(:Reach {i, name, form, len, d_out, up_km, root, ctry, loc: point, line})              95,732 river stretches (ctry: E, W or S)
      -[:FLOWS_TO]->(:Reach)                                                         98,615 links following the water (1,316 side-channel repairs)
      -[:MAIN]->(:Reach)  |  -[:SIDE]->(:Reach)                                      every link is also a MAIN (spanning tree, 94,930) or SIDE (3,437) link; FLOWS_TO also holds 262 parallel duplicates from the source map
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

**The walk, and what it taught us about path patterns.** The first version walked upstream with one quantified path pattern over FLOWS_TO, `(r)(()<-[:FLOWS_TO]-(x) WHERE x.d_out - r.d_out <= $cap){0,400}(u)`. It is correct, but it enumerates every path to every reach, and a braided river has a lot of them: the Thames above Oxford splits and rejoins dozens of times. `ANY SHORTEST` took 4.2 s and 1.15 GB for 50 km from Wallingford, and the unbounded walk ran out of memory. A river walk needs each reach once, not each path.

So the build gives the graph a spanning tree ([`scripts/link_tree.py`](scripts/link_tree.py)): each reach's `MAIN` link is the one on its longest route to the sea, and every other FLOWS_TO link (side channels, braids) is `SIDE`. On a tree a path pattern has exactly one path to each reach above, so it cannot blow up. The walk ([`server/walk.py`](server/walk.py)) is one Cypher statement: walk the tree, take in the side channels it passed, walk the tree above each of them once, and repeat, keeping every reach once:

```cypher
UNWIND $starts AS s
MATCH (r:Reach {i: s})
MATCH (r)(()<-[:MAIN]-(x:Reach) WHERE x.d_out - r.d_out <= $cap)*(u:Reach)
WITH r, collect(u) AS seen
OPTIONAL MATCH (y:Reach)<-[:SIDE]-(z:Reach) WHERE y IN seen AND NOT z IN seen AND z.d_out - r.d_out <= $cap
WITH r, seen, collect(DISTINCT z) AS zs
UNWIND (CASE WHEN zs = [] THEN [null] ELSE zs END) AS z
OPTIONAL MATCH (z)(()<-[:MAIN]-(x:Reach) WHERE x.d_out - r.d_out <= $cap)*(u:Reach)
WITH r, seen, collect(DISTINCT u) AS more
WITH r, seen + [m IN more WHERE NOT m IN seen] AS seen
// ...the side-channel stage four times in all, then
UNWIND seen AS u
OPTIONAL MATCH (u)-[:FLOWS_TO]->(p:Reach)
RETURN u.i AS i, u.d_out AS d_out, collect(DISTINCT p.i) AS down
```

[`scripts/check_walk.py`](scripts/check_walk.py) compares it with an exact walk that follows every FLOWS_TO link, one hop per statement, from every bathing water on the river map and 600 random reaches ([`docs/walk-check.json`](docs/walk-check.json)): the same reaches for all 969 starts at 25 km and at 50 km. The statement takes 7.0 ms on average at 25 km (worst 45 ms) and 8.5 ms at 50 km (worst 58 ms). The hop-by-hop walk is about as fast (4 to 5 ms over about 20 statements); we keep the single statement because it is one piece of Cypher that each page shows under "The Cypher behind this page". Whether an overflow further away drains to a site at all is the same walk run down the tree, up to 200 km. The check script peaked at 396 MB. The question box's `read_cypher` refuses variable-length patterns over FLOWS_TO, SIDE or untyped links (over MAIN they can't blow up) and has a 3 s statement timeout.

A lake mixes, so a lake site starts from every reach of the lake: a path pattern over MAIN finds the lake's reaches, the walk starts from the lowest of them, and each reach's distance is counted from the nearest lake reach it flows into.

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
python scripts/link_tree.py      # side-channel repairs, MAIN/SIDE spanning tree, river size, country
python scripts/link_sites.py     # walk every bathing water, write DRAINS_TO
python scripts/refresh_bathing.py # latest EA classifications (2026) into the store
python scripts/check_walk.py     # one-statement walk vs the exact hop-by-hop walk -> docs/walk-check.json
python scripts/export_web.py     # site list, river names and live-feed id map for the app
python scripts/measure.py        # -> numbers.json
python scripts/carry_state.py OLD.rl store/upstream.rl # optional: keep the live history and stored questions of the previous store
python scripts/seed_questions.py # optional, needs an LLM key: store answers to the suggested questions
```

## Where the data lives

- `store/upstream.rl`: the Relate store (single file, committed): the river graph, the live status as of the build, and the stored questions. Everything the app, the agent and `measure.py` query.
- `server/live_map.json`: live-feed monitor id to annual-return overflow id (matched within 75 m by `prepare.py`).
- `web/sites.json`, `web/numbers.json`, `web/rivers.json`: small static copies so the first screen and river search work before any query.
- `data/` (not committed): raw downloads and intermediate tables, rebuilt by the scripts above.

All data is real and public:

- Rivers: [OS Open Rivers](https://www.ordnancesurvey.co.uk/products/os-open-rivers), Open Government Licence. Contains OS data © Crown copyright and database right.
- Overflows and 2025 spill hours: Environment Agency [Event Duration Monitoring annual returns](https://environment.data.gov.uk/dataset/21e15f12-0df8-4bfc-b763-45226c16a8ac), Open Government Licence.
- Live status: the storm overflow activity feeds of the nine English water and sewerage companies (published through the National Storm Overflow Hub).
- Bathing waters and their 2026 classifications: Environment Agency [bathing water data](https://environment.data.gov.uk/bwq/), Open Government Licence.
- Country boundaries: ONS [Countries (December 2023) Boundaries UK BUC](https://geoportal.statistics.gov.uk/), Open Government Licence.
- Places and postcodes: [postcodes.io](https://postcodes.io) (Ordnance Survey and ONS open data).

Nothing is synthetic or simulated.

## Architecture

```
public sources -> fetch.py -> prepare.py (flow repairs, snapping) -> build_store.py -> link_sites.py -> store/upstream.rl (Relate)
                                                                                                             |
browser (static HTML/CSS/JS, MapLibre + OpenFreeMap tiles) <-> server/app.py (Python stdlib HTTP + relate-db, embedded, one writer thread)
                                                                 ^ company feeds every 10 min (live.py)     ^ question box agent (agent.py) <-> LLM
```

Deployed on Fly.io (one shared-cpu machine, 512 MB, stops when idle). The static shell is served before the store finishes opening; a woken machine shows the status from its last check until it has read the feeds again, and the page says how old it is. A stopped machine starts again from the published store, so live writes and questions asked since it woke are lost when it sleeps; the stored answers to the suggested questions ship with the store.

## Limits

- OS Open Rivers has breaks. `prepare.py` reverses links drawn against the flow where that lets them reach the sea (227), joins dead ends to the river they stop short of (3,993) and false "outlets" inland (593), and joins side channels that leave a river back to it (3,286); `link_tree.py` joins 1,316 more that start within 75 m of a much bigger river and rejoin it (the Castle Mill Stream through Oxford starts 60 m from the Thames). Links with no route to the sea drop from 12,245 to 3,086; the rest are mostly ponds, drains and fragments, still walked upstream but possibly missing water that arrives through a break. Where a company lists an overflow for a site that the map can't connect, the page says so.
- An overflow is placed on a river only within 250 m of one; overflows on small unmapped streams are shown as unmapped, not guessed. It goes on the nearest mapped line to its outlet (a line named as the receiving water the company gives wins if it is within about three times that distance), so an overflow into a culvert or small stream sits on that stream, even where the company names the bigger river the stream reaches.
- A lake site counts the whole lake and everything flowing into it, because a lake mixes, so on a long lake (Windermere) it counts inflows many km from the swim spot. A lake site goes on the nearest lake line within 2 km unless a named river lies between them; Colwick Country Park's West Lake is not on the river map and would otherwise have joined the regatta lake across the Trent, so like Henleaze Lake and Cotswold Country Park it gets only the 5 km circle.
- The overflow data is England's. Where the river above runs through Wales or Scotland (the Wye, the Dee, the Severn, the Tweed), the page says how many km of it are outside England and that overflows there are not counted.
- Distance along the river stands in for impact. Dilution, rainfall and travel time are not modelled, and this is not a water test.
- Coast and estuaries are tidal, so their pages list what drains in nearby rather than "upstream".
- Live status is as current as each company's feed; offline monitors are counted separately, not as "not spilling". Dŵr Cymru Welsh Water's overflows in England (the Wye at Hereford, the Dee at Chester) have no live status here: its feed is not among the nine read. 2025 hours are the companies' returns to the EA.
- The question box's model can be wrong (see the accuracy check above). Each answer lists the tools it called with their arguments, and the Cypher of every read_cypher call.

## How it was built

Built by Touko Ursin with AI agents (Claude): the agents wrote the data pipeline, the Cypher, the server, the question box and the UI, and measured the result. Third-party tools: Relate (relate-db and the relate CLI), MapLibre GL JS, OpenFreeMap tiles, postcodes.io, an OpenAI-compatible LLM endpoint (gpt-6-luna) for the question box, Shapely and pyproj (build only), Libre Caslon Text and Public Sans fonts (SIL OFL).

MIT licence for the code (LICENSE). Data under the Open Government Licence as listed above.
