'use strict';
const $ = s => document.querySelector(s);
const metres = (la1, lo1, la2, lo2) => { const r = Math.PI / 180, x = (lo2 - lo1) * r * Math.cos((la1 + la2) / 2 * r), y = (la2 - la1) * r; return 6371000 * Math.hypot(x, y); };
const fmt = n => n == null ? '–' : Math.round(n).toLocaleString('en-GB');
const km = m => m == null ? '' : (Math.round(m / 100) / 10).toLocaleString('en-GB') + ' km';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const KIND = {river: 'River', lake: 'Lake', estuary: 'Estuary', coast: 'Coast'};
const KINDS = {river: 'Rivers', lake: 'Lakes', estuary: 'Estuaries', coast: 'Coast'};
const JUNK = /^\s*(not applicable|n\/?a|unknown|none|tbc|-|\?)\s*$/i;
let RIVERS = null, riversP = null;
let SITES = [], NUM = null, NOW = null, nowAt = 0, current = null, cap = 25000, showCircle = false, req = 0, view = 'home';

/* ---------- data ---------- */
const sitesP = fetch('/sites.json').then(r => r.json()).then(d => (SITES = d));
const numP = fetch('/numbers.json').then(r => r.json()).then(d => (NUM = d)).catch(() => null);
function loadNow(tries = 4) {
  nowAt = Date.now();
  return fetch('/api/now').then(r => r.ok ? r.json() : null).then(d => {
    if (!d) return;
    NOW = d; renderNow(); drawSites();
    // a server that has just woken up still holds the status from its last check: look again once it has read the feeds
    if (d.feed && Date.now() / 1000 - d.feed.at > 15 * 60 && tries > 0) setTimeout(() => loadNow(tries - 1), 15000);
  }).catch(() => null);
}

/* ---------- text helpers ---------- */
function titleCase(s) {
  s = String(s || '');
  if (s !== s.toUpperCase()) return s;   // keep names that already have their own casing
  return s.toLowerCase().replace(/(^|[\s(\-\/,.])([a-z])/g, (m, a, b) => a + b.toUpperCase())
    .replace(/\b(Cso|Stw|Wwtw|Sps|Ps|Tps|Sso|So|Cs|Wtw|Pst|Ssd|Uk)\b/g, w => w.toUpperCase());
}
const rname = r => titleCase(String(r).replace(/\s*\((?:[A-Z]|Coastal|Estuary|Estuarine|Freshwater)\)\s*$/i, ''));   // drop the returns' (S)/(E)/(C) water-type tags
const into = r => r && !JUNK.test(r) ? ' · into ' + esc(rname(r)) : '';
const oname = s => { const t = String(s || '').replace(/\s*\/\s*/g, ' '); const w = (t.replace(/\S*_\S*/g, ' ').trim() || t.replace(/_/g, ' ')).split(/\s+/); return titleCase(w.filter((x, i) => w.findIndex(y => y.toLowerCase() === x.toLowerCase()) === i).join(' ')); };   // drop raw asset codes like Spst_pscsoeo_x
function clock(sec) { return new Date(sec * 1000).toLocaleString('en-GB', {hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short'}); }
function ago(sec) {
  const m = (Date.now() / 1000 - sec) / 60;
  return m < 2 ? 'just now' : m < 90 ? Math.round(m) + ' min ago' : m < 48 * 60 ? Math.round(m / 60) + ' h ago' : 'on ' + clock(sec);
}
function since(ms) {
  if (!ms) return '';
  const h = (Date.now() - ms) / 3.6e6;
  return h < 1 ? 'for ' + Math.max(1, Math.round(h * 60)) + ' min' : h < 48 ? 'for ' + Math.round(h) + ' h' : 'since ' + new Date(ms).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'});
}
function liveText(o) { return o.status === 1 ? 'spilling' : o.status === 0 ? 'not spilling' : o.status === -1 ? 'offline' : 'no feed'; }
function norm(s) { return s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/['’]/g, '').replace(/[^a-z0-9 ]/g, ' '); }

/* ---------- home ---------- */
function renderNow() {
  if (!NOW) return;
  const sp = NOW.sites.filter(s => s.spilling > 0);
  const f = NOW.feed;
  // rivers and lakes, where upstream is the whole story, apart from beaches and estuaries, where tides mix the water
  const kind = {}; SITES.forEach(s => kind[s.id] = s.kind);
  const inl = SITES.filter(s => s.kind === 'river' || s.kind === 'lake').length, spI = sp.filter(s => kind[s.id] === 'river' || kind[s.id] === 'lake').length;
  $('#nowline').innerHTML = (sp.length
    ? '<span class="dot" aria-hidden="true"></span>A storm overflow is spilling upstream right now of <b>' + spI + '</b> of England\'s ' + inl + ' river and lake bathing waters, and up rivers reaching <b>' + (sp.length - spI) + '</b> of its ' + (SITES.length - inl) + ' beaches and estuaries.'
    : 'No storm overflow is spilling upstream of any bathing water right now.');
  $('#nowcap').textContent = 'Red on the map. Upstream means within 25\u00a0km up the river; for a beach or estuary, 25\u00a0km up the rivers that reach the sea within 3\u00a0km, or straight into the water within 2\u00a0km.' +
    (f ? ' Water company feeds, checked ' + ago(f.at) + '.' : '');
  const m = NOW.memory;
  if (m) { const el = document.querySelector('#ask-home .mem'); if (el) el.textContent = 'The graph holds ' + fmt(m.questions) + ' answered questions.'; }
}
function renderProof() {
  if (!NUM) return;
  const h = NUM.distinct;
  $('#proof').innerHTML = 'The usual way to ask what\'s near a swim spot is a circle. Around England\'s ' + NUM.sites + ' river and lake bathing waters on the river map, 5&nbsp;km circles flag <b>' + fmt(h.circle_overflows) +
    '</b> storm overflows, and <b>' + fmt(h.circle_cannot_reach) + ' (' + h.circle_cannot_reach_pct + '%)</b> of them sit downstream or on another river: their sewage can\'t reach the swim spot. Following the river instead finds <b>' + fmt(h.graph_upstream) +
    '</b>' + (h.graph_upstream === h.circle_cannot_reach ? ' (a different set)' : '') + ' that can, within ' + NUM.upstream_cap_m / 1000 + '&nbsp;km of river; they spilled for <b>' + fmt(h.graph_upstream_hours_2025) + ' hours</b> in 2025.';
}
function siteHits(q) {
  const words = norm(q).split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  return SITES.filter(s => { const t = norm([s.name, s.district, s.river, KIND[s.kind], s.kind === 'lake' && s.lat > 54.1 && s.lon < -2.6 ? 'lake district cumbria' : ''].join(' ')); return words.every(w => t.includes(w)); });
}
const PC = /^([A-Za-z]{1,2}\d[A-Za-z\d]?)\s*(\d[A-Za-z]{2})?$/;
let placeT = 0, placeReq = 0, PLACES = [];
async function places(q) {
  const my = ++placeReq, t = q.trim();
  if (t.length < 3 && !PC.test(t)) { PLACES = []; return; }
  let out = [];
  try {
    const m = t.match(PC);
    if (m && m[2]) { const r = await (await fetch('https://api.postcodes.io/postcodes/' + encodeURIComponent(t))).json(); if (r.result) out = [{name: r.result.postcode, area: r.result.admin_district, lat: r.result.latitude, lon: r.result.longitude, country: r.result.country}]; }
    else if (m) { const r = await (await fetch('https://api.postcodes.io/outcodes/' + encodeURIComponent(t))).json(); if (r.result) out = [{name: r.result.outcode, area: (r.result.admin_district || []).slice(0, 2).join(', '), lat: r.result.latitude, lon: r.result.longitude, country: (r.result.country || []).includes('England') ? 'England' : (r.result.country || [])[0]}]; }
    else if (t.match(/^[A-Za-z]{1,2}\d[A-Za-z\d]?\s*\d[A-Za-z]?$/)) { const r = await (await fetch('https://api.postcodes.io/postcodes/' + encodeURIComponent(t) + '/autocomplete')).json(); if (r.result && r.result.length) return places(r.result[0]); }
    else {
      const r = await (await fetch('https://api.postcodes.io/places?limit=40&q=' + encodeURIComponent(t))).json();
      const rank = {City: 0, Town: 1, 'Suburban Area': 2, Village: 3, Hamlet: 4}, lt = t.toLowerCase();
      out = (r.result || []).filter(p => p.country === 'England')
        .sort((a, b) => (rank[a.local_type] ?? 5) - (rank[b.local_type] ?? 5) || (a.name_1.toLowerCase() === lt ? 0 : 1) - (b.name_1.toLowerCase() === lt ? 0 : 1))
        .slice(0, 6).map(p => ({name: p.name_1, area: p.district_borough || p.county_unitary || p.region, lat: p.latitude, lon: p.longitude}));
      // a town in Wales or Scotland is named, with why it has no answer
      if (!out.some(p => p.name.toLowerCase() === lt)) out = (r.result || []).filter(p => p.country !== 'England' && p.name_1.toLowerCase() === lt).slice(0, 1).map(p => ({name: p.name_1, country: p.country})).concat(out);
    }
  } catch (e) { out = []; }
  if (my === placeReq) PLACES = out;
}
function loadRivers() { return riversP || (riversP = fetch('/rivers.json').then(r => r.json()).then(d => (RIVERS = d)).catch(() => (RIVERS = []))); }
function riverHits(q) {
  if (!RIVERS) return [];
  const words = norm(q).split(/\s+/).filter(w => w && w !== 'river');
  if (!words.length) return [];
  return RIVERS.filter(r => { const t = norm(r[0]); return words.every(w => t.split(' ').some(x => x.startsWith(w))); }).sort((a, b) => b[3] - a[3]).slice(0, 6);
}
const ptHash = (lat, lon) => '#/p/' + lat.toFixed(5) + ',' + lon.toFixed(5);
function renderResults() {
  const q = $('#q').value.trim();
  $('#hint').hidden = !!q && !pin;
  if (!q) { $('#results').innerHTML = ''; $('#list').hidden = false; return; }
  $('#list').hidden = true;
  const nq = norm(q).trim(), hits = siteHits(q).sort((a, b) => (norm(b.name).includes(nq) ? 1 : 0) - (norm(a.name).includes(nq) ? 1 : 0)).slice(0, 12);
  let h = '';
  if (hits.length) h += '<h3>Bathing waters</h3><ul>' + hits.map(s => '<li><a href="#/s/' + encodeURIComponent(s.id) + '"><span class="n">' + esc(s.name) + '</span><span class="d">' + esc(s.district || '') + '</span></a></li>').join('') + '</ul>';
  const rv = riverHits(q);
  let hr = '';
  if (rv.length) hr += '<h3>Rivers</h3><ul>' + rv.map((r, k) => '<li><a href="#/" data-river="' + k + '"><span class="n">' + esc(r[0]) + '</span><span class="d">' + esc([r[1] ? 'ends in ' + r[1] : '', fmt(r[3]) + ' km'].filter(Boolean).join(' · ')) + '</span></a></li>').join('') + '</ul>';
  let hp = '';
  if (PLACES.length) hp += '<h3>Places</h3><ul>' + PLACES.map(p => p.country && p.country !== 'England' ? '<li class="out"><span class="n">' + esc(p.name) + '</span><span class="d">' + esc(p.country) + ': outside England, where the overflow data stops</span></li>' : '<li><a href="' + ptHash(p.lat, p.lon) + '" data-place="1"><span class="n">' + esc(p.name) + '</span><span class="d">' + esc(p.area || '') + '</span></a></li>').join('') + '</ul>';
  // a town typed in full comes before rivers whose names only start the same way (Bath before River Batherm)
  // and a town typed in full comes first of all when no bathing water is named after it (York before the Yorkshire beaches)
  const exact = PLACES.some(p => norm(p.name) === norm(q));
  h = exact && !hits.some(s => norm(s.name).includes(nq)) ? hp + h + hr : h + (exact ? hp + hr : hr + hp);
  if (!h) h = '<p class="empty">Nothing in England matches “' + esc(q) + '” yet. Try a bathing water, river, English town or postcode, or tap a river on the map.</p>';
  $('#results').innerHTML = h;
  $('#results').querySelectorAll('a[data-place]').forEach(a => a.onclick = e => { e.preventDefault(); const [lat, lon] = a.getAttribute('href').slice(4).split(',').map(Number); goPlace(lat, lon, a.querySelector('.n').textContent); });
  $('#results').querySelectorAll('a[data-river]').forEach(a => a.onclick = e => { e.preventDefault(); goRiver(rv[+a.dataset.river]); });
}
let pin = null;
function setPin(lon, lat, label) {
  if (pin) { pin.remove(); pin = null; }
  if (lon == null || !window.maplibregl) return;
  const el = document.createElement('div'); el.className = 'pin'; el.innerHTML = '<span>' + esc(label || '') + '</span>';
  pin = new maplibregl.Marker({element: el, anchor: 'bottom'}).setLngLat([lon, lat]).addTo(map);
}
// a place or a river is a map view with its own link (#/at/bbox/label[/pin]), so back, reload and sharing keep it
const f4 = x => (+x).toFixed(4);
// a town or postcode goes straight to the biggest river within 1.2 km of it; with none, the map opens there to tap a river
async function goPlace(lat, lon, label) {
  const at = '#/at/' + [lon - 0.03, lat - 0.018, lon + 0.03, lat + 0.018].map(f4).join(',') + '/' + encodeURIComponent(label) + '/pin';
  $('#hint').hidden = false; $('#hint').textContent = 'Finding the biggest river near ' + label + '…';
  let s = null; try { const r = await fetch('/api/snap?lat=' + lat + '&lon=' + lon); if (r.ok) s = await r.json(); } catch (e) {}
  if (s && s.snap_m != null) try { sessionStorage.setItem('from', JSON.stringify({h: ptHash(s.lat, s.lon), label, m: s.snap_m})); } catch (e) {}
  location.hash = s && s.snap_m != null ? ptHash(s.lat, s.lon) : at;
}
// the place a search snapped from, so its point page says how far the river is from it (not 0 m from the line)
function FROM() { try { return JSON.parse(sessionStorage.getItem('from') || 'null'); } catch (e) { return null; }
}
function goRiver(r) { location.hash = '#/at/' + [r[4], r[5], r[6], r[7]].map(f4).join(',') + '/' + encodeURIComponent(r[0]); }
function showAt(b, label, withPin) {
  view = 'home';
  ensureMap().then(() => {
    map.resize();
    if (withPin) setPin((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, label); else setPin(null);
    map.fitBounds([[b[0], b[1]], [b[2], b[3]]], {padding: 30, maxZoom: 13, duration: 0});
  });
  $('#hint').hidden = false;
  const cy = (b[1] + b[3]) / 2, cx = (b[0] + b[2]) / 2;
  const bw = withPin ? SITES.map(s => [s, metres(cy, cx, s.lat, s.lon)]).filter(x => x[1] < 5000).sort((p, q) => p[1] - q[1])[0] : null;
  $('#hint').innerHTML = '<b>' + (withPin ? '' : esc(label) + ': ') + 'Now tap the river where you swim.</b> The blue lines on the map are rivers.' +
    (bw ? ' The nearest bathing water is <a href="#/s/' + encodeURIComponent(bw[0].id) + '">' + esc(bw[0].name) + '</a>, ' + km(bw[1]) + ' away.' : '') +
    (withPin ? ' <a href="' + ptHash(cy, cx) + '" id="nearriver">Or trace the biggest river near ' + esc(label) + '</a>.' : '');
  const nr = $('#nearriver');
  if (nr) nr.onclick = async e => { e.preventDefault(); nr.textContent = 'Finding the river…'; let s = null; try { const r = await fetch('/api/snap?lat=' + cy + '&lon=' + cx); if (r.ok) s = await r.json(); } catch (x) {} location.hash = s ? ptHash(s.lat, s.lon) : ptHash(cy, cx); };
  $('#map').scrollIntoView({block: 'start'});
}
function renderList() {
  let html = '';
  for (const k of ['river', 'lake', 'estuary', 'coast']) {
    const g = SITES.filter(s => s.kind === k); if (!g.length) continue;
    const ul = '<ul>' + g.map(s => '<li><a href="#/s/' + encodeURIComponent(s.id) + '"><span class="n">' + esc(s.name) + '</span><span class="d">' + esc(s.district || '') + '</span></a></li>').join('') + '</ul>';
    // the long sea lists fold away, so a phone isn't a 25,000 px page
    html += g.length > 60 ? '<details class="grp"><summary><h3>' + KINDS[k] + ' <span class="muted">' + g.length + '</span></h3></summary>' + ul + '</details>' : '<h3>' + KINDS[k] + ' <span class="muted">' + g.length + '</span></h3>' + ul;
  }
  $('#list').innerHTML = '<h3 class="all">All bathing waters</h3>' + html;
}
$('#q').addEventListener('focus', loadRivers, {once: true});
$('#q').addEventListener('input', () => { loadRivers().then(renderResults); renderResults(); clearTimeout(placeT); placeT = setTimeout(() => places($('#q').value).then(renderResults), 250); });
$('#q').addEventListener('keydown', async e => {
  if (e.key !== 'Enter') return;
  e.preventDefault();
  const qv = $('#q').value.trim().toLowerCase();
  let a = [...document.querySelectorAll('#results a[data-place]')].find(x => (x.querySelector('.n')?.textContent || '').trim().toLowerCase() === qv) || $('#results a');
  if (!a && $('#q').value.trim().length >= 3) { clearTimeout(placeT); await places($('#q').value); renderResults(); a = $('#results a'); }
  if (a) a.click();
});
$('#q').addEventListener('focus', () => { if (innerWidth < 720) setTimeout(() => $('#q').scrollIntoView({block: 'start', behavior: 'smooth'}), 300); });

/* ---------- question box ---------- */
const ASKS = {
  home: ['Which swim spots are spilling now?', 'Which company spilled most in 2025?', 'What drains into Windermere?'],
  site: ['Is anything spilling upstream now?', 'Which overflow spilled most in 2025?', 'Who runs the overflows upstream?'],
};
const ANS = (() => { try { return JSON.parse(sessionStorage.getItem('ans') || '{}'); } catch (e) { return {}; } })();   // answers survive a reload of the tab
function askBox(el, kind, ctx, key) {
  el.innerHTML = '<div class="ask"><h3>' + (kind === 'home' ? 'Ask the river graph' : 'Ask about this water') + '</h3>' +
    '<p class="small">An AI agent answers by querying the same graph, and every answer is stored in it. <span class="mem"></span></p>' +
    '<form><label class="sr" for="aq-' + kind + '">Your question</label><input id="aq-' + kind + '" maxlength="300" autocomplete="off" placeholder="' + (kind === 'home' ? 'Ask about England\'s rivers…' : 'Ask about this water…') + '"><button type="submit">Ask</button></form>' +
    '<div class="chips">' + ASKS[kind].map(q => '<button type="button">' + esc(q) + '</button>').join('') + '</div><div class="out" aria-live="polite"></div></div>';
  const inp = el.querySelector('input'), btn = el.querySelector('button[type=submit]'), out = el.querySelector('.out');
  let busy = false, lastQ = '', lastT = 0;
  const chipsEl = el.querySelector('.chips');
  const bindChips = root => root.querySelectorAll('button[data-q]').forEach(b => b.onclick = () => go(b.dataset.q));
  // the questions the graph already holds about this water ((:Question)-[:ABOUT]->(:BathingWater)) join the suggestions
  if (ctx.site) fetch('/api/asked?site=' + encodeURIComponent(ctx.site)).then(r => r.ok ? r.json() : []).then(rows => {
    const have = new Set(ASKS[kind].map(q => q.toLowerCase()));
    const more = rows.map(r => r.text).filter(t => t && !have.has(t.toLowerCase())).slice(0, 3);
    if (more.length && el.isConnected) { chipsEl.insertAdjacentHTML('beforeend', '<span class="small asked">Asked here before:</span>' + more.map(q => '<button type="button" data-q="' + esc(q) + '">' + esc(q) + '</button>').join('')); bindChips(chipsEl); }
  }).catch(() => {});
  if (ANS[key] && ANS[key].html) { out.innerHTML = ANS[key].html; inp.value = ANS[key].q; bindChips(out); }
  const go = async q => {
    q = q.trim(); if (busy || q.length < 3 || (q === lastQ && Date.now() - lastT < 3000)) return;   // a double click or Enter right after an answer does not ask again
    busy = true; btn.disabled = true; inp.value = q;
    out.innerHTML = '<div class="answer"><p class="muted">Querying the graph…</p></div>';
    let d, code;
    try { const r = await fetch('/api/ask', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({q}, ctx))}); code = r.status; d = await r.json(); }
    catch (e) { d = {error: 'Couldn\'t reach the server. Try again.'}; }
    busy = false; btn.disabled = false; lastQ = q; lastT = Date.now();
    if (d.stored && NOW && NOW.memory) { NOW.memory.questions++; document.querySelectorAll('#ask-home .mem').forEach(el => el.textContent = 'The graph holds ' + fmt(NOW.memory.questions) + ' answered questions.'); }
    if (d.error) { out.innerHTML = '<div class="answer"><p>' + esc(d.error) + '</p></div>'; return; }
    const src = d.source === 'model' ? 'Answered by the AI agent (' + esc(d.model) + ') from the graph at ' + esc(clock(d.at)) + '. The tools it called are below.' :
      d.source === 'memory' ? 'Stored answer from ' + esc(ago(d.at)) + ', read back from the graph without calling the model.' :
      'The model is unavailable right now, so this is the last answer the graph stored for this question (' + esc(clock(d.at)) + ').';
    const steps = (d.steps || []).map(s => '<li><b>' + esc(s.tool) + '</b> ' + (s.tool === 'read_cypher' ? '<pre>' + esc(s.args.statement) + '</pre>' : '<code>' + esc(JSON.stringify(s.args)) + '</code>') +
      ' <span class="small">' + s.ms + ' ms' + (s.rows != null ? ' · ' + s.rows + ' rows' : '') + (s.error ? ' · error: ' + esc(s.error) : '') + '</span></li>').join('');
    const html = '<div class="answer">' + esc(d.answer.replace(/\*\*?([^*]+)\*\*?/g, '$1')).split(/\n+/).map(p => '<p>' + p + '</p>').join('') + '<p class="small">' + src + '</p>' +
      (steps ? '<details><summary>How the agent found this (' + d.steps.length + ' tool call' + (d.steps.length === 1 ? '' : 's') + ')</summary><ol>' + steps + '</ol></details>' : '') + '</div>';
    const rel = (d.related || []).length ? '<div class="rel"><span class="small">Similar questions the graph has answered:</span>' + d.related.map(t => '<button type="button" data-q="' + esc(t) + '">' + esc(t) + '</button>').join('') + '</div>' : '';
    out.innerHTML = html + rel; bindChips(out); ANS[key] = {q, html: html + rel};
    try { sessionStorage.setItem('ans', JSON.stringify(ANS)); } catch (e) {}
  };
  el.querySelector('form').onsubmit = e => {
    e.preventDefault();
    if (inp.value.trim().length < 3) { inp.focus(); out.innerHTML = '<p class="small">Type a question, or pick one of the suggestions.</p>'; return; }
    go(inp.value);
  };
  el.querySelectorAll('.chips button').forEach(b => b.onclick = () => go(b.textContent));
}

/* ---------- map ---------- */
let map = null, mapReady = null, popup = null;
function loadMapLib() {
  if (window.maplibregl) return Promise.resolve();
  return new Promise((ok, bad) => {
    const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/vendor/maplibre-gl.css'; document.head.appendChild(l);
    const s = document.createElement('script'); s.src = '/vendor/maplibre-gl.js'; s.onload = ok; s.onerror = bad; document.head.appendChild(s);
  });
}
const PAL = {linen: '#F4EFE4', paper: '#FBF8F1', water: '#DCE6EA', rule: '#D9CFBC', sepia: '#6B5E4B', ink: '#2A2620', prussian: '#1E4D78', carmine: '#A8231C'};
const ENGLAND = [[-6.2, 49.95], [1.8, 55.8]];
function ensureMap() {
  if (mapReady) return mapReady;
  mapReady = loadMapLib().then(() => new Promise(ok => {
    map = new maplibregl.Map({container: 'map', style: 'https://tiles.openfreemap.org/styles/positron', bounds: ENGLAND, fitBoundsOptions: {padding: 20},
      attributionControl: {compact: true, customAttribution: 'Rivers: OS Open Rivers © Crown copyright · Overflows: Environment Agency, water companies'}});
    map.addControl(new maplibregl.NavigationControl({showCompass: false}), 'bottom-right');
    map.addControl({onAdd() { const d = document.createElement('div'); d.className = 'maplibregl-ctrl mapkey'; d.innerHTML = '<span><i class="k-sp"></i>Overflow spilling upstream now</span><span><i class="k-bw"></i>Bathing water</span>'; return d; }, onRemove() {}}, 'top-left');
    map.on('load', () => {
      const set = (id, p, v) => { if (map.getLayer(id)) map.setPaintProperty(id, p, v); };
      set('background', 'background-color', PAL.linen); set('water', 'fill-color', PAL.water); set('waterway', 'line-color', '#7E9FB4');
      set('park', 'fill-color', '#EAE5D6'); set('landcover_wood', 'fill-color', '#E8E3D3'); set('landuse_residential', 'fill-color', '#EEE8DA'); set('building', 'fill-color', '#E6DECD');
      for (const l of map.getStyle().layers) {
        if (l.type === 'symbol' && l.paint && 'text-color' in (l.paint || {})) map.setPaintProperty(l.id, 'text-color', '#5E5342');
        if (/highway|road/.test(l.id) && l.type === 'line') map.setPaintProperty(l.id, 'line-color', /casing/.test(l.id) ? '#E2D9C6' : '#FBF8F1');
      }
      for (const s of ['river', 'circle', 'ovf', 'site', 'sites']) map.addSource(s, {type: 'geojson', data: fc([])});
      const under = (map.getStyle().layers.find(l => l.type === 'symbol') || {}).id;
      map.addLayer({id: 'river', type: 'line', source: 'river', layout: {'line-cap': 'round', 'line-join': 'round'},
        paint: {'line-color': PAL.prussian, 'line-width': ['interpolate', ['linear'], ['zoom'], 7, 1.6, 11, 3, 14, 5], 'line-opacity': .9}}, under);
      map.addLayer({id: 'circle', type: 'line', source: 'circle', paint: {'line-color': PAL.sepia, 'line-width': 1.25, 'line-dasharray': [3, 3]}}, under);
      map.addLayer({id: 'sites', type: 'circle', source: 'sites', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, ['case', ['>', ['coalesce', ['get', 'spilling'], 0], 0], 4.5, 3], 10, ['case', ['>', ['coalesce', ['get', 'spilling'], 0], 0], 8, 6]],
        'circle-color': ['case', ['>', ['coalesce', ['get', 'spilling'], 0], 0], PAL.carmine, PAL.paper], 'circle-stroke-color': ['case', ['>', ['coalesce', ['get', 'spilling'], 0], 0], PAL.paper, PAL.prussian], 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'ovf-other', type: 'circle', source: 'ovf', filter: ['!=', ['get', 'role'], 'upstream'],
        paint: {'circle-radius': 4.5, 'circle-color': ['case', ['==', ['get', 'status'], 1], PAL.carmine, PAL.linen], 'circle-stroke-color': PAL.sepia, 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'ovf-pulse', type: 'circle', source: 'ovf', filter: ['all', ['==', ['get', 'role'], 'upstream'], ['==', ['get', 'status'], 1]],
        paint: {'circle-radius': 10, 'circle-color': PAL.carmine, 'circle-opacity': .25, 'circle-stroke-width': 0}});
      map.addLayer({id: 'ovf-up', type: 'circle', source: 'ovf', filter: ['==', ['get', 'role'], 'upstream'],
        paint: {'circle-radius': ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'hours'], 0]], 0, 4, 10, 6, 40, 9],
                'circle-color': ['case', ['==', ['get', 'status'], 1], PAL.carmine, PAL.ink], 'circle-stroke-color': PAL.paper, 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'site', type: 'circle', source: 'site', paint: {'circle-radius': 8, 'circle-color': PAL.paper, 'circle-stroke-color': PAL.ink, 'circle-stroke-width': 3}});
      for (const id of ['ovf-up', 'ovf-other', 'sites']) {
        map.on('mouseenter', id, () => map.getCanvas().style.cursor = 'pointer');
        map.on('mouseleave', id, () => map.getCanvas().style.cursor = '');
      }
      map.on('click', e => {
        const f = map.queryRenderedFeatures([[e.point.x - 6, e.point.y - 6], [e.point.x + 6, e.point.y + 6]], {layers: ['ovf-up', 'ovf-other', 'sites']});
        const o = f.find(x => x.layer.id !== 'sites'), s = f.find(x => x.layer.id === 'sites');
        if (o) return focusRow(o.properties.uid, true);
        if (s) { location.hash = '#/s/' + encodeURIComponent(s.properties.id); return; }
        if ((view === 'home' || view === 'point') && map.getZoom() < 9) return map.easeTo({center: e.lngLat, zoom: Math.min(map.getZoom() + 3, 11)});   // zoomed out, a click is a zoom, not a river
        if (view === 'home' || view === 'point') location.hash = ptHash(e.lngLat.lat, e.lngLat.lng) + (cap === 25000 ? '' : '/' + cap / 1000);
      });
      pulse(); drawSites();
      const at = document.querySelector('.maplibregl-ctrl-attrib'); if (at) at.classList.remove('maplibregl-compact-show');
      ok();
    });
  }));
  return mapReady;
}
function drawSites() {
  if (!map || !map.getSource('sites') || !SITES.length) return;
  const now = {}; if (NOW) for (const s of NOW.sites) now[s.id] = s;
  map.getSource('sites').setData(fc(SITES.map(s => ({type: 'Feature', properties: {id: s.id, spilling: (now[s.id] || {}).spilling || 0}, geometry: {type: 'Point', coordinates: [s.lon, s.lat]}}))));
}
function pulse() {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const t0 = performance.now();
  const step = t => {
    if (map && map.getLayer('ovf-pulse')) {
      const k = ((t - t0) % 1800) / 1800, e = 1 - Math.pow(1 - k, 3);
      map.setPaintProperty('ovf-pulse', 'circle-radius', 7 + 13 * e);
      map.setPaintProperty('ovf-pulse', 'circle-opacity', .35 * (1 - k));
    }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
const fc = f => ({type: 'FeatureCollection', features: f});
function decode(str) {
  const out = []; let i = 0, lat = 0, lon = 0;
  while (i < str.length) {
    for (const k of [0, 1]) {
      let b, s = 0, r = 0;
      do { b = str.charCodeAt(i++) - 63; r |= (b & 0x1f) << s; s += 5; } while (b >= 0x20);
      const d = r & 1 ? ~(r >> 1) : r >> 1;
      if (k === 0) lat += d; else lon += d;
    }
    out.push([lon / 1e5, lat / 1e5]);
  }
  return out;
}
function circlePoly(lon, lat, m) {
  const pts = [], R = 6371000;
  for (let a = 0; a <= 360; a += 4) {
    const t = a * Math.PI / 180, dLat = (m * Math.cos(t)) / R, dLon = (m * Math.sin(t)) / (R * Math.cos(lat * Math.PI / 180));
    pts.push([lon + dLon * 180 / Math.PI, lat + dLat * 180 / Math.PI]);
  }
  return pts;
}
function clearOverlay() {
  if (!map || !map.getSource('river')) return;
  for (const s of ['river', 'circle', 'ovf', 'site']) map.getSource(s).setData(fc([]));
  if (popup) popup.remove();
}

/* ---------- a place on the river: a bathing water (#/s/id) or any point (#/p/lat,lon) ---------- */
async function openPlace(kind, arg) {
  const my = ++req;
  view = kind === 's' ? 'site' : 'point';
  await sitesP;
  let url, P;
  if (kind === 's') {
    const s = SITES.find(x => x.id === arg);
    if (!s) { clearOverlay(); $('#h-site').textContent = 'Not found'; $('#meta').textContent = ''; $('#facts').innerHTML = '<p>No bathing water with this id. <a href="#/">See all swim spots</a>.</p>'; $('#ask-site').innerHTML = $('#foot').innerHTML = ''; return; }
    $('#h-site').textContent = s.name;
    $('#meta').textContent = [s.river && s.river.trim() ? s.river : KIND[s.kind], s.district, s.cls ? 'rated ' + s.cls + (s.cls_year ? ' by the Environment Agency in ' + s.cls_year : ' by the Environment Agency') : 'not yet rated by the Environment Agency'].filter(Boolean).join(' · ');
    document.title = s.name + ' · Upstream';
    url = '/api/site/' + encodeURIComponent(s.id) + '?cap=' + cap;
    P = {key: 's:' + s.id, ctx: {site: s.id}, hash: '#/s/' + encodeURIComponent(s.id)};
  } else {
    const [lat, lon] = arg;
    $('#h-site').textContent = 'Tracing the river…'; $('#meta').textContent = 'The point you chose: ' + lat.toFixed(4) + ', ' + lon.toFixed(4);
    document.title = 'A point on the river · Upstream';
    url = '/api/point?lat=' + lat + '&lon=' + lon + '&cap=' + cap;
    P = {key: 'p:' + lat.toFixed(4) + ',' + lon.toFixed(4), ctx: {lat, lon}, hash: ptHash(lat, lon)};
  }
  $('#facts').innerHTML = '<p class="big muted">Tracing the river…</p>'; $('#foot').innerHTML = '';
  askBox($('#ask-site'), 'site', P.ctx, P.key);
  const mp = ensureMap();
  let d;
  try {
    const r = await fetch(url);
    d = await r.json();
    if (!r.ok) throw new Error(d.error || r.status);
  } catch (e) {
    if (my !== req) return;
    if (kind === 'p') $('#h-site').textContent = /England/.test(e.message) ? 'Outside England' : 'Couldn\'t trace this river';
    if (/England/.test(e.message)) { $('#facts').innerHTML = '<p>' + esc(e.message) + ' <a href="#/">Back to the map</a>.</p>'; $('#ask-site').innerHTML = ''; return; }
    $('#facts').innerHTML = '<p>' + esc(e.message) + '.</p><button class="retry" type="button" id="retry">Try again</button>';
    $('#retry').onclick = () => openPlace(kind, arg);
    return;
  }
  if (my !== req) return;
  d.P = P;
  $('#site .back').textContent = d.point ? 'Back to the map' : 'All swim spots';
  if (d.point) {
    const p = d.point;
    d.site = {kind: 'river', lon: p.lon, lat: p.lat, on_network: !!p.river || p.river === '', point: true};
    if (p.river == null) d.site.on_network = false;
    if (p.river == null) $('#ask-site').innerHTML = '';
    $('#h-site').textContent = p.river == null ? (p.country && p.country !== 'England' ? 'Outside England' : 'Not on a mapped river') : p.river ? p.river : 'An unnamed stream';
    if (p.river == null && p.country && p.country !== 'England') $('#meta').textContent = 'This point is in ' + p.country + ', outside England. The storm overflow data covers England only.';
    else if (p.river == null) $('#meta').innerHTML = 'Nothing on the river map within 600\u00a0m of the point you chose.' + (p.nearest ? ' The nearest mapped river is <a href="' + ptHash(p.nearest.lat, p.nearest.lon) + '">' + esc(p.nearest.name || 'an unnamed stream') + '</a>, ' + fmt(p.nearest.snap_m) + '\u00a0m away.' : '');
    else { const fr = FROM(); $('#meta').textContent = p.river == null ? '' : (fr && location.hash.startsWith(fr.h) ? 'The biggest river near ' + fr.label + ', ' + fmt(fr.m) + '\u00a0m from the place you searched' : 'The point you chose, ' + fmt(p.snap_m) + '\u00a0m from the ' + (p.form === 'lake' ? 'lake' : 'river') + ' line') + (p.country && p.country !== 'England' ? ', in ' + p.country : ''); }
  }
  current = d;
  renderFacts(d);
  if (d.feed && Date.now() / 1000 - d.feed.at > 1200) recheck(my, url, 3);
  try { await mp; } catch (e) { $('#map').innerHTML = '<p class="note">The map could not load. The list below is complete.</p>'; return; }
  if (my !== req) return;
  drawMap(d, true);
}
// A machine waking from sleep answers from its last feed check, then reads the feeds again (about 20 s): when newer
// statuses are in, update them in place, keeping the reader's scroll position.
function recheck(my, url, tries) {
  setTimeout(async () => {
    if (my !== req || !current) return;
    let d;
    try { const r = await fetch(url); d = await r.json(); if (!r.ok) return; } catch (e) { return; }
    if (my !== req) return;
    if (!d.feed || (current.feed && d.feed.at <= current.feed.at)) { if (tries > 1) recheck(my, url, tries - 1); return; }
    const by = Object.fromEntries(d.overflows.map(o => [o.uid, o]));
    for (const o of current.overflows) { const n = by[o.uid]; if (n) { o.status = n.status; o.status_since = n.status_since; o.last_end = n.last_end; } }
    current.feed = d.feed;
    const sy = $('#sheet').scrollTop, wy = window.scrollY;
    renderFacts(current);
    $('#sheet').scrollTop = sy; window.scrollTo(0, wy);
    if (map && map.getSource('ovf')) drawMap(current, false);
  }, 15000);
}
function drawMap(d, fit) {
  const s = d.site;
  map.getSource('river').setData(fc(d.lines.map(([i, l]) => ({type: 'Feature', properties: {i}, geometry: {type: 'LineString', coordinates: decode(l)}}))));
  map.getSource('site').setData(fc([{type: 'Feature', geometry: {type: 'Point', coordinates: [s.lon, s.lat]}}]));
  const circ = (showCircle || !s.on_network) && !(d.point && d.point.country && d.point.country !== 'England');
  map.getSource('circle').setData(fc(circ ? [{type: 'Feature', geometry: {type: 'LineString', coordinates: circlePoly(s.lon, s.lat, 5000)}}] : []));
  const shown = rowsShown(d);
  if (map.getLayer('sites')) map.setLayoutProperty('sites', 'visibility', 'none');
  map.getSource('ovf').setData(fc(shown.map(o => ({type: 'Feature', properties: {uid: o.uid, role: o.role === 'direct' ? 'upstream' : o.role, status: o.status ?? -9, hours: o.hours ?? 0},
    geometry: {type: 'Point', coordinates: [o.lon, o.lat]}}))));
  if (fit) {
    const b = new maplibregl.LngLatBounds([s.lon, s.lat], [s.lon, s.lat]);
    for (const o of d.overflows) if (o.role === 'upstream' || o.role === 'direct') b.extend([o.lon, o.lat]);
    if (circ) circlePoly(s.lon, s.lat, 5000).forEach(p => b.extend(p));
    if (b.getNorthEast().lng - b.getSouthWest().lng < 0.02) map.jumpTo({center: [s.lon, s.lat], zoom: 12.5});
    else map.fitBounds(b, {padding: {top: 50, bottom: 60, left: 40, right: 60}, maxZoom: 13, duration: 0});
  }
}
const rowsShown = d => d.overflows.filter(o => o.role === 'upstream' || o.role === 'direct' || o.listed || ((showCircle || !d.site.on_network) && o.in_circle));
/* the result as nodes and links: each overflow's (:Overflow)-[:SPILLS_INTO]->(:Reach), then the FLOWS_TO path down to the
   water, merged into one tree (from /api/paths: one shortestPath statement over the graph) */
function graphView(d, main, s) {
  const os = main.filter(o => o.role === 'upstream' && o.river_m != null).sort((a, b) => a.river_m - b.river_m), N = 12;
  if (!os.length) return '';
  const q = (d.point ? 'reach=' + d.point.reach : 'site=' + encodeURIComponent(s.id)) + '&uids=' + os.slice(0, N).map(o => o.uid).join(',');
  const my = req;
  fetch('/api/paths?' + q).then(r => r.ok ? r.json() : null).then(p => { if (my === req && p) drawTree(p, os, s, d); }).catch(e => console.error(e));
  return '<details class="gv" open><summary>The graph behind this page</summary><p class="small">How the water gets here, as nodes and links in the Relate graph: each overflow ' +
    '<code>-[:SPILLS_INTO]-></code> a river <code>(:Reach)</code>, then <code>-[:FLOWS_TO]-></code> reach by reach down to ' + (s.point ? 'this point' : 'the bathing water') +
    ' at the top. Each line is a run of reaches (×n: n reaches in a row). ' + (os.length > N ? 'The nearest ' + N + ' of the ' + os.length + ' that reach it by river. ' : '') + 'Spilling now in red.</p><div id="gvtree" class="tree muted small">Drawing the river paths…</div></details>';
}
function drawTree(p, os, s, d) {
  const el = $('#gvtree'); if (!el) return;
  const by = Object.fromEntries(os.map(o => [o.uid, o]));
  const root = {kids: new Map(), ovs: []};
  for (const x of p.paths) {
    let n = root;
    for (let k = x.path.length - 1; k >= 0; k--) { const r = x.path[k]; if (!n.kids.has(r.i)) n.kids.set(r.i, {r, kids: new Map(), ovs: []}); n = n.kids.get(r.i); }
    if (by[x.uid]) n.ovs.push(by[x.uid]);
  }
  const lab = r => r.name || (r.form === 'lake' ? 'lake' : 'unnamed stream');
  // a reach with no overflow and one reach above joins it: one line per run of river between overflows and junctions
  const seg = n => {
    const parts = []; let len = 0;
    for (;;) { const nm = lab(n.r), last = parts[parts.length - 1]; if (last && last.name === nm) last.n++; else parts.push({name: nm, n: 1}); len += n.r.len || 0; if (n.ovs.length || n.kids.size !== 1) break; n = [...n.kids.values()][0]; }
    // an unnamed braid between two runs of the same river is that river
    for (let k = 1; k < parts.length - 1; k++) if (parts[k].name === 'unnamed stream' && parts[k - 1].name === parts[k + 1].name) { parts[k - 1].n += parts[k].n + parts[k + 1].n; parts.splice(k, 2); k--; }
    const kids = [...n.kids.values()].map(seg);
    const near = Math.min(...n.ovs.map(o => o.river_m), ...kids.map(k => k.near));
    return {parts, len, ovs: n.ovs.sort((a, b) => a.river_m - b.river_m), kids: kids.sort((a, b) => a.near - b.near), near};
  };
  const li = g => '<li class="r"><span class="rn">' + g.parts.map(x => esc(x.name) + (x.n > 1 ? ' <span class="k">×' + x.n + '</span>' : '')).join(' ← ') + '</span> <span class="k">' + km(g.len) + '</span>' +
    (g.ovs.length + g.kids.length ? '<ul>' + g.ovs.map(o => '<li class="o' + (o.status === 1 ? ' sp' : '') + '"><span class="on">' + esc(o._n || o.site || o.uid) + '</span> <span class="k">' + esc(o.company || '') + ' · ' + km(o.river_m) + '</span></li>').join('') + g.kids.map(li).join('') + '</ul>' : '') + '</li>';
  const top = [...root.kids.values()].map(seg).sort((a, b) => a.near - b.near);
  el.className = 'tree';
  el.innerHTML = '<ul><li class="w"><span class="wn">' + esc(d.point ? 'This point on ' + (d.point.river || 'the river') : s.name) + '</span> <span class="k">' + (d.point ? ':Reach' : ':BathingWater') + '</span><ul>' + top.map(li).join('') + '</ul></li></ul>' +
    '<details><summary>The Cypher for these paths (' + p.ms + '\u00a0ms)</summary><pre>' + esc(p.cypher) + '</pre></details>';
}
function renderFacts(d) {
  const s = d.site, up = d.overflows.filter(o => o.role === 'upstream'), dir = d.overflows.filter(o => o.role === 'direct');
  const main = up.concat(dir), hours = main.reduce((a, o) => a + (o.hours || 0), 0);
  const now = main.filter(o => o.status === 1), off = main.filter(o => o.status === -1), nofeed = main.filter(o => o.status == null);
  const circ = d.overflows.filter(o => o.in_circle);
  const nc = circ.filter(o => o.role === 'not_connected').length, um = circ.filter(o => o.role === 'unmapped').length;
  const missed = up.filter(o => !o.in_circle).length;
  const capkm = d.cap / 1000, where0 = s.point ? 'this point' : 'here';
  const seen = {};
  for (const o of d.overflows) { const n = oname(o.site); seen[n] = (seen[n] || 0) + 1; o._n = seen[n] > 1 ? n + ' (' + seen[n] + ')' : n; }
  let h = '';
  if (!s.on_network) {
    h += s.point ? '' : '<p class="big">No mapped river flows into this bathing water.</p><p class="line muted">There is nothing to follow upstream.</p>';
  } else {
    const where = s.kind === 'lake' ? 'drain into this lake from up to ' + capkm + '\u00a0km upstream' : s.kind === 'coast' ? 'lie up rivers that reach the sea within 3\u00a0km of here (up to ' + capkm + '\u00a0km up them), or spill straight into the sea within 2\u00a0km' : s.kind === 'estuary' ? 'lie up to ' + capkm + '\u00a0km up the rivers into this estuary, or spill straight into it within 2\u00a0km' : (s.point ? 'drain to this point' : 'drain here') + ' from up to ' + capkm + '\u00a0km upstream';
    const eng = d.outside ? 'in England ' : '';
    h += main.length ? '<p class="big"><em>' + main.length + '</em> storm overflow' + (main.length === 1 ? ' ' : 's ') + eng + (main.length === 1 ? where.replace(/^drain/, 'drains').replace(/^lie/, 'lies').replace(/, or spill /, ', or spills ') : where) + '.</p>' : '<p class="big">No storm overflows ' + eng + where + '.</p>';
    h += '<p class="line">' + (main.length ? 'Together they spilled for <b>' + fmt(hours) + ' hours</b> in 2025.' : 'None recorded upstream in the 2025 returns.') + '</p>';
    const ums = circ.filter(o => o.role === 'unmapped' && o.status === 1).length;
    if (um) h += '<p class="small">Not counted: ' + um + ' more overflow' + (um === 1 ? '' : 's') + ' within 5\u00a0km ' + (um === 1 ? 'sits' : 'sit') + (um === 1 ? ' on a stream' : ' on streams') + ' the river map doesn\'t hold, so the map can\'t say whether ' + (um === 1 ? 'it drains' : 'they drain') + ' here' + (ums ? ' (<b>' + ums + ' spilling now</b>)' : '') + '.' + (s.kind === 'river' || s.kind === 'lake' ? ' Show the 5\u00a0km circle below to see ' + (um === 1 ? 'it' : 'them') + '.' : '') + '</p>';
    if (main.length) {
      const known = main.length - off.length - nofeed.length;
      const cell = (n, label, cls) => '<div class="' + (cls || '') + '"><b>' + n + '</b><span>' + label + '</span></div>';
      h += '<div class="stats">' + cell(now.length, 'spilling now', now.length ? 'now' : '') + cell(known - now.length, 'not spilling') +
        (off.length ? cell(off.length, 'monitor offline') : '') + (nofeed.length ? cell(nofeed.length, 'no live feed') : '') + '</div>' +
        '<p class="small">' + (off.length || nofeed.length ? 'Nobody can see whether the ones offline or without a feed are spilling. ' : '') + (nofeed.some(o => /Welsh Water/i.test(o.company || '')) ? 'Upstream reads the nine English water companies\' live feeds; Dŵr Cymru Welsh Water, which runs overflows on the English Wye and Dee, is not among them. ' : '') + (d.feed ? 'Water company feeds, checked ' + esc(ago(d.feed.at)) + '.' : '') + '</p>';
    }
    if (d.outside) h += '<p class="warn">' + fmt(d.outside.km) + '\u00a0km of the river above ' + where0 + ' is in ' + esc(d.outside.countries.join(' and ')) + '. The overflow data covers England only, so overflows there are not counted.</p>';
    const nb = s.point && d.point ? SITES.map(x => [x, metres(d.point.lat, d.point.lon, x.lat, x.lon)]).filter(x => x[1] < 5000).sort((p, q) => p[1] - q[1])[0] : null;
    if (nb) h += '<p class="note">The nearest bathing water is <a href="#/s/' + encodeURIComponent(nb[0].id) + '">' + esc(nb[0].name) + '</a>, ' + km(nb[1]) + ' away.</p>';
    if (d.point && d.point.alts && d.point.alts.length) h += '<p class="note">A bigger river is close to where you tapped: ' + d.point.alts.map(a => '<a href="' + ptHash(a.lat, a.lon) + '">' + esc(a.name || 'unnamed river') + '</a> (' + fmt(a.snap_m) + '\u00a0m)').join(', ') + '. Tap it if that is where you swim.</p>';
    if (s.kind === 'coast' || s.kind === 'estuary' || (d.point && d.point.form === 'tidalRiver')) h += '<p class="note">Tides move water both ways here, so read this as what reaches this water from upstream, not a verdict on the water itself.</p>';
    if (d.broken && d.broken.length) h += '<p class="warn">The water company links <b>' + d.broken.length + '</b> overflow' + (d.broken.length === 1 ? '' : 's') + ' to this bathing water that the river map does not connect to it (listed at the end). Either the map has a gap here or the company\'s list is wrong, so check ' + (d.broken.length === 1 ? 'it' : 'them') + ' too.</p>';
    h += '<div class="seg" role="group" aria-label="How far upstream">' + [10000, 25000, 50000].map(c => '<button type="button" data-cap="' + c + '" aria-pressed="' + (c === d.cap) + '">' + c / 1000 + '\u00a0km</button>').join('') + '</div><div class="small">How far up the river to look</div>';
  }
  const A = d.overflows.filter(o => o.role === 'upstream' || o.role === 'direct' || ((showCircle || !s.on_network) && o.in_circle && o.role !== 'upstream_far' && !o.listed));
  const B = s.on_network ? d.overflows.filter(o => o.role === 'upstream_far' && (o.listed || showCircle)) : [];
  const C = d.overflows.filter(o => o.listed && o.role !== 'upstream' && o.role !== 'direct' && o.role !== 'upstream_far');
  if (A.length || !s.on_network) h += !s.on_network ? (A.length ? '<div class="key"><span><i class="k-no"></i>Overflow within 5\u00a0km</span>' + (A.some(o => o.status === 1) ? '<span><i class="k-up"></i>Spilling now</span>' : '') + '<span><i class="k-ring"></i>5\u00a0km around the point, not along a river</span></div>' : '') : '<div class="key"><span><i class="k-river"></i>River upstream</span><span><i class="k-up"></i>Draining here, spilling now</span><span><i class="k-dr"></i>Draining here, not spilling; sized by 2025 hours</span>' + (showCircle ? '<span><i class="k-no"></i>In the circle, not draining here</span>' + (A.some(o => o.status === 1 && o.role !== 'upstream' && o.role !== 'direct') ? '<span><i class="k-nosp"></i>In the circle, not draining here, spilling now</span>' : '') : '') + (B.length && !showCircle ? '<span><i class="k-no"></i>Further up the river than ' + capkm + '\u00a0km</span>' : '') + '</div>';
  if (s.on_network && (s.kind === 'river' || s.kind === 'lake')) {
    h += '<div class="circle"><p>A 5\u00a0km circle, the simple way to ask “what\'s near my swim spot”, would flag <b>' + circ.length + '</b> overflow' + (circ.length === 1 ? '' : 's') + ' here. ' +
      (nc ? '<b>' + nc + '</b> ' + (nc === 1 ? 'sits downstream or on a river that can\'t' : 'sit downstream or on rivers that can\'t') + ' flow here' + (um ? ' and ' + um + ' on streams the river map doesn\'t hold' : '') + '. ' : um ? um + (um === 1 ? ' sits on a stream' : ' sit on streams') + ' the river map doesn\'t hold. ' : '') +
      (missed ? 'It misses <b>' + missed + '</b> upstream ' + (missed === 1 ? 'one that does.' : 'ones that do.') : 'It misses none of the upstream ones at this distance.') + '</p>' +
      '<button class="toggle" type="button" id="tc" aria-pressed="' + showCircle + '">' + (showCircle ? 'Hide the circle' : 'Show the circle on the map') + '</button></div>';
  }
  const tag = o => o.role === 'direct' ? 'straight into the water' : o.role === 'not_connected' ? (o.in_circle ? 'in circle · ' : '') + 'can\'t flow here on the map' : o.role === 'unmapped' ? (o.in_circle ? 'in circle · ' : '') + 'unmapped stream' : o.role === 'other' && o.in_circle ? 'in circle' : '';
  const LIM = 8;
  const tbl = (cap, rows, dist, head, key) => {
    const more = rows.length > LIM + 2 && !d['_all' + key];
    const shown = more ? rows.slice(0, LIM) : rows;
    return '<table><caption>' + cap + '</caption><thead><tr><th scope="col">Overflow</th><th scope="col">' + head + '</th><th scope="col">2025</th><th scope="col">Now</th></tr></thead><tbody>' +
      shown.map(o => '<tr data-uid="' + esc(o.uid) + '" class="' + (o.status === 1 ? 'spill' : '') + '"><td>' + (o.status === 1 ? '<span class="dot" aria-hidden="true"></span>' : '') + esc(o._n) +
        '<span class="s">' + esc(o.company || '') + into(o.receiving) + (tag(o) ? ' · ' + tag(o) : '') + '</span></td>' +
        '<td class="num">' + dist(o) + '</td><td class="num">' + (o.hours == null ? '–' : fmt(o.hours) + '\u00a0h') + '</td><td>' + liveText(o) + (o.status === 1 ? '<span class="s">' + since(o.status_since) + (o.status_since && Date.now() - o.status_since > 14 * 864e5 ? '; the feed has not changed in ' + Math.round((Date.now() - o.status_since) / 864e5) + ' days, so it may be stale' : '') + '</span>' : '') + '</td></tr>').join('') +
      '</tbody></table>' + (more ? '<button class="toggle more" type="button" data-more="' + key + '">Show all ' + rows.length + '</button>' : '');
  };
  if (A.length) h += tbl(!s.on_network ? 'Within 5\u00a0km' : showCircle && A.some(o => o.role !== 'upstream' && o.role !== 'direct') ? 'Draining here, then the rest of the circle' : 'Draining here, nearest first', A,
    o => o.river_m != null ? km(o.river_m) : o.circle_m != null ? km(o.circle_m) : '', s.on_network ? (s.kind === 'lake' ? 'To lake' : 'By river') : 'Away', 'A');
  if (B.length) h += tbl('Further up the river than ' + capkm + '\u00a0km', B, o => km(o.far_m), 'By river', 'B');
  const here = s.lat != null ? [s.lat, s.lon] : d.point ? [d.point.lat, d.point.lon] : null;
  if (C.length) h += tbl('Listed by the water company, not connected on the river map', C, o => o.circle_m != null ? km(o.circle_m) : here && o.lat != null ? km(metres(here[0], here[1], o.lat, o.lon)) : '', 'Straight line', 'C');
  $('#facts').innerHTML = h;
  const w = d.walk;
  $('#foot').innerHTML = (s.on_network ? graphView(d, main, s) : '') + (w && w.reaches ? '<details><summary>The Cypher behind this page</summary><p class="small">Everything on this page comes from one embedded <a href="https://relatedb.ai" rel="noopener">Relate</a> graph of England\'s rivers: every stretch of river is a node, and FLOWS_TO links follow the water. The walk upstream is one Cypher statement; with the lookups around it, this page took ' + w.statements + (w.statements === 1 ? ' statement and ' : ' statements and ') + w.ms + '\u00a0ms, over ' + fmt(w.reaches) + ' river reaches:</p><pre>' + esc(w.cypher) + '</pre>' +
      '<p class="small">MAIN is a spanning tree of the river network: each reach\'s link on its longest route to the sea. On a tree the path pattern has exactly one path to each reach above, so it stays small; it then takes in the side channels (SIDE links) it passes, walks the tree above each once, and repeats that four times, keeping every reach once. The same pattern over all the FLOWS_TO links enumerates every path through a braided river and ran out of memory on the Thames. Live status is written into the same graph every 10 minutes' + (d.feed ? ' (last: ' + esc(clock(d.feed.at)) + ', ' + d.feed.sources + ' of 9 company feeds)' : '') + '.</p></details>' : '') +
    '<p class="src">Rivers: OS Open Rivers, contains OS data © Crown copyright and database right. Spill hours: Environment Agency storm overflow returns for 2025. Live status: the water companies\' storm overflow feeds. Bathing waters and classifications: Environment Agency. <a href="#/how">Method and limits</a>.</p>';
  $('#facts').querySelectorAll('.seg button').forEach(b => b.onclick = () => { if (+b.dataset.cap === cap) return; $('#facts').querySelectorAll('.seg button').forEach(x => x.disabled = true); location.replace(d.P.hash + (+b.dataset.cap === 25000 ? '' : '/' + b.dataset.cap / 1000)); });
  $('#facts').querySelectorAll('button[data-more]').forEach(b => b.onclick = () => { d['_all' + b.dataset.more] = true; renderFacts(d); });
  const tc = $('#tc'); if (tc) tc.onclick = () => { showCircle = !showCircle; renderFacts(d); if (map && map.getSource('ovf')) drawMap(d, true); if (innerWidth < 980) $('#map').scrollIntoView({behavior: 'smooth', block: 'start'}); };
  $('#facts').querySelectorAll('tr[data-uid]').forEach(tr => tr.onclick = () => focusRow(tr.dataset.uid, false));
}
function focusRow(uid, fromMap) {
  const o = current && current.overflows.find(x => x.uid === uid); if (!o) return;
  document.querySelectorAll('tr.on').forEach(t => t.classList.remove('on'));
  const tr = document.querySelector('tr[data-uid="' + CSS.escape(uid) + '"]');
  if (tr) { tr.classList.add('on'); if (fromMap) tr.scrollIntoView({block: 'nearest', behavior: 'smooth'}); }
  if (!map) return;
  if (popup) popup.remove();
  popup = new maplibregl.Popup({closeButton: true, offset: 10, maxWidth: '280px'}).setLngLat([o.lon, o.lat]).setHTML(
    '<b>' + esc(o._n || oname(o.site)) + '</b>' + esc(o.company || '') + (o.receiving && !JUNK.test(o.receiving) ? '<br>Into ' + esc(rname(o.receiving)) : '') +
    '<br>2025: ' + (o.hours == null ? 'no data' : fmt(o.hours) + ' hours' + (o.spills != null ? ', ' + fmt(o.spills) + ' spills' : '')) +
    '<br>Now: ' + liveText(o) + (o.status === 1 ? ' ' + since(o.status_since) : '') +
    (o.river_m != null ? '<br>' + km(o.river_m) + ' upstream by river' : o.far_m != null ? '<br>' + km(o.far_m) + ' upstream by river' : '')).addTo(map);
  if (!fromMap) map.easeTo({center: [o.lon, o.lat], duration: 400});
}

/* ---------- how ---------- */
function renderHow() {
  if (!NUM) { $('#howbody').innerHTML = '<p class="muted">Loading…</p>'; numP.then(renderHow); return; }
  const x = NUM.distinct, b = NUM.baselines, c = NUM.company_listed_check;
  const when = new Date(NUM.measured_at).toLocaleDateString('en-GB', {day: 'numeric', month: 'long', year: 'numeric'});
  $('#howbody').innerHTML =
    '<p>Upstream loads England\'s river network into a <a href="https://relatedb.ai" rel="noopener">Relate</a> graph, a single-file database embedded in the server. ' +
    'Every stretch of river from OS Open Rivers is a node, joined by FLOWS_TO links that follow the water. Each storm overflow from the Environment Agency\'s 2025 returns is attached to the river it spills into, and each bathing water to the river it is sampled on.</p>' +
    '<p>Rivers split and rejoin, so following every link from a swim spot means following millions of paths. The build gives the graph a spanning tree instead: each stretch\'s MAIN link is the one on its longest route to the sea, and the rest are SIDE links. On a tree there is one path to every stretch upstream, so the walk is one Cypher statement: a path pattern over MAIN, then the same pattern from each side channel it passes, each stretch kept once. Checked against an exact walk over every link, from every bathing water on the river map and 600 random stretches, it finds exactly the same stretches at 25 and at 50\u00a0km, in about 7\u00a0ms on average at 25\u00a0km and 8.5\u00a0ms at 50\u00a0km.</p>' +
    '<p>The same file holds live state: every 10 minutes the server writes the water companies\' feed changes into it. The question box\'s agent queries it and stores each answer in it.</p>' +
    '<h3>The measurement</h3><p>For the ' + NUM.sites + ' of England\'s ' + (NUM.inland_sites || NUM.sites) + ' river and lake bathing waters that are on the river map, Upstream compares a 5\u00a0km circle around each site with the river graph. Their circles flag <b>' + fmt(x.circle_overflows) + '</b> different overflows. <b>' + fmt(x.circle_cannot_reach) + ' (' + x.circle_cannot_reach_pct + '%)</b> sit downstream or on another river and can\'t reach any of the swim spots they are near; ' + fmt(x.circle_unmapped) + ' are on streams the river map doesn\'t hold. Following the river finds <b>' + fmt(x.graph_upstream) + '</b> overflows' + (x.graph_upstream === x.circle_cannot_reach ? ' (a different set)' : '') + ' that drain into these swim spots within ' + NUM.upstream_cap_m / 1000 + '\u00a0km, which spilled for ' + fmt(x.graph_upstream_hours_2025) + ' hours in 2025.</p>' +
    '<p>Per site (an overflow near two swim spots counts twice), at three circle sizes:</p>' +
    '<div class="tw"><table><thead><tr><th scope="col">Circle</th><th scope="col">Flags</th><th scope="col">Can\'t reach</th><th scope="col">Unmapped</th><th scope="col">Missed</th><th scope="col">Missed hours</th></tr></thead><tbody>' +
    Object.entries(b).map(([r, v]) => '<tr><td>' + r / 1000 + '\u00a0km</td><td>' + fmt(v.circle) + '</td><td>' + fmt(v.not_connected) + '</td><td>' + fmt(v.unmapped) + '</td><td>' + fmt(v.missed) + '</td><td>' + fmt(v.missed_hours) + '</td></tr>').join('') +
    '</tbody></table></div><p class="small">“Missed”: overflows within ' + NUM.upstream_cap_m / 1000 + '\u00a0km up the river that the circle leaves out, and their 2025 spill hours. An overflow on the same stretch of river as the site counts only if it is above the sampling point. Measured on ' + esc(when) + ' by scripts/measure.py.</p>' +
    '<h3>A check against the water companies</h3><p>In their 2025 returns, companies list some overflows as linked to a bathing water. For these sites they list ' + c.listed + '. The river graph places ' + c.upstream + ' of them upstream of the site (' + (c.upstream_within_cap ?? '') + ' within ' + NUM.upstream_cap_m / 1000 + '\u00a0km, the rest further up). ' + c.downstream_or_other_river + ' sit downstream or on another river, and ' + c.not_on_mapped_rivers_or_far + ' are on streams the river map doesn\'t hold. Where a company lists an overflow the map can\'t connect, the page says so.</p>' +
    '<h3>Limits</h3><ul><li>The overflow data is England\'s: Environment Agency returns and the English companies\' feeds. Where a river runs through Wales or Scotland upstream (the Wye, the Dee, the Severn, the Tweed), the page says how much of it is outside England, and overflows there are not counted.</li>' +
    '<li>An overflow is attached to a river only if it lies within 250\u00a0m of one (10,037 of 14,302). Overflows on small unmapped streams can\'t be traced and are shown as such.</li>' +
    '<li>OS Open Rivers has breaks. Before building the graph, links drawn against the flow are reversed when that makes them reach the sea, dead ends are joined to the river they stop short of, and side channels that leave a river are joined back to it. A stretch the repairs can\'t route to the sea is still walked upstream, but may miss water arriving from a break.</li>' +
    '<li>A lake site counts the whole lake and everything that flows into it, because a lake mixes.</li>' +
    '<li>Distance along the river is a proxy for impact. Dilution, rainfall and travel time are not modelled, and this is not a water test.</li>' +
    '<li>Coast and estuaries are tidal: water moves both ways, so those pages list what drains in nearby rather than what is upstream.</li>' +
    '<li>Live status comes from each company\'s public feed and is as current as they are. Monitors that report offline and overflows with no feed are counted separately, not as not spilling.</li>' +
    '<li>The question box uses a language model through a spending-capped relay. Answers about 2025 data are stored and reused; answers about live status are reused only until the feeds are next read. When the cap is reached it answers from stored questions. This demo runs on a machine that sleeps when idle and starts again from the published graph, so questions asked since it last woke are kept until it sleeps.</li></ul>' +
    '<h3>Sources</h3><ul><li>OS Open Rivers, Ordnance Survey, Open Government Licence. Contains OS data © Crown copyright and database right.</li>' +
    '<li>Event Duration Monitoring annual returns 2025, Environment Agency, Open Government Licence.</li><li>Storm overflow activity feeds of nine English water companies (via the National Storm Overflow Hub).</li>' +
    '<li>Bathing water designations and classifications, Environment Agency.</li><li>Country boundaries, Office for National Statistics, Open Government Licence.</li><li>Place and postcode search: postcodes.io (Ordnance Survey and ONS open data).</li></ul>' +
    '<p class="small">Built by Touko Ursin with AI agents (Claude). Source: <a href="https://github.com/ToukoUrsin/upstream" rel="noopener">github.com/ToukoUrsin/upstream</a>.</p>';
}

/* ---------- routing ---------- */
function show(which) {
  document.body.classList.toggle('reading', which === 'how'); document.body.dataset.view = which;
  $('#how').hidden = which !== 'how'; $('#home').hidden = which !== 'home'; $('#site').hidden = which !== 'site';
}
function route() {
  const h = location.hash;
  const m = h.match(/^#\/s\/([^/]+)(?:\/(10|25|50))?$/);
  const p = h.match(/^#\/p\/(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)(?:\/(10|25|50))?$/);
  if (m || p) {
    if (pin) setPin(null);
    cap = (m ? m[2] : p[3]) ? +(m ? m[2] : p[3]) * 1000 : 25000;
    show('site'); $('#sheet').scrollTop = 0; window.scrollTo(0, 0);
    if (map) setTimeout(() => map.resize(), 0);
    if (m) openPlace('s', decodeURIComponent(m[1])); else openPlace('p', [+p[1], +p[2]]);
  } else if (/^#\/[sp]\//.test(h)) {
    show('site'); view = 'site'; req++; current = null; clearOverlay();
    $('#h-site').textContent = 'Not found'; $('#meta').textContent = ''; $('#ask-site').innerHTML = $('#foot').innerHTML = '';
    $('#facts').innerHTML = '<p>This link doesn\'t point to a bathing water or a place on the map. <a href="#/">See all swim spots</a>.</p>';
  } else if (/^#\/at\//.test(h)) {
    const a = h.match(/^#\/at\/(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)\/([^/]*)(\/pin)?$/);
    show('home'); req++; current = null; cap = 25000;
    if (a) showAt(a.slice(1, 5).map(Number), decodeURIComponent(a[5]), !!a[6]); else location.hash = '#/';
  } else if (h === '#/how') { show('how'); view = 'how'; document.title = 'How this was measured · Upstream'; renderHow(); window.scrollTo(0, 0); }
  else {
    show('home'); view = 'home'; req++; current = null; cap = 25000;
    document.title = 'Upstream: what drains into your swim spot';
    $('#hint').textContent = 'Or tap any river on the map.'; $('#hint').hidden = !!$('#q').value;
    ensureMap().then(() => { map.resize(); clearOverlay(); setPin(null); if (map.getLayer('sites')) map.setLayoutProperty('sites', 'visibility', 'visible'); }).catch(() => { $('#map').innerHTML = '<p class="note">The map could not load. Search below instead.</p>'; });
    if (Date.now() - nowAt > 5 * 60e3) loadNow();
  }
}
window.addEventListener('hashchange', route);
sitesP.then(() => { renderList(); renderNow(); drawSites(); }).catch(() => { $('#list').innerHTML = '<p class="empty">The list of bathing waters didn\'t load. Reload the page to try again.</p>'; });
numP.then(renderProof);
askBox($('#ask-home'), 'home', {}, 'home');
route();
