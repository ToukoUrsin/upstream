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

inland = [x for x in sites if x['kind'] in ('river', 'lake') and x['reach'] is not None]
per_site, agg = [], {r: dict(circle=0, upstream=0, not_connected=0, unmapped=0, missed=0, missed_hours=0) for r in RADII}
graph_total, graph_hours, listed_tot, listed_up, listed_circle_not_up, listed_unmapped = 0, 0, 0, 0, 0, 0
for x in inland:
    lake = s.lake_direct(x)   # lakes: outfalls straight into the same lake within 2 km count as reaching the site
    up = {**lake, **s.upstream(x, CAP)}
    up_any = {**lake, **s.upstream(x, 1e9)}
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
            row.update(circle=len(c), circle_not_connected=sum(1 for u, v in c.items() if v['on_river'] and u not in up_any),
                       circle_unmapped=sum(1 for u, v in c.items() if not v['on_river']), missed_by_circle=len(miss), missed_hours=hours(miss))
    li = s.listed(x)
    if li:
        c5 = s.circle(x, 5000)
        listed_tot += len(li); listed_up += len(li & set(up_any))
        listed_circle_not_up += sum(1 for u in li if u in c5 and c5[u]['on_river'] and u not in up_any)
        listed_unmapped += sum(1 for u in li if u not in up_any and not (u in c5 and c5[u]['on_river']))
    per_site.append(row)

c5 = agg[5000]
commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip() or None
out = dict(
    measured_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), commit=commit,
    scope='England inland bathing waters (rivers and lakes) that sit on the OS Open Rivers network',
    sites=len(inland), upstream_cap_m=CAP,
    headline=dict(
        circle_radius_m=5000,
        circle_overflows=c5['circle'],
        circle_not_connected=c5['not_connected'],
        circle_not_connected_pct=round(100 * c5['not_connected'] / max(c5['circle'], 1)),
        circle_unmapped=c5['unmapped'],
        graph_upstream=graph_total, graph_upstream_hours_2025=graph_hours,
        missed_by_circle=c5['missed'], missed_hours_2025=c5['missed_hours']),
    baselines={str(R): agg[R] for R in RADII},
    company_listed_check=dict(listed=listed_tot, upstream=listed_up, downstream_or_other_river=listed_circle_not_up, not_on_mapped_rivers_or_far=listed_unmapped),
    per_site=per_site,
    sources=dict(rivers='OS Open Rivers (Ordnance Survey, Open Government Licence)',
                 overflows='Environment Agency Event Duration Monitoring annual returns, 2025',
                 bathing='Environment Agency bathing water designations'),
)
for p in [os.path.join(ROOT, 'numbers.json'), os.path.join(ROOT, 'web', 'numbers.json')]:
    json.dump(out, open(p, 'w'), indent=1)
print(json.dumps({k: out[k] for k in ['sites', 'headline', 'baselines', 'company_listed_check']}, indent=1))
