**Upstream** answers "what drains into this water, and is any of it spilling now?" for England's 464 bathing waters and any point on a river. It walks the river upstream in an embedded Relate graph and lists every mapped storm overflow on the way, with 2025 spill hours and live status.

**Try it:** https://hk-relate.fly.dev

**The number.** Around England's 36 mapped river and lake bathing waters, 5 km circles flag 371 storm overflows; **232 (63%) sit downstream or on another river** on the river map, where their sewage can't reach the swim spot. Following the river finds 217 that can, within 25 km. Of 61 overflows the companies' returns link to these sites, the graph places 52 upstream.

**How it uses Relate.** One single-file store, embedded in the server, is:
- **the river graph**: 95,732 reaches. A path pattern over FLOWS_TO ran out of memory enumerating the braided Thames, so the build adds a spanning tree (MAIN, SIDE) and the walk is one Cypher statement over it: the same reaches as an exact walk from all 970 test starts, about 9 ms each.
- **live state**: every 10 minutes while the demo is awake, the server writes nine water companies' feed changes into the graph in one transaction.
- **an agent's tools and memory**: the question box is an LLM agent that sees the data only through Cypher tools on the store. Answers are stored as Question nodes with their queries, so an exact repeat comes back from the graph (until the demo sleeps). It answered 24 of 24 held-out test questions right.

`relate serve --mcp` serves the same file to any agent (real session in the repo).

**Tools and AI.** Built by AI agents (Claude) run by Touko Ursin. Relate: embedded Python client, Cypher path patterns, transactions, point and full-text indexes, MCP server, CLI. Third-party: MapLibre GL, OpenFreeMap, postcodes.io, Shapely, pyproj; LLM gpt-6-luna (OpenAI-compatible endpoint). Open data: OS Open Rivers, EA overflow returns and bathing waters, company feeds, ONS boundaries.
