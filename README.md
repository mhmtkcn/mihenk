# Mihenk — Internet Performance Index

Mihenk (Turkish for touchstone) is an experimental, open-source project to measure autonomous-system performance rather than rank networks by customer cone size.

**BETA v0.3: external connectivity is the primary focus. No verified national rankings have been published.**

## Mihenk Reach — inbound endpoint benchmark

Compare networks in the same destination city from the same external source ASNs and time buckets, using existing RIPE Atlas anchor mesh measurements and current RIS origin verification.

```sh
python reach.py --country BR --discover --out inventory.json
python reach.py --country BR --city "Sao Paulo" --from-countries US BR CO ES --days 7 --af 4 --out reach-v4.json
```

See [methodology and limitations](docs/reach.md). The default competitor panel is configurable via `--asns`. Missing anchors or insufficient matched evidence mean no rank. The live pilot workflow can be dispatched manually; no results are published automatically.

## Legacy outbound root-server benchmark (v0.2)

Retained for research, not the primary performance index.

## Quick start

Requires Python 3.11+; no third-party packages or API keys.

```sh
python3 -m unittest discover -v
python3 rank.py --countries BR CO CL AR MX PE TR US --days 7 --af 4 --out rankings-v4.json
python3 rank.py --countries TR --days 1 --af 6 --out rankings-v6.json
```

Requests are batched and cached; large countries can take substantial time. Run on a host with outbound HTTPS. Failed country retrieval exits nonzero. Use a single country and day for initial verification.

## Methodology

- Country and address-family origin ASN use the currently reported public non-anchor probe metadata; historical attribution needs validation.
- Common four root-server targets and complete UTC days. Anycast paths differ; this is not an international or transit benchmark.
- Require at least 180 valid rounds per target per day, every target and date, three probes and two reported source prefixes. Missing data and local errors are not counted as packet loss. Complete-loss cells make latency unavailable.
- Equal weighting of probes; median RTT, median cell p95 RTT and average observed loss.
- Country-relative, tie-aware percentile scores: 40% median RTT, 25% tail RTT and 35% packet loss. No score with only one eligible ASN. Scores are not comparable across countries or cohorts.
- Output includes coverage counts, window, measurement IDs, family and methodology version. Coverage gates are provisional; they are not confidence intervals.

## Roadmap

1. Validate live API schemas, historical probe attribution, coverage, site independence and uncertainty. Add matched city/technology cohorts and bootstrap intervals.
2. Domestic, regional and intercontinental unicast anchor panels; distinguish access, transit, cloud, CDN and mobile networks. Transit requires evidence of actual traversed AS paths; end-to-end RTT does not establish segment quality.
3. Add M-Lab, Cloudflare Radar, IODA, RIPE RIS, Route Views and RPKI. Keep CAIDA, APNIC, bgp.tools and PeeringDB size and topology metadata separate from performance. Review source terms before redistribution.
4. Versioned country/ASN/category rankings, public API, historical trends, transparent data provenance and independent methodology review.

## Governance

Declare operator affiliations and conflicts, apply identical scoring to all ASNs, publish reproducible methodology, and never allow payment to influence rank. Report insufficient evidence rather than inventing results.

## Sources

- [RIPE Atlas built-in measurements](https://atlas.ripe.net/docs/getting-started/built-in-measurements/)
- [RIPE Atlas results API](https://atlas.ripe.net/docs/apis/rest-api-manual/measurements/results-and-latest/)
- [M-Lab Internet Quality Barometer](https://www.measurementlab.net/iqb/)

## Validation

Synthetic tests cover packet parsing, coverage, ties, complete loss and IPv6 separation. Live collection is not yet verified. Treat outputs as experimental.

## License

Apache License 2.0. See [LICENSE](LICENSE).
