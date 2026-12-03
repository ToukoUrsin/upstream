**Upstream** answers "what drains into this water, and is any of it spilling now?" for England's 464 bathing waters and any point on a river. For "Context, connected", the relationship that matters is which way water flows: it walks upstream in an embedded Relate graph, listing every mapped storm overflow with 2025 spill hours and live status.

**Try it:** https://hk-relate.fly.dev

**The number.** Around England's 35 mapped river and lake bathing waters, 5 km circles flag 336 storm overflows; **215 (64%) sit downstream or on another river** on the river map, so can't reach the swim spot. Following the river finds 215 that can, within 25 km. Of 61 overflows the companies link to these sites, the graph places 52 upstream.

**Relate.** One embedded single-file store is:
- **the river graph**: 95,732 reaches. A FLOWS_TO path pattern ran out of memory on the braided Thames, so a spanning tree (MAIN, SIDE) makes the walk one Cypher statement, checked against an exact walk from 969 starts, ~7 ms each. Pages show their Cypher and draw each overflow's shortestPath to the water.
- **live state**: every 10 minutes while awake, 9 companies' feed changes are written in one transaction.
- **an agent's tools and memory**: the question box's agent reads the graph only through Cypher (walk, search, own queries) and a place lookup. Answers are stored as Question nodes; repeats come from the graph. 45/45 test questions right (none in its prompt; own Cypher for 18); no tools: 6; SQL tables, no river network: 17.

**Limits.** The river map has gaps; coast sites count rivers reaching the sea within 3 km; lakes count every inflow; river distance stands in for impact; not a water test.

**Tools and AI.** Built by AI agents (Claude) run by Touko Ursin. Relate: embedded Python client, path patterns, shortestPath, transactions, point and full-text indexes, CLI, MCP server. Third-party: MapLibre, OpenFreeMap, postcodes.io, Shapely, pyproj; LLM gpt-6-luna. Data: OS, EA, water companies, ONS.
