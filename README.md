# Upstream

Pick an English bathing water and see every storm overflow that drains into it, traced along the river network in a Relate graph, with 2025 spill hours and live spill status.

**Live:** https://hk-relate.fly.dev

**The number** (from [`numbers.json`](numbers.json), measured by [`scripts/measure.py`](scripts/measure.py) on the committed store): around England's 36 river and lake bathing waters, a 5 km circle (the usual "what's near my swim spot" query) flags 406 storm overflows. **254 of them (63%) sit on rivers that can't flow to the site**, and 85 more are on streams the river map doesn't hold. Following the river instead finds 229 overflows within 25 km upstream; **the circle misses 162 of them, which spilled for 52,693 hours in 2025.** As a check, the water companies' own 2025 returns link 61 overflows to these sites; the graph places 51 of them upstream.

Reproduce: `python scripts/measure.py` (reads `store/upstream.rl`, rewrites `numbers.json`).

## Use case

Wild swimmers, rowers and paddlers check a river before getting in. The public tools show storm overflows on a map, and the natural question, "what is near my swim spot?", gets answered with a distance. Water does not flow by distance: an overflow 1 km downstream can't reach you, and one 15 km upstream can. Upstream answers the real question, "what drains into this water?", and says which of those overflows are spilling right now. It covers England's 464 designated bathing waters: river and lake sites get the river traced upstream; beaches and estuaries, where tides move water both ways, get the rivers reaching the sea nearby and the outfalls straight into the water.

Example: [Wharfe at Cromwheel, Ilkley](https://hk-relate.fly.dev/#/s/uke4100-08901), England's first designated river bathing water. 12 overflows drain into it within 25 km of river (1,648 spill hours in 2025). A 5 km circle flags 14, and 8 of those are downstream or on other streams.

## How it uses Relate

**Mode:** embedded, single-file store. The app opens `store/upstream.rl` read-only with the Python client (`relate-db`) inside its own web server process; no database server. The same file works with the `relate` CLI, `relate serve --mcp` for agents and `relate serve --bolt` for Neo4j Browser (below).

**Why this mode:** the whole of England's mapped river network plus every overflow fits in one 65 MB file that ships in the repo and in the container. One process, no network hop, cold start in a couple of seconds on a 512 MB machine, and judges get exactly the graph the app runs on.

**What the graph models:**

```
(:Reach {i, name, form, len, d_out, sea, loc: point, line})-[:FLOWS_TO]->(:Reach)      94,023 river stretches, 93,556 edges, following the water
(:Overflow {uid, site, company, receiving, spills, hours, edm_pct, loc: point})
      -[:SPILLS_INTO {snap_m, along}]->(:Reach)                                        14,302 overflows, 10,037 placed on a river
(:BathingWater {id, name, kind, classification, district, loc: point})
      -[:SAMPLED_AT {snap_m, along}]->(:Reach)                                         inland sites
      -[:NEAR_MOUTH]->(:Reach)                                                         coastal sites: rivers reaching the sea within 3 km
(:Overflow)-[:LISTED_FOR]->(:BathingWater)                                             links the companies declared in their 2025 returns
(:Company {name})-[:OPERATES]->(:Overflow)
POINT INDEX on Overflow.loc and BathingWater.loc
```

`d_out` is the longest route along the river from the end of each reach to the end of the network (the sea, for most rivers). It rises along every FLOWS_TO edge, so a difference in `d_out` is a distance along the river. The upstream walk is one quantified path pattern with an inline predicate, so it stops at the chosen distance instead of expanding the whole basin:

```cypher
MATCH (b:BathingWater {id: $id})-[s:SAMPLED_AT]->(r:Reach)
MATCH (r)(()<-[:FLOWS_TO]-(x:Reach) WHERE x.d_out - r.d_out <= $cap){0,400}(u:Reach)
WITH DISTINCT b, s, r, u
MATCH (o:Overflow)-[sp:SPILLS_INTO]->(u)
WHERE u <> r OR sp.along <= s.along + 0.02
RETURN o.uid AS uid, round(u.d_out - r.d_out + u.len * (1 - sp.along)) AS river_m
```

Lake sites add one more query: outfalls into the same lake within 2 km of the sampling point, because a lake mixes (`LAKE_DIRECT`). The circle baseline is `point.distance(o.loc, b.loc) <= 5000` on the same store. Every query the app runs is in [`server/queries.py`](server/queries.py), and each site page shows its Cypher and how long its queries took.

## Setup and run

Needs Python 3.10+.

```bash
git clone https://github.com/ToukoUrsin/upstream && cd upstream
pip install -r requirements.txt          # relate-db 1.5.0
python server/app.py                     # http://localhost:8080 ; LIVE=0 skips the live company feeds
```

Look at the graph without the app, with the [relate CLI](https://relatedb.ai/docs/get-started/install/):

```bash
relate --database store/upstream.rl --read-only \
  "MATCH (b:BathingWater {name: 'Wharfe at Cromwheel, Ilkley'})-[:SAMPLED_AT]->(r:Reach)
   MATCH (r)(()<-[:FLOWS_TO]-(x:Reach) WHERE x.d_out - r.d_out <= 10000){0,400}(u:Reach)
   WITH DISTINCT u MATCH (o:Overflow)-[:SPILLS_INTO]->(u)
   RETURN o.site AS overflow, o.hours AS hours_2025 ORDER BY hours_2025 DESC"
```

In Neo4j Browser: `relate serve --database store/upstream.rl --read-only --bolt 7687`, then connect https://browser.neo4j.io to `bolt://localhost:7687`.

Ask an agent: `relate serve --database store/upstream.rl --read-only --mcp stdio` is an MCP server; add it to any MCP client (Claude Desktop, Claude Code, Cursor) as a stdio server and ask "which storm overflows drain into Windermere?". The app itself uses no LLM, so no API key is needed anywhere.

Rebuild everything from the public sources (about 3 minutes, ~100 MB download):

```bash
pip install shapely pyproj
python scripts/fetch.py          # OS Open Rivers, EA overflow returns 2025, live company feeds, EA bathing waters -> data/raw/
python scripts/prepare.py        # river network, repairs, snapping -> data/build/*.json
python scripts/build_store.py    # -> store/upstream.rl
python scripts/export_web.py     # site list and live-feed id map for the app
python scripts/measure.py        # -> numbers.json
```

## Where the data lives

- `store/upstream.rl`: the Relate store (single file, committed). Everything the app and `measure.py` query.
- `server/live_snapshot.json`: live overflow status at build time; the server refreshes it from the nine company feeds every 10 minutes and falls back to it if they fail.
- `web/sites.json`, `web/numbers.json`: small static copies so the first screen renders before any query.
- `data/` (not committed): raw downloads and intermediate tables, rebuilt by the scripts above.

All data is real and public:

- Rivers: [OS Open Rivers](https://www.ordnancesurvey.co.uk/products/os-open-rivers), Open Government Licence. Contains OS data © Crown copyright and database right.
- Overflows and 2025 spill hours: Environment Agency [Event Duration Monitoring annual returns](https://environment.data.gov.uk/dataset/21e15f12-0df8-4bfc-b763-45226c16a8ac), Open Government Licence.
- Live status: the storm overflow activity feeds of the nine English water and sewerage companies (published through the National Storm Overflow Hub).
- Bathing waters: Environment Agency [bathing water data](https://environment.data.gov.uk/bwq/), Open Government Licence.

Nothing is synthetic or simulated.

## Architecture

```
public sources -> scripts/fetch.py -> prepare.py (flow direction, snapping) -> build_store.py -> store/upstream.rl (Relate)
                                                                                                      |
browser (static HTML/CSS/JS, MapLibre + OpenFreeMap tiles) <-> server/app.py (Python stdlib HTTP + relate-db, embedded)
                                                                     ^ live company feeds, every 10 min
```

Deployed on Fly.io (one shared-cpu machine, 512 MB, stops when idle). The static shell is served before the store finishes opening.

## Limits

- OS Open Rivers has breaks: some links are drawn against the flow, and some rivers stop short of the next link. `prepare.py` reverses a link where two links of the same river meet head to head and it then reaches the sea (196 links), and joins a dead end to a sea-reaching link within 150 m (118 joins). Links with no route to the sea drop from 12,245 to 3,346; the rest are mostly ponds, drains and fragments. `prepare.py` prints these counts on every build.
- A lake site sits on the nearest point of the lake's main centreline, so a site near the head of a lake sees what flows in above it, and one near the outlet sees the whole lake. Outfalls straight into the same lake within 2 km count too.
- An overflow is placed on a river only within 250 m of one; overflows on small unmapped streams are shown as unmapped, not guessed.
- Distance along the river stands in for impact. Dilution, rainfall and travel time are not modelled.
- Coast and estuaries are tidal, so their pages list what drains in nearby (rivers reaching the sea within 3 km, outfalls straight into the water within 2 km) rather than "upstream".
- Two lake sites (Cotswold Country Park, Henleaze Lake) are not on the mapped river network; the app says so and lists overflows within 5 km for reference. Ponds fed by springs or pipes (Hampstead Heath, the Serpentine) have no mapped river flowing in, so nothing shows upstream.
- Live status is as current as each company's feed. 2025 hours are the companies' returns to the EA.

## How it was built

Built by Touko Ursin with AI agents (Claude): the agents wrote the data pipeline, the Cypher, the server and the UI, and measured the result. Third-party tools: Relate (relate-db), MapLibre GL JS, OpenFreeMap tiles, Shapely and pyproj (build only), Libre Caslon Text and Public Sans fonts (SIL OFL).

MIT licence for the code (LICENSE). Data under the Open Government Licence as listed above.
