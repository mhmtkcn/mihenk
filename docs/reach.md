# Mihenk Reach BETA

The primary question is how quickly external networks can reach a destination ASN in a particular city. A public RIPE Atlas anchor is a stable candidate measurement endpoint; not every ASN hosts one. We do not substitute IPs or other cities for missing competitors.

## São Paulo pilot

    python reach.py --country BR --discover --out inventory.json
    python reach.py --country BR --city "Sao Paulo" --from-countries US BR CO ES DE JP --days 7 --af 4 --out reach-v4.json

The default ASN list includes EdgeUno (7195), Cirion (3549, 19978), Telxius (12956), Ufinet (52468), GlobeNet (52320), Angola Cables (37468), Cogent (174) and Arelion (1299). These are candidate ASNs, not exhaustive legal-entity mappings. Override with --asns. Individual ASNs are never combined under a brand score.

Discovery lists public anchors by their reported city and ASN. The comparison uses existing public anchoring mesh ping measurements and checks the exact target IP against current RIPE RIS origin data; ambiguous or mismatched origins are excluded. Current metadata cannot establish historical origin/location; the beta must not be interpreted as a certified ranking.

Source countries are separate cohorts. One anchor per source ASN, excluding all candidate destination ASNs. Every selected endpoint sees the same source/time intersection. Require at least three distinct source ASNs and at least half of each day's 30-minute buckets, with at least three valid rounds per bucket. Average matched bucket statistics across sources and endpoints equally. Median RTT is the primary comparison; tail RTT, packet loss and responding bucket rate are separate. A rank requires at least two candidates, >=99% responding buckets and <=1% observed packet loss; these provisional gates are not SLA or outage metrics. Full loss contributes to loss, never to an invented RTT. Missing data never counts as zero or loss. No rank when the cohort lacks evidence. Equal rounded latency ties share rank.

The output records selected and excluded endpoints, source anchors, measurement IDs, origin evidence and coverage. It intentionally reports raw RTT, not a composite performance score. Source-country cohorts can contain different cities; comparisons across countries are not combined. Multiple endpoints in a city reduce site bias but do not remove it. Independent site identification and historical ASN verification are planned.

This is round-trip endpoint connectivity, not one-way inbound latency, access speed, or transit capacity. For controlled throughput, obtain permission to use equivalent test servers. Globalping matched-probe active testing of public operator endpoints is a future coverage extension; no active probes are created by this version.

## Sources

- https://atlas.ripe.net/docs/apis/rest-api-reference/anchors/anchors_list/
- https://atlas.ripe.net/docs/apis/rest-api-reference/anchor-measurements/anchor_measurements_list/
- https://atlas.ripe.net/docs/tools-and-code/anchor-mesh-status/
- https://stat.ripe.net/docs/data-api/api-endpoints/network-info

## Deployment

Run independently on Miami under /mihenk/ when the dashboard is ready. No Pusula database, code or deployment dependencies. The live pilot workflow is manually triggered and uploads JSON as an artifact; it does not publish results automatically.
