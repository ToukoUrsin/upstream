**Upstream** answers "what drains into this water, and is any of it spilling now?" for England's 464 designated bathing waters and any point on a river. It walks the river network upstream in an embedded Relate graph, lists every storm overflow on the way with its 2025 spill hours, and shows which are spilling now.

**Try it:** https://hk-relate.fly.dev. Tap a red site on the map, search a town or postcode, or tap any river. Example: [Wharfe at Ilkley](https://hk-relate.fly.dev/#/s/uke4100-08901): 12 overflows within 25 km of river, 1,648 spill hours in 2025.

## The number
Around England's 36 river and lake bathing waters, a 5 km circle (the usual "what's near me" query) flags 406 overflows. **252 of them (62%) sit downstream or on another river**, so their sewage can't reach the swim spot. Following the river finds 231 that can, within 25 km of river. Check: of 61 overflows the water companies' own returns link to these sites, the graph places 52 upstream. `scripts/measure.py` writes `numbers.json`.

## How it uses Relate
One single-file store (`store/upstream.rl`, in the repo), embedded in the web server, is three things:
- **The river graph**: 95,732 river reaches joined by FLOWS_TO, overflows, bathing waters. The upstream walk runs one hop per Cypher statement: a single path pattern enumerated every path through the braided Thames and ran out of memory; hop-by-hop takes 12-30 ms for 50 km.
- **Live state**: every 10 minutes the server writes the nine water companies' feed changes into the graph in one transaction (status, Spill events, FeedRun provenance).
- **An agent's tools and memory**: the question box is an LLM agent whose only view is Cypher on the store (get_schema, guarded read_cypher, the walk, full-text search). Each answer is stored as a Question node with its queries, and served from the graph when asked again or when the model budget runs out.

`relate serve --mcp` exposes the same file to any agent; the repo has a real Claude Code session.

## Tools and AI
Built by AI agents (Claude) run by Touko Ursin. Relate capabilities: embedded Python client, Cypher, transactions, point and full-text indexes, statement timeouts, MCP server, CLI. Third-party: MapLibre GL, OpenFreeMap, postcodes.io, Shapely, pyproj. Question box LLM: gpt-6-luna via an OpenAI-compatible endpoint (judges set OPENAI_API_KEY). Data: OS Open Rivers, EA storm overflow returns 2025, company live feeds, EA bathing waters, all open.
