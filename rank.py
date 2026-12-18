#!/usr/bin/env python3
"""Experimental country/ASN IPv4 or IPv6 root-reachability ranking, RIPE Atlas public data."""
import argparse, collections, datetime as dt, json, math, statistics, time, urllib.request, urllib.parse, urllib.error, hashlib
from bisect import bisect_left, bisect_right
from pathlib import Path
BASE = 'https://atlas.ripe.net/api/v2/'
TARGETS = {1001:'K-root',1004:'F-root',1005:'I-root',1008:'L-root'}
DAY=86400
VERSION="0.2.0"

def target_panel(af):
    return {m+(1000 if af==6 else 0):name for m,name in TARGETS.items()}

def get(url):
    if not url.startswith(BASE): raise ValueError('Unexpected API URL')
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mihenk/0.2 research prototype','Accept':'application/json'}), timeout=90) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError) as e:
            if isinstance(e,urllib.error.HTTPError) and e.code not in (429,500,502,503,504): raise
            if attempt==3: raise
            delay=e.headers.get('Retry-After') if isinstance(e,urllib.error.HTTPError) else None
            time.sleep(min(120,int(delay)) if delay and delay.isdigit() else 2**attempt)

def endpoint(path, **params): return BASE+path+'?'+urllib.parse.urlencode(params)

def pages(url):
    """Iterate Atlas pages, rejecting loops and unexpectedly long pagination."""
    seen = set()
    url = urllib.parse.urljoin(BASE, url)
    while url:
        if url in seen or len(seen) >= 200:
            raise ValueError("Pagination loop or limit")
        seen.add(url)
        data = get(url)
        yield from data["results"]
        next_url = data.get("next")
        url = urllib.parse.urljoin(url, next_url) if next_url else None


def probes(country,af=4):
    url=endpoint('probes/',country_code=country,page_size=500,format='json'); out={}
    for x in pages(url):
        # Present-day status must not filter past performance. Exclude anchors.
        if x.get('is_public') is True and x.get(f'asn_v{af}') and x.get('country_code')==country and not x.get('is_anchor'):
            out[x['id']]={'asn':x[f'asn_v{af}'],'prefix':x.get(f'prefix_v{af}')}
    return out

def percentile(xs,q):
    a=sorted(xs); i=(len(a)-1)*q; j=int(i)
    return a[j]+(a[min(j+1,len(a)-1)]-a[j])*(i-j)

def sample(r):
    """ICMP attempts only; local errors/missing data not counted as packet loss."""
    sent=r.get('sent'); items=r.get('result')
    if not isinstance(sent,int) or sent<=0 or not isinstance(items,list) or len(items)!=sent or r.get('error'): return None
    vals=[]; lost=0
    for x in items:
        if not isinstance(x,dict) or 'error' in x: return None
        if 'rtt' in x:
            v=x['rtt']
            if not isinstance(v,(int,float)) or not math.isfinite(v) or v<0:return None
            vals.append(float(v))
        elif 'x' in x: lost+=1
        else: return None
    return vals,lost,sent

def fetch(country,days,cache,af=4):
    end=int(dt.datetime.now(dt.timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()); start=end-days*DAY
    meta=probes(country,af); ids=sorted(meta); cells=collections.defaultdict(list); seen=set()
    cache.mkdir(parents=True,exist_ok=True)
    for m in target_panel(af):
        for day in range(start,end,DAY):
            for offset in range(0,len(ids),40):
                batch=ids[offset:offset+40]; ident='-'.join(map(str,batch))
                key=hashlib.sha256(ident.encode()).hexdigest()[:24]; path=cache/f'{country}-{m}-{day}-{key}.json'
                if path.exists(): rows=json.loads(path.read_text())
                else:
                    rows=get(endpoint(f'measurements/{m}/results/',start=day,stop=day+DAY,probe_ids=','.join(map(str,batch)),format='json',public_only='true'))
                    if not isinstance(rows,list): raise ValueError('Unexpected Atlas result schema')
                    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(rows,separators=(',',':'))); tmp.replace(path)
                    time.sleep(0.25)
                for r in rows:
                    p=r.get('prb_id'); t=r.get('timestamp')
                    if p not in meta or not isinstance(t,int) or not day<=t<day+DAY or r.get('af')!=af or r.get('msm_id')!=m: continue
                    k=(m,p,t)
                    if k in seen: continue
                    s=sample(r)
                    if s is not None:
                        seen.add(k)
                        cells[(p,m,day)].append(s)
    return meta,cells,start,end

def mean(xs):return statistics.mean(xs)
def median(xs):return statistics.median(xs)

def evaluate(meta,cells,start,end,min_probes=3,min_days=None,min_prefixes=2,af=4):
    targets=target_panel(af)
    days=(end-start)//DAY; min_days=min_days if min_days is not None else days
    per_probe=collections.defaultdict(list)
    for (p,m,d),samples in cells.items():
        # 4 minute schedule; require half of expected valid rounds per day.
        if p not in meta or m not in targets or len(samples)<180:continue
        vals=[v for vs,_,_ in samples for v in vs]; sent=sum(s[2] for s in samples); lost=sum(s[1] for s in samples)
        # Keep complete loss cells, no invented RTT.
        per_probe[p].append((m,d,median(vals) if vals else None,percentile(vals,.95) if vals else None,100*lost/sent))
    grouped=collections.defaultdict(list)
    for p,info in meta.items():
        # Only complete target panels on each date. No best-target cherry picking.
        by_day=collections.defaultdict(dict)
        for m,d,med,tail,loss in per_probe[p]:by_day[d][m]=(med,tail,loss)
        good={d:panel for d,panel in by_day.items() if set(panel)==set(targets)}
        if len(good)<min_days:continue
        cells_p=[metrics for panel in good.values() for metrics in panel.values()]
        # Full loss makes RTT unavailable, never look artificially fast.
        latency_ok=all(c[0] is not None for c in cells_p)
        grouped[info['asn']].append({'probe':p,'prefix':info['prefix'],'days':len(good),'dates':set(good),'median':median([c[0] for c in cells_p]) if latency_ok else None,'p95':median([c[1] for c in cells_p]) if latency_ok else None,'loss':mean([c[2] for c in cells_p])})
    inventory=collections.Counter(v['asn'] for v in meta.values()); results=[]
    for asn,n in sorted(inventory.items()):
        ps=grouped[asn]; prefixes={p['prefix'] for p in ps if p['prefix']};
        # Require comparable dates for all included probes; report incomplete date panels explicitly.
        common=set.intersection(*(p['dates'] for p in ps)) if ps else set()
        ok=len(ps)>=min_probes and len(prefixes)>=min_prefixes and len(common)>=min_days and all(p['median'] is not None for p in ps)
        results.append({'asn':asn,'inventory_probes':n,'eligible_probes':len(ps),'prefixes':len(prefixes),'common_days':len(common),'median_rtt_ms':round(median([p['median'] for p in ps]),3) if ps and all(p['median'] is not None for p in ps) else None,'median_cell_p95_rtt_ms':round(median([p['p95'] for p in ps]),3) if ps and all(p['p95'] is not None for p in ps) else None,'mean_probe_loss_pct':round(mean([p['loss'] for p in ps]),4) if ps else None,'status':'eligible' if ok else 'insufficient_or_unmeasurable','rank':None,'score':None})
    # Country-relative rank percentile, tie-aware; no score if no comparator.
    pool=[r for r in results if r['status']=='eligible']; metrics={'median_rtt_ms':.40,'median_cell_p95_rtt_ms':.25,'mean_probe_loss_pct':.35}
    if len(pool)>1:
        # Sort each metric once instead of scanning every competitor for every ASN.
        ordered = {k: sorted(r[k] for r in pool) for k in metrics}
        for r in pool:
            r['score'] = round(100 * sum(
                w * (len(pool) - bisect_right(ordered[k], r[k])
                     + .5 * (bisect_right(ordered[k], r[k]) - bisect_left(ordered[k], r[k]) - 1))
                / (len(pool) - 1) for k, w in metrics.items()), 2)
        pool.sort(key=lambda r:(-r['score'],r['asn']))
        for i,r in enumerate(pool): r['rank']=pool[i-1]['rank'] if i and r['score']==pool[i-1]['score'] else i+1
    elif pool: pool[0]['status']='no_comparator'
    return sorted(results,key=lambda r:(r['rank'] is None,r['rank'] or 0,r['asn']))

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--countries',nargs='+',required=True); ap.add_argument('--days',type=int,default=7); ap.add_argument('--af',type=int,choices=(4,6),default=4); ap.add_argument('--cache',type=Path,default=Path('cache')); ap.add_argument('--out',type=Path,default=Path('rankings.json')); args=ap.parse_args()
    if not 1<=args.days<=30:ap.error('days must be 1–30')
    result={'methodology':'experimental-root-reachability-v0.2','version':VERSION,'address_family':args.af,'targets':target_panel(args.af),'countries':{}}
    for country in dict.fromkeys(c.upper() for c in args.countries):
        if len(country)!=2 or not country.isalpha():ap.error('Use two-letter country codes')
        print('Collecting',country,flush=True)
        try:
            meta,cells,start,end=fetch(country,args.days,args.cache,args.af)
            result['countries'][country]={'start_utc':dt.datetime.fromtimestamp(start,dt.timezone.utc).isoformat(),'end_utc':dt.datetime.fromtimestamp(end,dt.timezone.utc).isoformat(),'inventory_probes':len(meta),'rows':evaluate(meta,cells,start,end,af=args.af)}
        except (OSError,ValueError,KeyError,TypeError) as e:
            result['countries'][country]={'error':str(e),'rows':[]}; print('Country failed:',e,flush=True)
        args.out.parent.mkdir(parents=True,exist_ok=True)
        tmp=args.out.with_suffix(args.out.suffix+'.tmp'); tmp.write_text(json.dumps(result,indent=2)); tmp.replace(args.out)
    if any('error' in v for v in result['countries'].values()):raise SystemExit(1)
if __name__=='__main__':main()
