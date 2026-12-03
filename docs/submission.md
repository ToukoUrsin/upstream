**Upstream** answers "what drains into this water, and is any of it spilling now?" for England's 464 bathing waters and any point on a river. It walks the river network upstream in an embedded Relate graph and lists every storm overflow on the way, with its 2025 spill hours and live status.

**Try it:** https://hk-relate.fly.dev: tap a site, search a town or postcode, or tap a river.

**The number.** Around England's 36 river and lake bathing waters, a 5 km circle flags 406 overflows; **252 (62%) sit downstream or on another river**, where their sewage can't reach the swim spot. Following the river finds 231 that can, within 25 km. Check: of 61 overflows the companies' own returns link to these sites, the graph places 52 upstream.

**How it uses Relate.** One single-file store, embedded in the web server, is:
- **the river graph**: 95,732 reaches joined by FLOWS_TO. One path pattern enumerated every path through the braided Thames and ran out of memory, so the walk runs one hop per Cypher statement: 12-30 ms for 50 km.
- **live state**: every 10 minutes the server writes the nine water companies' feed changes into the graph in one transaction.
- **an agent's tools and memory**: the question box is an LLM agent whose only view is Cypher on the store. Answers are stored as Question nodes with their queries, and served from the graph when asked again or when the model budget runs out.

`relate serve --mcp` exposes the same file to any agent; the repo includes a real session.

**Tools and AI.** Built by AI agents (Claude) run by Touko Ursin. Relate: embedded Python client, Cypher, transactions, point and full-text indexes, statement timeouts, MCP server, CLI. Third-party: MapLibre GL, OpenFreeMap, postcodes.io, Shapely, pyproj; question-box LLM gpt-6-luna via an OpenAI-compatible endpoint. Open data: OS Open Rivers, EA overflow returns and bathing waters, company live feeds.
