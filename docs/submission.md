**Upstream** answers "what drains into this water, and is any of it spilling now?" for England's 464 bathing waters and any point on a river. For "Context, connected", the relationship that matters is which way water flows: it walks upstream in an embedded Relate graph, listing every mapped storm overflow with 2025 spill hours and live status.

**Try it:** https://hk-relate.fly.dev

**The number.** Around England's 36 mapped river and lake bathing waters, 5 km circles flag 371 storm overflows; **232 (63%) sit downstream or on another river** on the river map: by the map, they can't reach the swim spot. Following the river finds 217 that can, within 25 km. Of 61 overflows the companies link to these sites, the graph places 52 upstream.

**How it uses Relate.** One embedded single-file store is:
- **the river graph**: 95,732 reaches. A FLOWS_TO path pattern ran out of memory on the braided Thames, so a spanning tree (MAIN, SIDE) makes the walk one Cypher statement, checked against an exact walk from 970 starts, ~9 ms each. Pages show their Cypher and draw the answer as a graph.
- **live state**: every 10 minutes while awake, 9 companies' feed changes are written in one transaction.
- **an agent's tools and memory**: the question box's LLM agent sees the data only through Cypher (the walk, search, its own read-only queries). Answers are stored as Question nodes; exact repeats come back from the graph. It answered 45 of 45 test questions right (none in its prompt; own Cypher for 18); without the graph, 5.

**Limits.** The river map has gaps; coast sites count rivers reaching the sea within 3 km; England only; river distance stands in for impact; not a water test.

**Tools and AI.** Built by AI agents (Claude) run by Touko Ursin. Relate: embedded Python client, path patterns, transactions, point and full-text indexes, CLI, MCP server (session in repo). Third-party: MapLibre, OpenFreeMap, postcodes.io, Shapely, pyproj; LLM gpt-6-luna. Data: OS, EA, water companies, ONS.
