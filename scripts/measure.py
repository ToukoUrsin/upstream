#!/usr/bin/env python3
"""Measure the river graph against the strongest naive baseline (a circle around the bathing water).
Every number the app and README show comes from the numbers.json this writes.
Run: python scripts/measure.py  (reads store/upstream.rl, writes numbers.json and web/numbers.json)"""
import json, os, sys, subprocess, datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
from queries import Store
ROOT = os.path.join(os.path.dirname(__file__), '..')
CAP = 25000          # how far upstream (metres along the river) the app looks by default
RADII = [2000, 5000, 10000]
s = Store(os.path.join(ROOT, 'store', 'upstream.rl'))
sites = s.sites()
info = {}
def hours(uids):
    need = [u for u in uids if u not in info]
    for r in s.overflows(need) if need else []: info[r['uid']] = r
    return round(sum(info[u]['hours'] or 0 for u in uids))

inland_all = [x for x in sites if x['kind'] in ('river', 'lake')]
inland = [x for x in inland_all if x['reach'] is not None]
# the same overflow can sit in several sites' circles (the three Hampstead ponds share theirs): count pairs and distinct
D = dict(circle=set(), unmapped=set(), upstream=set(), graph=set(), graph_hours=0)
reach_any = {}          # uid -> drains to at least one site whose 5 km circle holds it
per_site, agg = [], {r: dict(circle=0, upstream=0, not_connected=0, unmapped=0, missed=0, missed_hours=0) for r in RADII}
graph_total, graph_hours, listed_tot, listed_up, listed_circle_not_up, listed_unmapped, listed_up_cap = 0, 0, 0, 0, 0, 0, 0
for x in inland:
    up = s.upstream(x, CAP)            # lakes: the walk starts from the whole lake (queries.Store.starts)
    li = s.listed(x)
    wide = s.circle(x, max(RADII))
    up_any = set(up) | set(s.far(x['id'], [u for u in set(wide) | li if u not in up]))
    D['graph'] |= set(up)
    graph_total += len(up); graph_hours += hours(up)
    row = dict(id=x['id'], name=x['name'], kind=x['kind'], upstream=len(up), upstream_hours=hours(up))
    for R in RADII:
        c = s.circle(x, R)
        a = agg[R]
        a['circle'] += len(c)
        a['upstream'] += sum(1 for u in c if u in up_any)
        a['not_connected'] += sum(1 for u, v in c.items() if v['on_river'] and u not in up_any)
        a['unmapped'] += sum(1 for u, v in c.items() if not v['on_river'])
        miss = set(up) - set(c)
        a['missed'] += len(miss); a['missed_hours'] += hours(miss)
        if R == 5000:
            for u, v in c.items():
                D['circle'].add(u)
                if not v['on_river']: D['unmapped'].add(u)
                reach_any[u] = reach_any.get(u, False) or u in up_any
            row.update(circle=len(c), circle_not_connected=sum(1 for u, v in c.items() if v['on_river'] and u not in up_any),
                       circle_unmapped=sum(1 for u, v in c.items() if not v['on_river']), missed_by_circle=len(miss), missed_hours=hours(miss))
    if li:
        c5 = s.circle(x, 5000)
        listed_tot += len(li); listed_up += len(li & set(up_any)); listed_up_cap += len(li & set(up))
        hours(li)            # loads info; the same split the app makes: on a mapped river but not upstream, or not on one
        listed_circle_not_up += sum(1 for u in li if u not in up_any and info.get(u, {}).get('river') is not None)
        listed_unmapped += sum(1 for u in li if u not in up_any and info.get(u, {}).get('river') is None)
    per_site.append(row)

c5 = agg[5000]
not_reach = {u for u, ok in reach_any.items() if not ok and u not in D['unmapped']}
distinct = dict(circle_overflows=len(D['circle']), circle_cannot_reach=len(not_reach),
                circle_cannot_reach_pct=round(100 * len(not_reach) / max(len(D['circle']), 1)), circle_unmapped=len(D['unmapped']),
                graph_upstream=len(D['graph']), graph_upstream_hours_2025=hours(D['graph']))
commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip() or None
out = dict(
    measured_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), commit=commit,
    scope='England inland bathing waters (rivers and lakes) that sit on the OS Open Rivers network',
    sites=len(inland), inland_sites=len(inland_all), upstream_cap_m=CAP,
    distinct=distinct,
    summed_over_sites=dict(
        note='each site counted on its own, so an overflow near two swim spots counts twice; the distinct figures above are the ones quoted',
        circle_radius_m=5000,
        circle_overflows=c5['circle'],
        circle_not_connected=c5['not_connected'],
        circle_not_connected_pct=round(100 * c5['not_connected'] / max(c5['circle'], 1)),
        circle_unmapped=c5['unmapped'],
        graph_upstream=graph_total, graph_upstream_hours_2025=graph_hours,
        missed_by_circle=c5['missed'], missed_hours_2025=c5['missed_hours']),
    baselines={str(R): agg[R] for R in RADII},
    company_listed_check=dict(listed=listed_tot, upstream=listed_up, upstream_within_cap=listed_up_cap, downstream_or_other_river=listed_circle_not_up, not_on_mapped_rivers_or_far=listed_unmapped),
    per_site=per_site,
    sources=dict(rivers='OS Open Rivers (Ordnance Survey, Open Government Licence)',
                 overflows='Environment Agency Event Duration Monitoring annual returns, 2025',
                 bathing='Environment Agency bathing water designations'),
)
for p in [os.path.join(ROOT, 'numbers.json'), os.path.join(ROOT, 'web', 'numbers.json')]:
    json.dump(out, open(p, 'w'), indent=1)
print(json.dumps({k: out[k] for k in ['sites', 'inland_sites', 'distinct', 'summed_over_sites', 'baselines', 'company_listed_check']}, indent=1))
