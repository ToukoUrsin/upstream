#!/usr/bin/env python3
"""Check the one-statement walk (server/walk.py, MAIN/SIDE tree) against the exact walk over every FLOWS_TO link
(one hop per statement), from every bathing water and 600 random reaches, at 25 and 50 km. Writes docs/walk-check.json.
Run: python scripts/check_walk.py [store]"""
import os, sys, time, random, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
import walk
from queries import Store
ROOT = os.path.join(os.path.dirname(__file__), '..')
s = Store(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'store', 'upstream.rl'))
random.seed(1)
reaches = [r['i'] for r in s.q('MATCH (r:Reach) WHERE r.d_out >= 0 RETURN r.i AS i ORDER BY i')]
tests = [('site', x['id']) for x in s.sites()] + [('reach', i) for i in random.sample(reaches, 600)]
out = dict(tests=len(tests), by_cap={})
for cap in (25000, 50000):
    r = dict(starts=0, identical=0, reaches_exact=0, reaches_missing=0, reaches_extra=0, ms_one_statement=0.0, ms_by_hops=0.0, hop_statements=0, worst_ms=0, differ=[])
    for kind, x in tests:
        starts = s.starts(x)[0] if kind == 'site' else [x]
        if not starts: continue
        n0 = s.n; t = time.perf_counter(); ex = walk.reaches_by_hops(s.q, starts, cap); r['ms_by_hops'] += (time.perf_counter() - t) * 1000; r['hop_statements'] += s.n - n0
        t = time.perf_counter(); got = walk.reaches_upstream(s.q, starts, cap); ms = (time.perf_counter() - t) * 1000
        r['ms_one_statement'] += ms; r['worst_ms'] = max(r['worst_ms'], round(ms))
        r['starts'] += 1; r['identical'] += got == ex; r['reaches_exact'] += len(ex)
        r['reaches_missing'] += len(set(ex) - set(got)); r['reaches_extra'] += len(set(got) - set(ex))
        if got != ex: r['differ'].append(dict(kind=kind, start=x, exact=len(ex), missing=len(set(ex) - set(got)), extra=len(set(got) - set(ex))))
    r['ms_one_statement'] = round(r['ms_one_statement'] / r['starts'], 1); r['ms_by_hops'] = round(r['ms_by_hops'] / r['starts'], 1)
    r['hop_statements'] = round(r['hop_statements'] / r['starts'], 1)
    out['by_cap'][str(cap)] = r
    print(cap, {k: v for k, v in r.items() if k != 'differ'}, r['differ'][:5], file=sys.stderr)
out['peak_rss_mb'] = int(open('/proc/self/status').read().split('VmHWM:')[1].split()[0]) // 1024
json.dump(out, open(os.path.join(ROOT, 'docs', 'walk-check.json'), 'w'), indent=1)
