"""Run at image build: writes what the API answers for the home page and every bathing water's default page, straight
from the shipped store, so a machine waking from sleep can show them while it opens the store (about 8 s on a shared
CPU). The answers are the store's own state at build time, the same the API gives until the first feed refresh."""
import json, os, shutil, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
tmp = os.path.join(tempfile.mkdtemp(), 'pc.rl')
os.environ['STORE_RW'] = tmp
sys.path.insert(0, HERE)
import app

out = os.path.join(os.path.dirname(HERE), 'cache')
os.makedirs(os.path.join(out, 'site'), exist_ok=True)
t0 = time.time()
app.open_store()
dump = lambda d: json.dumps(d, separators=(',', ':'), default=str)
open(os.path.join(out, 'now.json'), 'w').write(dump(app._now()))
for sid in app.S['sites']:
    open(os.path.join(out, 'site', sid + '.json'), 'w').write(dump(app._site(sid, 25000)))
print('precache', len(app.S['sites']), 'sites in %.1fs' % (time.time() - t0), file=sys.stderr)
shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
