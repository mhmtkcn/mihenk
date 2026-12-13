#!/usr/bin/env python3
"""Mihenk Reach BETA: matched inbound RIPE Atlas anchor comparisons."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import statistics as stats
import time
import urllib.parse
import urllib.request

from rank import BASE, DAY, get, endpoint, percentile, sample

BUCKET = 1800
VERSION = "0.3-reach-beta"
COMPETITORS = {
    7195: "EdgeUno", 3549: "Cirion", 19978: "Cirion",
    12956: "Telxius", 52468: "Ufinet", 52320: "GlobeNet",
    37468: "Angola Cables", 174: "Cogent", 1299: "Arelion",
}

def pages(url):
    seen = set()
    while url:
        url = urllib.parse.urljoin(BASE, url)
        if url in seen or len(seen) >= 200:
            raise ValueError("Pagination loop or limit")
        seen.add(url)
        data = get(url)
        yield from data["results"]
        url = data.get("next")

def city_key(city):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", city.casefold().strip())
                   if not unicodedata.combining(c))

def ip(value, af):
    try:
        address = ipaddress.ip_address(value)
        if address.version == af and address.is_global and not address.is_multicast:
            return str(address)
    except (ValueError, TypeError):
        pass
    return None

def inventory(af):
    rows = pages(endpoint("anchors/", is_public="true", is_disabled="false",
                          page_size=500, format="json"))
    result = []
    for a in rows:
        addr = ip(a.get(f"ip_v{af}"), af)
        if not addr or not a.get(f"as_v{af}") or not a.get("probe") or not a.get("city"):
            continue
        if a.get("is_disabled"):
            continue
        result.append(dict(id=int(a["id"]), probe=int(a["probe"]), ip=addr,
                           asn=int(a[f"as_v{af}"]), city=a["city"],
                           country=a["country"], fqdn=a.get("fqdn", ""),
                           company=a.get("company", "")))
    return sorted(result, key=lambda a: a["id"])

def ref_id(value):
    if isinstance(value, dict):
        return int(value["id"])
    if isinstance(value, int):
        return value
    m = re.search(r"/(\d+)/?$", urllib.parse.urlparse(value).path)
    if not m:
        raise ValueError("Invalid Atlas reference")
    return int(m.group(1))

def mesh_measurements(targets, af):
    """Resolve documented anchor-measurement relationships, not guessed IDs."""
    found = defaultdict(list)
    target_ids = {a["id"]: a for a in targets}
    for item in pages(endpoint("anchor-measurements/", is_active="true",
                               page_size=500, format="json")):
        if item.get("is_mesh") is not True or item.get("type", "").lower() != "ping":
            continue
        aid = ref_id(item["target"])
        if aid not in target_ids:
            continue
        mid = ref_id(item["measurement"])
        m = get(endpoint(f"measurements/{mid}/", format="json"))
        if (m.get("af") == af and m.get("type", "").lower() == "ping"
                and ip(m.get("target_ip"), af) == target_ids[aid]["ip"]
                and m.get("is_public") is True):
            found[aid].append(mid)
    # Ambiguous IDs are deliberately not silently resolved.
    return {aid: ids[0] for aid, ids in found.items() if len(set(ids)) == 1}

def verify_origin(a):
    """Current RIS snapshot, not proof of historical origin."""
    url = "https://stat.ripe.net/data/network-info/data.json?" + urllib.parse.urlencode({"resource": a["ip"]})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"Mihenk/0.3 research", "Accept":"application/json"}), timeout=45) as response:
        payload = json.load(response)
    data = payload["data"]
    origins = sorted({int(n) for n in data.get("asns", [])})
    prefix = data.get("prefix")
    valid = bool(prefix and ipaddress.ip_address(a["ip"]) in ipaddress.ip_network(prefix, strict=False)
                 and origins == [a["asn"]])
    return dict(valid=valid, prefix=prefix, observed_origins=origins,
                checked_at=datetime.now(timezone.utc).isoformat())

def source_panel(anchors, countries, excluded, limit):
    """At most one source per ASN per country, deterministic selection."""
    panel = {}
    for country in countries:
        unique = {}
        for a in anchors:
            if a["country"] == country and a["asn"] not in excluded:
                unique.setdefault(a["asn"], a)
        # Fixed hash order avoids systematically choosing the oldest anchor.
        selected = sorted(unique.values(), key=lambda a: hashlib.sha256(
            f'{country}:{a["asn"]}'.encode()).hexdigest())[:limit]
        panel[country] = selected
    return panel

def collect(a, mid, sources, start, end, af, cache):
    """Read existing public measurements; never launch tests on third-party hosts."""
    result = defaultdict(list)
    seen = set()
    ids = sorted({s["probe"] for s in sources})
    cache.mkdir(parents=True, exist_ok=True)
    for day in range(start, end, DAY):
        for offset in range(0, len(ids), 20):
            batch = ids[offset:offset+20]
            key = hashlib.sha256(",".join(map(str,batch)).encode()).hexdigest()[:20]
            path = cache / f"{mid}-{day}-{key}.json"
            if path.exists():
                rows = json.loads(path.read_text())
            else:
                rows = get(endpoint(f"measurements/{mid}/results/", start=day, stop=day+DAY,
                                    probe_ids=",".join(map(str,batch)), format="json"))
                if not isinstance(rows, list):
                    raise ValueError("Unexpected result format")
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(rows, separators=(",",":")))
                tmp.replace(path)
                time.sleep(.3)
            for row in rows:
                probe, timestamp = row.get("prb_id"), row.get("timestamp")
                if (probe not in batch or type(timestamp) is not int or not day <= timestamp < day+DAY
                        or row.get("msm_id") != mid or row.get("af") != af
                        or ip(row.get("dst_addr"), af) != a["ip"]):
                    continue
                key = (probe, timestamp)
                if key in seen:
                    continue
                parsed = sample(row)
                if parsed is not None:
                    seen.add(key)
                    result[(probe, timestamp // BUCKET)].append(parsed)
    return result

def compare(targets, sources, observations, start, end, min_sources=3, min_fraction=.5):
    """Intersect source and time coverage across ALL chosen endpoints.

    Missing rounds are unknown, not loss. An all-loss cell stays in the loss
    denominator; an entirely unreachable endpoint has no latency rank.
    """
    expected = (end-start)//BUCKET
    if expected < 1 or len({a["asn"] for a in targets}) < 2:
        return {"status":"insufficient_destinations","rows":[]}
    matched = {}
    for source in sources:
        p = source["probe"]
        common = set(range(start//BUCKET,end//BUCKET))
        for a in targets:
            cells = observations.get(a["id"], {})
            common &= {b for (probe,b), rounds in cells.items() if probe == p and len(rounds) >= 3}
        # Each day must meet the same coverage threshold, not just the whole window.
        if all(sum(day//BUCKET <= b < (day+DAY)//BUCKET for b in common) >= (DAY//BUCKET)*min_fraction
               for day in range(start,end,DAY)):
            matched[p] = common
    source_asns = {s["asn"] for s in sources if s["probe"] in matched}
    coverage = {"selected_sources":len(sources), "matched_sources":len(matched),
                "matched_source_asns":len(source_asns),
                "matched_half_hours":sum(map(len, matched.values())),
                "possible_half_hours":expected*len(sources)}
    if len(source_asns) < min_sources:
        return {"status":"insufficient_matched_sources","coverage":coverage,"rows":[]}
    by_asn = defaultdict(list)
    for a in targets:
        per_source = []
        for p, buckets in matched.items():
            per_cell = []
            for b in sorted(buckets):
                rounds = observations[a["id"]][p,b]
                rtts = [v for vs,_,_ in rounds for v in vs]
                sent = sum(s for _,_,s in rounds)
                lost = sum(l for _,l,_ in rounds)
                per_cell.append((stats.median(rtts) if rtts else None,
                                 percentile(rtts,.95) if rtts else None,
                                 100*lost/sent))
            # Equal weight per matched time bucket, not raw packets.
            med = [x[0] for x in per_cell if x[0] is not None]
            tail = [x[1] for x in per_cell if x[1] is not None]
            per_source.append((stats.median(med) if med else None,
                               stats.median(tail) if tail else None,
                               stats.mean(x[2] for x in per_cell),
                               100*len(med)/len(per_cell)))
        def aggregate(index):
            values = [x[index] for x in per_source]
            return stats.mean(values) if all(x is not None for x in values) else None
        by_asn[a["asn"]].append([aggregate(i) for i in range(4)])
    rows = []
    for asn, endpoints in sorted(by_asn.items()):
        values = [stats.mean(x[i] for x in endpoints) if all(x[i] is not None for x in endpoints) else None
                  for i in range(4)]
        rows.append(dict(asn=asn, name=COMPETITORS.get(asn,f"AS{asn}"), endpoints=len(endpoints),
                         median_rtt_ms=values[0], tail_rtt_ms=values[1],
                         loss_pct=values[2], responding_bucket_pct=values[3], rank=None))
    # Fastest observed latency is the primary rank, with explicit loss and
    # reachability gates to prevent heavily lossy endpoints appearing fastest.
    pool = [x for x in rows if x["median_rtt_ms"] is not None and
            x["responding_bucket_pct"] >= 99 and x["loss_pct"] <= 1]
    pool.sort(key=lambda x: (x["median_rtt_ms"], x["asn"]))
    if len(pool) >= 2:
        for i,x in enumerate(pool):
            x["rank"] = (pool[i-1]["rank"] if i and
                         round(x["median_rtt_ms"],3)==round(pool[i-1]["median_rtt_ms"],3) else i+1)
    for x in rows:
        x["status"] = ("ranked" if x["rank"] is not None else
                       "no_comparator" if x in pool else "failed_quality_gate")
        for k in ("median_rtt_ms","tail_rtt_ms","loss_pct","responding_bucket_pct"):
            if x[k] is not None: x[k] = round(x[k],3)
    return {"status":"experimental_comparison" if len(pool)>=2 else "no_rank",
            "coverage":coverage,"rows":sorted(rows,key=lambda x:(x["rank"] is None,x["rank"] or 0,x["asn"]))}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--country",required=True)
    p.add_argument("--city",help="Exact reported destination city, accents ignored")
    p.add_argument("--asns",nargs="+",type=int,default=list(COMPETITORS))
    p.add_argument("--from-countries",nargs="+",default=["US","BR","CO","ES","DE","JP"])
    p.add_argument("--af",type=int,choices=[4,6],default=4)
    p.add_argument("--days",type=int,default=7)
    p.add_argument("--sources-per-country",type=int,default=8)
    p.add_argument("--endpoints-per-asn",type=int,default=2)
    p.add_argument("--discover",action="store_true",help="List candidate anchors; no origin/results requests")
    p.add_argument("--cache",type=Path,default=Path("cache/reach"))
    p.add_argument("--out",type=Path,default=Path("reach.json"))
    args=p.parse_args()
    if not 1<=args.days<=30 or not 3<=args.sources_per_country<=20 or not 1<=args.endpoints_per_asn<=5:
        p.error("days 1–30, sources 3–20, endpoints 1–5")
    if not args.discover and not args.city:
        p.error("Specify a destination city to avoid geographic bias")
    countries=list(dict.fromkeys(c.upper() for c in args.from_countries))
    country=args.country.upper()
    asns=set(args.asns)
    end=int(datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    start=end-args.days*DAY
    anchors=inventory(args.af)
    candidates=[a for a in anchors if a["asn"] in asns and a["country"]==country and
                (not args.city or city_key(a["city"])==city_key(args.city))]
    out={"methodology":VERSION,"beta":True,"address_family":args.af,
         "destination_country":country,"destination_city":args.city,
         "start_utc":datetime.fromtimestamp(start,timezone.utc).isoformat(),
         "end_utc":datetime.fromtimestamp(end,timezone.utc).isoformat(),
         "requested_asns":sorted(asns),"candidate_anchors":candidates,
         "uncovered_asns":sorted(asns-{a["asn"] for a in candidates}),
         "limitations":["Current public anchor inventory and current RIS origin only; historical attribution unverified.",
                        "Endpoint RTT is round-trip, not transit-segment performance or throughput.",
                        "Observed sample, not a national or global census. Missing measurements are not proof of outages."],
         "corridors":{}}
    if not args.discover:
        mids=mesh_measurements(candidates,args.af) if candidates else {}
        targets=[]; rejected=[]
        for a in candidates:
            if sum(t["asn"]==a["asn"] for t in targets)>=args.endpoints_per_asn:
                continue
            if a["id"] not in mids:
                rejected.append({"anchor":a["id"],"reason":"no_unique_mesh_measurement"});continue
            origin=verify_origin(a)
            if not origin["valid"]:
                rejected.append({"anchor":a["id"],"reason":"origin_mismatch","origin":origin});continue
            targets.append(dict(a,measurement=mids[a["id"]],origin=origin))
        out["targets"]=targets
        out["rejected"]=rejected
        out["uncovered_asns"]=sorted(asns-{a["asn"] for a in targets})
        panel=source_panel(anchors,countries,asns,args.sources_per_country)
        sources=[a for items in panel.values() for a in items]
        out["source_panel"]=panel
        observations={}
        if len({a["asn"] for a in targets})>=2:
            for a in targets:
                observations[a["id"]]=collect(a,a["measurement"],sources,start,end,args.af,args.cache)
        for c, source in panel.items():
            out["corridors"][c]=compare(targets,source,observations,start,end)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.out.with_suffix(args.out.suffix+".tmp")
    tmp.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    tmp.replace(args.out)

if __name__ == "__main__":
    main()
