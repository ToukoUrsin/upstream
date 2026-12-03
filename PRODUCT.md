# Product

<!-- impeccable:product-schema 1 -->

(Inferred from the hackathon brief; no user interview was possible: this entry is built by an unattended agent. Every line below is an inference from the brief and the measured data.)

## Platform

web

## Stack
delegated: static HTML/CSS/JS shell + MapLibre GL (OpenFreeMap tiles) served by a small Python server that embeds the Relate graph store (relate-db). Chosen for a sub-5 s cold start on a 512 MB Fly machine.

## Users
Wild swimmers, rowers and paddlers in England checking a river or lake bathing spot on a phone before getting in; local river campaigners; hackathon judges from Neo4j evaluating graph use.

## Product Purpose
Pick an English bathing water and see every storm overflow that drains into it along the real river network, with how long each spilled in 2025 and whether it is spilling right now. Success: in one tap the swimmer knows what is upstream and live.

## Positioning
Existing maps draw a circle around the swim spot. Upstream follows the water: 5 km circles around the 35 of England's river and lake bathing waters on the river map flag 336 overflows, 215 of which sit downstream or on another river, while following the river finds 215 that drain into them within 25 km (numbers.json).

## Operating Context
Outdoors, on a phone, often on the riverbank in daylight. Also desktop for campaigners and judges.

## Capabilities and Constraints
Relate graph (OS Open Rivers reaches + FLOWS_TO), EA 2025 storm overflow annual returns, live water-company overflow status (ArcGIS feeds), EA bathing waters. Overflows that discharge into unmapped streams cannot be placed on the river network; tidal estuaries and the coast move water both ways.

## Evidence on Hand
numbers.json (measured), all public data with sources. No users, testimonials or partners: never invent any.

## Product Principles
- Follow the water, not the distance.
- Every number has a source on screen.
- Say what the data can't tell (unmapped streams, tides).
- One thing per screen; phone first.
