# An agent querying the store over Relate's MCP server

A real, unedited Claude Code session (model: Claude Sonnet 5.5, 3 December 2026) against the committed store, served by
Relate's own MCP server. The agent had only Relate's two read tools; every other tool was switched off. Safe mode is on,
so Relate refused the first two queries for having no LIMIT, and the agent fixed them. Long results are cut at 2,500
characters; Claude Code's own tool-loading step is left out.

The agent's remark that `hours` carries no year is fair: the year is in this README and in the app's text, not in the
graph. `hours` and `spills` are the 2025 annual return; `status` 1 is spilling, 0 not, -1 monitor offline.

`mcp.json`:

```json
{"mcpServers": {"upstream": {"command": "relate",
  "args": ["serve", "--database", "store/upstream.rl", "--read-only", "--mcp", "stdio", "--safe", "--max-traversal-depth", "60"]}}}
```

```bash
claude -p "$PROMPT" --mcp-config mcp.json --strict-mcp-config \
  --allowedTools mcp__upstream__get_schema,mcp__upstream__read_cypher --model sonnet
```

**Prompt:** The "upstream" MCP server is a Relate graph of England's rivers, storm overflows and bathing waters. Which storm overflows drain into the Windermere bathing waters, how many hours did they spill in 2025, and is any of them spilling according to the latest status in the graph? Look at the schema first. Answer in a short paragraph and list the queries you relied on.

**Tool call** `get_schema`

```json
{}
```

**Result**

```
{"BathingWater":{"type":"node","count":464,"properties":{"classification":{"type":"String"},"district":{"type":"String"},"id":{"type":"String"},"kind":{"type":"String"},"loc":{"type":"Point"},"name":{"type":"String"}},"relationships":{"NEAR_MOUTH":{"direction":"out","labels":["Reach"]},"SAMPLED_AT":{"direction":"out","labels":["Reach"],"properties":{"along":{"type":"Float"},"snap_m":{"type":"Float"}}}}},"Company":{"type":"node","count":10,"properties":{"name":{"type":"String"}},"relationships":{"OPERATES":{"direction":"out","labels":["Overflow"]}}},"FeedRun":{"type":"node","count":2,"properties":{"at":{"type":"Float"},"changed":{"type":"Integer"},"note":{"type":"String"},"sources":{"type":"Integer"}}},"Overflow":{"type":"node","count":14302,"properties":{"company":{"type":"String"},"loc":{"type":"Point"},"receiving":{"type":"String"},"site":{"type":"String"},"uid":{"type":"String"},"checked":{"type":"Float"},"edm_pct":{"type":"Float"},"hours":{"type":"Float"},"last_end":{"type":"Integer"},"spills":{"type":"Integer"},"status":{"type":"Integer"},"status_since":{"type":"Integer"}},"relationships":{"DRAINS_TO":{"direction":"out","labels":["BathingWater"],"properties":{"direct":{"type":"Boolean"},"river_m":{"type":"Float"}}},"HAD":{"direction":"out","labels":["Spill"]},"LISTED_FOR":{"direction":"out","labels":["BathingWater"]},"SPILLS_INTO":{"direction":"out","labels":["Reach"],"properties":{"along":{"type":"Float"},"snap_m":{"type":"Float"}}}}},"Question":{"type":"node","count":24,"properties":{"answer":{"type":"String"},"at":{"type":"Float"},"ctx":{"type":"String"},"key":{"type":"String"},"model":{"type":"String"},"steps":{"type":"String"},"text":{"type":"String"}},"relationships":{"ABOUT":{"direction":"out","labels":["BathingWater"]}}},"Reach":{"type":"node","count":95732,"properties":{"d_out":{"type":"Float"},"form":{"type":"String"},"i":{"type":"Integer"},"len":{"type":"Float"},"line":{"type":"String"},"loc":{"type":"Point"},"name":{"type":"String"},"sea":{"type":"Boolean"}},"relationships":{"FLOWS_TO":{"direction":"out","labels":["Reach"]}}},"Spill":{"type":"node","count":1020,"properties":{"end":{"type":"Integer"},"first_seen":{"type":"Float"},"start":{"type":"Integer"},"uid":{"type":"String"}}}}
```

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.id, b.name, b.district, b.classification, b.kind"
}
```

**Result** (error)

```
Error: syntax error: SafeModeViolation: This statement is not allowed in safe mode: an unbounded read (`MATCH … RETURN` or `MATCH … WITH` without `LIMIT`). Safe mode refuses shapes an agent commonly gets wrong — add `LIMIT <n>`, or return an aggregate such as `count(*)`, so the read has a bounded result. This is a policy, not a database limit; reopen without --safe to allow it.
```

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (o:Overflow)-[d:DRAINS_TO]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.name, o.uid, o.site, o.company, o.receiving, d.direct, d.river_m, o.hours, o.spills, o.edm_pct, o.status, o.status_since, o.last_end, o.checked ORDER BY b.name, o.site"
}
```

**Result** (error)

```
Error: syntax error: SafeModeViolation: This statement is not allowed in safe mode: an unbounded read (`MATCH … RETURN` or `MATCH … WITH` without `LIMIT`). Safe mode refuses shapes an agent commonly gets wrong — add `LIMIT <n>`, or return an aggregate such as `count(*)`, so the read has a bounded result. This is a policy, not a database limit; reopen without --safe to allow it.
```

**Claude:**

Adding LIMITs.

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.id, b.name, b.district, b.classification, b.kind LIMIT 50"
}
```

**Result**

```
{"columns":["b.id","b.name","b.district","b.classification","b.kind"],"columnTypes":["STRING","STRING","STRING","STRING","STRING"],"rows":[{"b.id":"ukd1203-45625","b.name":"Windermere, Lakeside YMCA","b.district":"Westmorland and Furness","b.classification":"Excellent","b.kind":"lake"},{"b.id":"ukd1203-45650","b.name":"Windermere, Millerground Landing","b.district":"Westmorland and Furness","b.classification":"Excellent","b.kind":"lake"},{"b.id":"ukd1203-45675","b.name":"Windermere, Rayrigg Meadow","b.district":"Westmorland and Furness","b.classification":"Excellent","b.kind":"lake"},{"b.id":"ukd1203-45700","b.name":"Windermere, Fellfoot","b.district":"Westmorland and Furness","b.classification":"Excellent","b.kind":"lake"}],"stats":{"nodes_created":0,"nodes_deleted":0,"relationships_created":0,"relationships_deleted":0,"properties_set":0,"labels_added":0,"labels_removed":0,"indexes_added":0,"indexes_removed":0,"constraints_added":0,"constraints_removed":0},"notifications":[],"elapsed_ms":0.805412,"parse_ms":0.06828799999999999,"plan_ms":0.034023000000000005,"execute_ms":0.669828,"lex_parse_ms":0.012172,"rewrite_ms":0.002514,"lower_ms":0.028142,"result_generation_ms":0.001152,"plan_cache":"miss","error":null,"plan":{"schema":"relate.plan/v1","profiled":false,"statement":"MATCH (b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.id, b.name, b.district, b.classification, b.kind LIMIT 50","root":{"operator":"ProduceResults","details":"5 item(s), limit","identifiers":[],"estimated_rows":null,"estimate_provenance":null,"actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[{"operator":"NodeByLabelScan","details":"(b:BathingWater), WHERE filter, strategy: MorselPipeline","identifiers":[],"estimated_rows":4,"estimate_provenance":"sampled","actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[],"warnings":[]}],"warnings":[]}}}
```

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (o:Overflow)-[d:DRAINS_TO]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.name, o.uid, o.site, o.company, o.receiving, d.direct, d.river_m, o.hours, o.spills, o.edm_pct, o.status, o.status_since, o.last_end, o.checked ORDER BY b.name, o.site LIMIT 200"
}
```

**Result**

```
{"columns":["b.name","o.uid","o.site","o.company","o.receiving","d.direct","d.river_m","o.hours","o.spills","o.edm_pct","o.status","o.status_since","o.last_end","o.checked"],"columnTypes":["STRING","STRING","STRING","STRING","STRING","BOOLEAN","FLOAT","FLOAT","INTEGER","FLOAT","INTEGER","INTEGER","ANY","FLOAT"],"rows":[{"b.name":"Windermere, Fellfoot","o.uid":"UUP00114","o.site":"AMBLESIDE WwTW","o.company":"United Utilities","o.receiving":"RIVER ROTHAY","d.direct":false,"d.river_m":20174.0,"o.hours":983.0,"o.spills":55,"o.edm_pct":99.98999786376953,"o.status":1,"o.status_since":1796251880000,"o.last_end":null,"o.checked":1796258933.771253},{"b.name":"Windermere, Fellfoot","o.uid":"UUP00702","o.site":"Elterwater pumping station (ELTER) (LAK0025)","o.company":"United Utilities","o.receiving":"GREAT LANGDALE BECK","d.direct":false,"d.river_m":24446.0,"o.hours":423.2,"o.spills":36,"o.edm_pct":99.62000274658203,"o.status":0,"o.status_since":1796188080000,"o.last_end":1796188080000,"o.checked":1796258933.771253},{"b.name":"Windermere, Fellfoot","o.uid":"UUP00804","o.site":"Glebe Road PS","o.company":"United Utilities","o.receiving":"Lake Windermere","d.direct":false,"d.river_m":11093.0,"o.hours":190.9,"o.spills":39,"o.edm_pct":100,"o.status":0,"o.status_since":1791044498000,"o.last_end":1780351105000,"o.checked":1796258933.771253},{"b.name":"Windermere, Fellfoot","o.uid":"UUP00919","o.site":"Hawkshead Pumping Station (Site ID HWKSH) (LAK0107)","o.company":"United Utilities","o.receiving":"BLACK BECK","d.direct":false,"d.river_m":15154.0,"o.hours":1825.2,"o.spills":115,"o.edm_pct":99.29000091552734,"o.status":1,"o.status_since":1796034779000,"o.last_end":null,"o.checked":1796258933.771253},{"b.name":"Windermere, Fellfoot","o.uid":"UUP01370","o.site":"NEAR SAWREY WwTW","o.company":"United Utilities","o.receiving":"CUNSEY BECK","d.direct":false,"d.river_m":11907.0,"o.hours":1352.6,"o.spills":75,"o.edm_pct":99.95999908447266,"o.status":1,"o.status_since":1796031594000,"o.last_end":null,"o.checked":1796258933.771253},{"b.name":"Windermere, Lakeside YMCA","o.uid":"UUP00114","o.site":"AMBLESIDE WwTW","o.company":"United Utilities","o.receiving":"RIVER ROTHAY","d.direct":false,"d.river_m":17266.0,"o.hours":983.0,"o.spills":55,"o.edm_pct":99.98999786376953,"o.status":1,"o.status_since":1796251880000,"o.last_end":null,"o.checked":1796258933.771253},{"b.name":"Windermere, Lakeside YMCA","o.uid":"UUP00702","o.site":"Elterwater pumping station (ELTER) (LAK0025)","o.company"
… (cut here; 7642 characters in all)
```

**Claude:**

Overflow `hours` has no year on it, so I'm checking what period it covers.

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (f:FeedRun) RETURN f.at, f.changed, f.sources, f.note LIMIT 10"
}
```

**Result**

```
{"columns":["f.at","f.changed","f.sources","f.note"],"columnTypes":["FLOAT","INTEGER","INTEGER","STRING"],"rows":[{"f.at":1796152614.646054,"f.changed":14031,"f.sources":9,"f.note":"snapshot at build time"},{"f.at":1796258933.771253,"f.changed":3651,"f.sources":9,"f.note":null}],"stats":{"nodes_created":0,"nodes_deleted":0,"relationships_created":0,"relationships_deleted":0,"properties_set":0,"labels_added":0,"labels_removed":0,"indexes_added":0,"indexes_removed":0,"constraints_added":0,"constraints_removed":0},"notifications":[],"elapsed_ms":0.27483599999999997,"parse_ms":0.041407,"plan_ms":0.023134,"execute_ms":0.184967,"lex_parse_ms":0.009147,"rewrite_ms":0.0017829999999999999,"lower_ms":0.017592999999999998,"result_generation_ms":0.000951,"plan_cache":"miss","error":null,"plan":{"schema":"relate.plan/v1","profiled":false,"statement":"MATCH (f:FeedRun) RETURN f.at, f.changed, f.sources, f.note LIMIT 10","root":{"operator":"ProduceResults","details":"4 item(s), limit","identifiers":[],"estimated_rows":null,"estimate_provenance":null,"actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[{"operator":"NodeByLabelScan","details":"(f:FeedRun), strategy: MorselPipeline","identifiers":[],"estimated_rows":2,"estimate_provenance":"measured","actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[],"warnings":[]}],"warnings":[]}}}
```

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' WITH DISTINCT o OPTIONAL MATCH (o)-[:HAD]->(s:Spill) RETURN o.uid, count(s) AS spills_nodes, min(s.start) AS first_start, max(s.end) AS last_end LIMIT 20"
}
```

**Result**

```
{"columns":["o.uid","spills_nodes","first_start","last_end"],"columnTypes":["STRING","INTEGER","INTEGER","ANY"],"rows":[{"o.uid":"UUP00829","spills_nodes":1,"first_start":1796147160000,"last_end":null},{"o.uid":"UUP00702","spills_nodes":1,"first_start":1796050560000,"last_end":1796188080000},{"o.uid":"UUP00114","spills_nodes":1,"first_start":1796037018900,"last_end":null},{"o.uid":"UUP00919","spills_nodes":1,"first_start":1796034779600,"last_end":null},{"o.uid":"UUP01370","spills_nodes":1,"first_start":1796031594900,"last_end":null},{"o.uid":"UUP00804","spills_nodes":0,"first_start":null,"last_end":null}],"stats":{"nodes_created":0,"nodes_deleted":0,"relationships_created":0,"relationships_deleted":0,"properties_set":0,"labels_added":0,"labels_removed":0,"indexes_added":0,"indexes_removed":0,"constraints_added":0,"constraints_removed":0},"notifications":[],"elapsed_ms":1.147634,"parse_ms":0.119283,"plan_ms":0.068258,"execute_ms":0.919756,"lex_parse_ms":0.023455,"rewrite_ms":0.004418,"lower_ms":0.058439,"result_generation_ms":0.000942,"plan_cache":"miss","error":null,"plan":{"schema":"relate.plan/v1","profiled":false,"statement":"MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' WITH DISTINCT o OPTIONAL MATCH (o)-[:HAD]->(s:Spill) RETURN o.uid, count(s) AS spills_nodes, min(s.start) AS first_start, max(s.end) AS last_end LIMIT 20","root":{"operator":"EagerAggregation","details":"4 item(s), keys: o.uid, aggregation, limit","identifiers":[],"estimated_rows":null,"estimate_provenance":null,"actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[{"operator":"Optional(Expand)","details":"(o)-[:HAD]->(s:Spill), optional, strategy: Walker","identifiers":[],"estimated_rows":null,"estimate_provenance":null,"actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[{"operator":"Projection","details":"1 item(s), distinct","identifiers":[],"estimated_rows":null,"estimate_provenance":null,"actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[{"operator":"Expand","details":"(b:BathingWater)<-[:DRAINS_TO]-(o:Overflow), WHERE filter, strategy: MorselPipeline","identifiers":[],"estimated_rows":4,"estimate_provenance":"sampled","actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[],"warnings":[]}],"warnings":[]}],"warnings":[]}],"warnings":[]}}}
```

**Tool call** `read_cypher`

```json
{
 "statement": "MATCH (o:Overflow)-[:LISTED_FOR]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.name, o.uid, o.site LIMIT 50"
}
```

**Result**

```
{"columns":["b.name","o.uid","o.site"],"columnTypes":["ANY","ANY","ANY"],"rows":[],"stats":{"nodes_created":0,"nodes_deleted":0,"relationships_created":0,"relationships_deleted":0,"properties_set":0,"labels_added":0,"labels_removed":0,"indexes_added":0,"indexes_removed":0,"constraints_added":0,"constraints_removed":0},"notifications":[],"elapsed_ms":0.7345379999999999,"parse_ms":0.066565,"plan_ms":0.038782000000000004,"execute_ms":0.599555,"lex_parse_ms":0.013897,"rewrite_ms":0.002465,"lower_ms":0.026760000000000003,"result_generation_ms":0.001102,"plan_cache":"miss","error":null,"plan":{"schema":"relate.plan/v1","profiled":false,"statement":"MATCH (o:Overflow)-[:LISTED_FOR]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.name, o.uid, o.site LIMIT 50","root":{"operator":"ProduceResults","details":"3 item(s), limit","identifiers":[],"estimated_rows":null,"estimate_provenance":null,"actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[{"operator":"Expand","details":"(b:BathingWater)<-[:LISTED_FOR]-(o:Overflow), WHERE filter, strategy: MorselPipeline","identifiers":[],"estimated_rows":4,"estimate_provenance":"sampled","actual":null,"fused_into":null,"fused_metrics":null,"body_of":null,"children":[],"warnings":[]}],"warnings":[]}}}
```

**Claude:**

Six overflows drain to the four Windermere bathing waters (Lakeside YMCA, Millerground Landing, Rayrigg Meadow, Fellfoot). The graph's `hours` field has no year, so I can't confirm the figures are for 2025, and there is no 2025 spill history. Four of the six are spilling now, per the feed snapshot of 3 Dec 2026.

| Overflow | Hours | Spilling now? |
|---|---|---|
| Hawkshead PS | 1825.2 | yes |
| Near Sawrey WwTW | 1352.6 | yes |
| Ambleside WwTW | 983.0 | yes |
| Elterwater PS | 423.2 | no, ended 2 Dec |
| Grasmere WwTW | 407.6 | yes |
| Glebe Road PS | 190.9 | no |

The six total about 5,183 hours. All are United Utilities sites, and none connects directly (`direct=false`). Everything reaches the lake via rivers and becks.

The status reading assumes `status=1` means spilling. It matches open spills with no end time, but the schema doesn't define it. The `Spill` nodes only hold current events, starting late Nov 2026.

Queries relied on:
1. `get_schema` (sample default)
2. `MATCH (b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.id, b.name, b.district, b.classification, b.kind LIMIT 50`
3. `MATCH (o:Overflow)-[d:DRAINS_TO]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.name, o.uid, o.site, o.company, o.receiving, d.direct, d.river_m, o.hours, o.spills, o.edm_pct, o.status, o.status_since, o.last_end, o.checked ORDER BY b.name, o.site LIMIT 200`
4. `MATCH (f:FeedRun) RETURN f.at, f.changed, f.sources, f.note LIMIT 10`
5. `MATCH (o:Overflow)-[:DRAINS_TO]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' WITH DISTINCT o OPTIONAL MATCH (o)-[:HAD]->(s:Spill) RETURN o.uid, count(s), min(s.start), max(s.end) LIMIT 20`
6. `MATCH (o:Overflow)-[:LISTED_FOR]->(b:BathingWater) WHERE b.name CONTAINS 'Windermere' RETURN b.name, o.uid, o.site LIMIT 50` (returned nothing)

The first two queries without `LIMIT` were rejected by safe mode, so I re-ran them with `LIMIT`.
