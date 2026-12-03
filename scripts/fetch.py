#!/usr/bin/env python3
"""Download the public source data into data/raw/ (cached). Run: python scripts/fetch.py"""
import json, os, sys, time, urllib.request, urllib.parse, zipfile, io
RAW = os.path.join(os.path.dirname(__file__), '..', 'data', 'raw')
os.makedirs(RAW, exist_ok=True)
UA = {'User-Agent': 'upstream-hackathon/1.0'}

def get(url, binary=False):
    for i in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                b = r.read()
                return b if binary else json.loads(b)
        except Exception as e:
            print('retry', url[:120], e, file=sys.stderr); time.sleep(3 * (i + 1))
    raise SystemExit('failed: ' + url)

def arcgis_all(layer, where='1=1', fields='*', sr=None):
    out, off = [], 0
    while True:
        q = {'where': where, 'outFields': fields, 'f': 'json', 'resultOffset': off, 'resultRecordCount': 1000, 'orderByFields': 'OBJECTID'}
        if sr: q['outSR'] = sr
        j = get(layer + '/query?' + urllib.parse.urlencode(q))
        feats = j.get('features', [])
        out += feats
        if not feats or not j.get('exceededTransferLimit'): break
        off += len(feats)
    return out

def cached(name, fn):
    p = os.path.join(RAW, name)
    if os.path.exists(p): return
    data = fn()
    with open(p, 'w') as f: json.dump(data, f)
    print('wrote', name, len(data) if hasattr(data, '__len__') else '')

# 1. OS Open Rivers (GeoPackage, Open Government Licence)
gp = os.path.join(RAW, 'oprvrs_gb.gpkg')
if not os.path.exists(gp):
    z = get('https://api.os.uk/downloads/v1/products/OpenRivers/downloads?area=GB&format=GeoPackage&redirect', binary=True)
    with zipfile.ZipFile(io.BytesIO(z)) as zf:
        name = [n for n in zf.namelist() if n.endswith('.gpkg')][0]
        with open(gp, 'wb') as f: f.write(zf.read(name))
    print('wrote oprvrs_gb.gpkg')

# 2. Environment Agency storm overflow annual returns (Event Duration Monitoring), 2025
EA_EDM = 'https://services1.arcgis.com/JZM7qJpmv7vJ0Hzx/arcgis/rest/services/edm_annual_returns_all_years_public/FeatureServer/0'
cached('edm_2025.json', lambda: arcgis_all(EA_EDM, where='annual_return_year=2025'))

# 3. Live storm overflow status, published by each water company (National Storm Overflow Hub / Stream)
LIVE = json.load(open(os.path.join(os.path.dirname(__file__), 'live_sources.json')))
if '--live' in sys.argv or not os.path.exists(os.path.join(RAW, 'live.json')):
    allf = []
    for name, url in LIVE.items():
        try:
            fs = arcgis_all(url, sr=4326)
            for f in fs: f['attributes']['_source'] = name
            allf += fs; print('live', name, len(fs))
        except SystemExit as e:
            print('live source failed', name, e, file=sys.stderr)
    with open(os.path.join(RAW, 'live.json'), 'w') as f: json.dump({'fetched': time.time(), 'features': allf}, f)

# 4. Bathing waters (EA): list + sampling point coordinates + latest classification
def bathing():
    props = 'name,eubwidNotation,type.label,samplingPoint.lat,samplingPoint.long,samplingPoint.easting,samplingPoint.northing,latestComplianceAssessment.complianceClassification.name,yearDesignated.label,district.label'
    url = 'https://environment.data.gov.uk/doc/bathing-water.json?_pageSize=700&_properties=' + props
    return get(url)['result']['items']
cached('bathing_waters.json', bathing)
print('ok')

# 5. Country boundaries (ONS Countries December 2023, ultra generalised; Open Government Licence). The overflow data is England's.
CTRY = 'https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/Countries_December_2023_Boundaries_UK_BUC/FeatureServer/0/query?where=1%3D1&outFields=CTRY23NM&outSR=4326&f=geojson'
cached('countries.geojson', lambda: get(CTRY))
