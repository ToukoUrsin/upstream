**Upstream** answers "what drains into this water, and is any of it spilling now?" for England's 464 bathing waters and any point on a river. It walks the river network upstream in an embedded Relate graph and lists every mapped storm overflow on the way, with its 2025 spill hours and live status.

**Try it:** https://hk-relate.fly.dev: tap a site or a river, or search a river, town or postcode.

**The number.** Around England's 36 mapped river and lake bathing waters, 5 km circles flag 371 storm overflows; **232 (63%) sit downstream or on another river** on the river map, where their sewage can't reach the swim spot. Following the river finds 217 that can, within 25 km. Of 61 overflows the companies' own returns link to these sites, the graph places 52 upstream.

**How it uses Relate.** One single-file store, embedded in the web server, is:
- **the river graph**: 95,732 reaches. A path pattern over FLOWS_TO enumerated every path through the braided Thames and ran out of memory, so the build adds a spanning tree (MAIN, SIDE) and the walk is one Cypher statement over it: the same reaches as an exact walk from all 970 test starts, about 9 ms on average.
- **live state**: every 10 minutes the server writes the nine water companies' feed changes into the graph in one transaction.
- **an agent's tools and memory**: the question box is an LLM agent that sees the data only through tools that run Cypher on the store. Answers are stored as Question nodes with their queries and reused.

`relate serve --mcp` exposes the same file to any agent; the repo includes a real session.

**Tools and AI.** Built by AI agents (Claude) run by Touko Ursin. Relate: embedded Python client, Cypher path patterns, transactions, point and full-text indexes, MCP server, CLI. Third-party: MapLibre GL, OpenFreeMap, postcodes.io, Shapely, pyproj; LLM gpt-6-luna via an OpenAI-compatible endpoint. Open data: OS Open Rivers, EA overflow returns and bathing waters, company feeds, ONS boundaries.
