'use strict';
const $ = s => document.querySelector(s);
const fmt = n => n == null ? '–' : Math.round(n).toLocaleString('en-GB');
const km = m => m == null ? '' : (Math.round(m / 100) / 10).toLocaleString('en-GB') + ' km';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const KIND = {river: 'River', lake: 'Lake', estuary: 'Estuary', coast: 'Coast'};
const KINDS = {river: 'Rivers', lake: 'Lakes', estuary: 'Estuaries', coast: 'Coast'};
const JUNK = /^\s*(not applicable|n\/?a|unknown|none|tbc|-|\?)\s*$/i;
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
const into = r => r && !JUNK.test(r) ? ' · into ' + esc(titleCase(r)) : '';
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
function liveText(o) { return o.status === 1 ? 'spilling' : o.status === 0 ? 'no' : o.status === -1 ? 'monitor offline' : 'no feed'; }
function norm(s) { return s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ' '); }

/* ---------- home ---------- */
function renderNow() {
  if (!NOW) return;
  const sp = NOW.sites.filter(s => s.spilling > 0);
  const f = NOW.feed;
  $('#nowline').innerHTML = (sp.length
    ? '<span class="dot" aria-hidden="true"></span><b>' + sp.length + '</b> of England\'s ' + (SITES.length || 'bathing') + ' bathing waters have a storm overflow spilling into the water that reaches them right now (red on the map).'
    : 'No storm overflow is spilling into the water that reaches any bathing water right now.') +
    ' <span class="small">Upstream within 25 km of river, or straight into the same sea, estuary or lake within 2 km.</span>' +
    (f ? ' <span class="small">Water company feeds, checked ' + esc(ago(f.at)) + '.</span>' : '');
}
function renderProof() {
  if (!NUM) return;
  const h = NUM.headline;
  $('#proof').innerHTML = 'The usual way to ask what\'s near a swim spot is a circle. Around England\'s ' + NUM.sites + ' river and lake bathing waters, a 5&nbsp;km circle flags <b>' + fmt(h.circle_overflows) +
    '</b> storm overflows, and <b>' + fmt(h.circle_not_connected) + ' (' + h.circle_not_connected_pct + '%)</b> of them sit downstream or on another river: their sewage can\'t reach the swim spot. Following the river instead finds <b>' + fmt(h.graph_upstream) +
    '</b> that can, within ' + NUM.upstream_cap_m / 1000 + ' km of river; they spilled for <b>' + fmt(h.graph_upstream_hours_2025) + ' hours</b> in 2025.';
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
  if (t.length < 3) { PLACES = []; return; }
  let out = [];
  try {
    const m = t.match(PC);
    if (m && m[2]) { const r = await (await fetch('https://api.postcodes.io/postcodes/' + encodeURIComponent(t))).json(); if (r.result) out = [{name: r.result.postcode, area: r.result.admin_district, lat: r.result.latitude, lon: r.result.longitude}]; }
    else if (m) { const r = await (await fetch('https://api.postcodes.io/outcodes/' + encodeURIComponent(t))).json(); if (r.result) out = [{name: r.result.outcode, area: (r.result.admin_district || []).slice(0, 2).join(', '), lat: r.result.latitude, lon: r.result.longitude}]; }
    else {
      const r = await (await fetch('https://api.postcodes.io/places?limit=40&q=' + encodeURIComponent(t))).json();
      const rank = {City: 0, Town: 1, 'Suburban Area': 2, Village: 3, Hamlet: 4}, lt = t.toLowerCase();
      out = (r.result || []).filter(p => p.country === 'England')
        .sort((a, b) => (rank[a.local_type] ?? 5) - (rank[b.local_type] ?? 5) || (a.name_1.toLowerCase() === lt ? 0 : 1) - (b.name_1.toLowerCase() === lt ? 0 : 1))
        .slice(0, 6).map(p => ({name: p.name_1, area: p.district_borough || p.county_unitary || p.region, lat: p.latitude, lon: p.longitude}));
    }
  } catch (e) { out = []; }
  if (my === placeReq) PLACES = out;
}
const ptHash = (lat, lon) => '#/p/' + lat.toFixed(5) + ',' + lon.toFixed(5);
function renderResults() {
  const q = $('#q').value.trim();
  if (!q) { $('#results').innerHTML = ''; $('#list').hidden = false; return; }
  $('#list').hidden = true;
  const hits = siteHits(q).slice(0, 12);
  let h = '';
  if (hits.length) h += '<h3>Bathing waters</h3><ul>' + hits.map(s => '<li><a href="#/s/' + encodeURIComponent(s.id) + '"><span class="n">' + esc(s.name) + '</span><span class="d">' + esc(s.district || '') + '</span></a></li>').join('') + '</ul>';
  if (PLACES.length) h += '<h3>Places</h3><ul>' + PLACES.map(p => '<li><a href="' + ptHash(p.lat, p.lon) + '" data-place="1"><span class="n">' + esc(p.name) + '</span><span class="d">' + esc(p.area || '') + '</span></a></li>').join('') + '</ul>';
  if (!h) h = '<p class="empty">Nothing matches “' + esc(q) + '” yet. Try a bathing water, river, town or postcode, or tap a river on the map.</p>';
  $('#results').innerHTML = h;
  $('#results').querySelectorAll('a[data-place]').forEach(a => a.onclick = e => { e.preventDefault(); const [lat, lon] = a.getAttribute('href').slice(4).split(',').map(Number); goPlace(lat, lon); });
}
function goPlace(lat, lon) {
  // a place is a map view: show it and let the swimmer tap their stretch of river
  view = 'home';
  ensureMap().then(() => map.flyTo({center: [lon, lat], zoom: 13, duration: 600}));
  $('#hint').innerHTML = '<b>Now tap the river where you swim.</b>';
  $('#map').scrollIntoView({block: 'start', behavior: 'smooth'});
}
function renderList() {
  let html = '';
  for (const k of ['river', 'lake', 'estuary', 'coast']) {
    const g = SITES.filter(s => s.kind === k); if (!g.length) continue;
    html += '<h3>' + KINDS[k] + ' <span class="muted">' + g.length + '</span></h3><ul>' +
      g.map(s => '<li><a href="#/s/' + encodeURIComponent(s.id) + '"><span class="n">' + esc(s.name) + '</span><span class="d">' + esc(s.district || '') + '</span></a></li>').join('') + '</ul>';
  }
  $('#list').innerHTML = '<h3 class="all">All bathing waters</h3>' + html;
}
$('#q').addEventListener('input', () => { renderResults(); clearTimeout(placeT); placeT = setTimeout(() => places($('#q').value).then(renderResults), 250); });
$('#q').addEventListener('keydown', e => { if (e.key !== 'Enter') return; e.preventDefault(); const a = $('#results a'); if (a) a.click(); });

/* ---------- question box ---------- */
const ASKS = {
  home: ['Which swim spots have an overflow spilling upstream right now?', 'Which water company had the most spill hours upstream of bathing waters in 2025?', 'What drains into Windermere?'],
  site: ['Is anything spilling upstream right now?', 'Which overflow upstream spilled the most in 2025?', 'Who runs the overflows upstream?'],
};
const ANS = {};
function askBox(el, kind, ctx, key) {
  el.innerHTML = '<div class="ask"><h3>' + (kind === 'home' ? 'Ask the river graph' : 'Ask about this water') + '</h3>' +
    '<p class="small">An AI agent answers by querying the same graph, and every answer is stored in it.</p>' +
    '<form><label class="sr" for="aq-' + kind + '">Your question</label><input id="aq-' + kind + '" maxlength="300" autocomplete="off" placeholder="' + esc(ASKS[kind][0]) + '"><button type="submit">Ask</button></form>' +
    '<div class="chips">' + ASKS[kind].map(q => '<button type="button">' + esc(q) + '</button>').join('') + '</div><div class="out" aria-live="polite"></div></div>';
  const inp = el.querySelector('input'), btn = el.querySelector('button[type=submit]'), out = el.querySelector('.out');
  let busy = false;
  if (ANS[key]) out.innerHTML = ANS[key];
  const go = async q => {
    q = q.trim(); if (busy || q.length < 3) return;
    busy = true; btn.disabled = true; inp.value = q;
    out.innerHTML = '<div class="answer"><p class="muted">Querying the graph…</p></div>';
    let d, code;
    try { const r = await fetch('/api/ask', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({q}, ctx))}); code = r.status; d = await r.json(); }
    catch (e) { d = {error: 'Couldn\'t reach the server. Try again.'}; }
    busy = false; btn.disabled = false;
    if (d.error) { out.innerHTML = '<div class="answer"><p>' + esc(d.error) + '</p></div>'; return; }
    const src = d.source === 'model' ? 'Answered just now by ' + esc(d.model) + ', using the tools below on the graph.' :
      d.source === 'memory' ? 'Asked here ' + esc(ago(d.at)) + '; this answer came back from the graph\'s memory without calling the model.' :
      'The model is unavailable right now, so this is the last answer the graph stored for this question (' + esc(clock(d.at)) + ').';
    const steps = (d.steps || []).map(s => '<li><b>' + esc(s.tool) + '</b> ' + (s.tool === 'read_cypher' ? '<pre>' + esc(s.args.statement) + '</pre>' : '<code>' + esc(JSON.stringify(s.args)) + '</code>') +
      ' <span class="small">' + s.ms + ' ms' + (s.rows != null ? ' · ' + s.rows + ' rows' : '') + (s.error ? ' · refused: ' + esc(s.error) : '') + '</span></li>').join('');
    out.innerHTML = ANS[key] = '<div class="answer">' + esc(d.answer.replace(/\*\*?([^*]+)\*\*?/g, '$1')).split(/\n+/).map(p => '<p>' + p + '</p>').join('') + '<p class="small">' + src + '</p>' +
      (steps ? '<details><summary>How the agent found this (' + d.steps.length + ' tool call' + (d.steps.length === 1 ? '' : 's') + ')</summary><ol>' + steps + '</ol></details>' : '') + '</div>';
  };
  el.querySelector('form').onsubmit = e => { e.preventDefault(); go(inp.value || inp.placeholder); };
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
    map.addControl(new maplibregl.NavigationControl({showCompass: false}), 'top-right');
    map.on('load', () => {
      const set = (id, p, v) => { if (map.getLayer(id)) map.setPaintProperty(id, p, v); };
      set('background', 'background-color', PAL.linen); set('water', 'fill-color', PAL.water); set('waterway', 'line-color', '#A9BFCB');
      set('park', 'fill-color', '#EAE5D6'); set('landcover_wood', 'fill-color', '#E8E3D3'); set('landuse_residential', 'fill-color', '#EEE8DA'); set('building', 'fill-color', '#E6DECD');
      for (const l of map.getStyle().layers) {
        if (l.type === 'symbol' && l.paint && 'text-color' in (l.paint || {})) map.setPaintProperty(l.id, 'text-color', '#5E5342');
        if (/highway|road/.test(l.id) && l.type === 'line') map.setPaintProperty(l.id, 'line-color', /casing/.test(l.id) ? '#E2D9C6' : '#FBF8F1');
      }
      for (const s of ['river', 'circle', 'ovf', 'site', 'sites']) map.addSource(s, {type: 'geojson', data: fc([])});
      map.addLayer({id: 'river', type: 'line', source: 'river', layout: {'line-cap': 'round', 'line-join': 'round'},
        paint: {'line-color': PAL.prussian, 'line-width': ['interpolate', ['linear'], ['zoom'], 7, 1.6, 11, 3, 14, 5], 'line-opacity': .9}});
      map.addLayer({id: 'circle', type: 'line', source: 'circle', paint: {'line-color': PAL.sepia, 'line-width': 1.25, 'line-dasharray': [3, 3]}});
      map.addLayer({id: 'sites', type: 'circle', source: 'sites', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, ['case', ['>', ['get', 'spilling'], 0], 4.5, 3], 10, ['case', ['>', ['get', 'spilling'], 0], 8, 6]],
        'circle-color': ['case', ['>', ['get', 'spilling'], 0], PAL.carmine, PAL.paper], 'circle-stroke-color': ['case', ['>', ['get', 'spilling'], 0], PAL.paper, PAL.prussian], 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'ovf-other', type: 'circle', source: 'ovf', filter: ['!=', ['get', 'role'], 'upstream'],
        paint: {'circle-radius': 4.5, 'circle-color': PAL.linen, 'circle-stroke-color': PAL.sepia, 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'ovf-pulse', type: 'circle', source: 'ovf', filter: ['all', ['==', ['get', 'role'], 'upstream'], ['==', ['get', 'status'], 1]],
        paint: {'circle-radius': 10, 'circle-color': PAL.carmine, 'circle-opacity': .25, 'circle-stroke-width': 0}});
      map.addLayer({id: 'ovf-up', type: 'circle', source: 'ovf', filter: ['==', ['get', 'role'], 'upstream'],
        paint: {'circle-radius': ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'hours'], 0]], 0, 4, 10, 6, 40, 11],
                'circle-color': PAL.carmine, 'circle-stroke-color': PAL.paper, 'circle-stroke-width': 1.5}});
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
    if (!s) { $('#h-site').textContent = 'Not found'; $('#meta').textContent = ''; $('#facts').innerHTML = '<p>No bathing water with this id. <a href="#/">See all swim spots</a>.</p>'; $('#ask-site').innerHTML = $('#foot').innerHTML = ''; return; }
    $('#h-site').textContent = s.name;
    $('#meta').textContent = [s.river && s.river.trim() ? s.river : KIND[s.kind], s.district, s.cls ? 'rated ' + s.cls + (s.cls_year ? ' by the EA in ' + s.cls_year : ' by the EA') : 'not yet rated by the EA'].filter(Boolean).join(' · ');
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
    $('#facts').innerHTML = '<p>Couldn\'t trace this river: ' + esc(e.message) + '.</p><button class="retry" type="button" id="retry">Try again</button>';
    $('#retry').onclick = () => openPlace(kind, arg);
    return;
  }
  if (my !== req) return;
  d.P = P;
  if (d.point) {
    const p = d.point;
    d.site = {kind: 'river', lon: p.lon, lat: p.lat, on_network: !!p.river || p.river === '', point: true};
    if (p.river == null) d.site.on_network = false;
    $('#h-site').textContent = p.river == null ? 'No river here' : p.river ? p.river : 'An unnamed stream';
    $('#meta').textContent = p.river == null ? 'No mapped river within 600 m of the point you chose' : 'The point you chose, ' + fmt(p.snap_m) + ' m from the ' + (p.form === 'lake' ? 'lake' : 'river') + ' line';
  }
  current = d;
  renderFacts(d);
  try { await mp; } catch (e) { $('#map').innerHTML = '<p class="note">The map could not load. The list below is complete.</p>'; return; }
  if (my !== req) return;
  drawMap(d, true);
}
function drawMap(d, fit) {
  const s = d.site;
  map.getSource('river').setData(fc(d.lines.map(([i, l]) => ({type: 'Feature', properties: {i}, geometry: {type: 'LineString', coordinates: decode(l)}}))));
  map.getSource('site').setData(fc([{type: 'Feature', geometry: {type: 'Point', coordinates: [s.lon, s.lat]}}]));
  const circ = showCircle || !s.on_network;
  map.getSource('circle').setData(fc(circ ? [{type: 'Feature', geometry: {type: 'LineString', coordinates: circlePoly(s.lon, s.lat, 5000)}}] : []));
  const shown = rowsShown(d);
  map.getSource('ovf').setData(fc(shown.map(o => ({type: 'Feature', properties: {uid: o.uid, role: o.role === 'direct' ? 'upstream' : o.role, status: o.status, hours: o.hours},
    geometry: {type: 'Point', coordinates: [o.lon, o.lat]}}))));
  if (fit) {
    const b = new maplibregl.LngLatBounds([s.lon, s.lat], [s.lon, s.lat]);
    for (const o of d.overflows) if (o.role === 'upstream' || o.role === 'direct') b.extend([o.lon, o.lat]);
    if (circ) circlePoly(s.lon, s.lat, 5000).forEach(p => b.extend(p));
    if (b.getNorthEast().lng - b.getSouthWest().lng < 0.02) map.jumpTo({center: [s.lon, s.lat], zoom: 12.5});
    else map.fitBounds(b, {padding: {top: 40, bottom: 30, left: 30, right: 50}, maxZoom: 13, duration: 0});
  }
}
const rowsShown = d => d.overflows.filter(o => o.role === 'upstream' || o.role === 'direct' || o.listed || ((showCircle || !d.site.on_network) && o.in_circle));
function renderFacts(d) {
  const s = d.site, up = d.overflows.filter(o => o.role === 'upstream'), dir = d.overflows.filter(o => o.role === 'direct');
  const main = up.concat(dir), hours = main.reduce((a, o) => a + (o.hours || 0), 0);
  const now = main.filter(o => o.status === 1), off = main.filter(o => o.status === -1), nofeed = main.filter(o => o.status == null);
  const circ = d.overflows.filter(o => o.in_circle);
  const nc = circ.filter(o => o.role === 'not_connected').length, um = circ.filter(o => o.role === 'unmapped').length;
  const missed = up.filter(o => !o.in_circle).length;
  const capkm = d.cap / 1000, where0 = s.point ? 'this point' : 'here';
  let h = '';
  if (!s.on_network) {
    h += s.point ? '<p class="big">No mapped river within 600 m of this point.</p><p class="line muted">Tap closer to a river line on the map. Below: overflows within 5 km, for reference only; they may not drain here.</p>'
      : '<p class="big">No mapped river flows into this bathing water.</p><p class="line muted">There is nothing to follow upstream. Below: overflows within 5 km, for reference only; they may not drain here.</p>';
  } else {
    const where = s.kind === 'lake' ? 'drain into this lake within ' + capkm + ' km of river, or straight into it within 2 km' : s.kind === 'coast' ? 'drain here through rivers reaching the sea within 3 km (looking ' + capkm + ' km up them), or straight into the sea within 2 km' : s.kind === 'estuary' ? 'drain into this estuary within ' + capkm + ' km of river, or straight into it within 2 km' : 'drain into ' + where0 + ' within ' + capkm + ' km of river';
    h += main.length ? '<p class="big"><em>' + main.length + '</em> storm overflow' + (main.length === 1 ? '' : 's') + ' ' + where + '.</p>' : '<p class="big">No storm overflows ' + where + '.</p>';
    h += '<p class="line">' + (main.length ? 'Together they spilled for <b>' + fmt(hours) + ' hours</b> in 2025.' : 'None recorded upstream in the 2025 returns.') + '</p>';
    if (main.length) {
      const f = d.feed ? ' <span class="small">· water company feeds, checked ' + esc(ago(d.feed.at)) + '</span>' : '';
      const known = main.length - off.length - nofeed.length;
      let t = now.length ? '<span class="now">' + now.length + ' spilling now</span>' : known === main.length ? 'None spilling now' : known ? 'None of the ' + known + ' with a working monitor spilling now' : 'Live status unknown';
      if (off.length) t += '; ' + off.length + ' monitor' + (off.length === 1 ? '' : 's') + ' offline, so ' + (off.length === 1 ? 'that one' : 'those') + ' could be spilling unseen';
      if (nofeed.length) t += '; ' + nofeed.length + ' with no live feed';
      h += '<p class="line">' + t + '.' + f + '</p>';
    }
    if (s.kind === 'coast' || s.kind === 'estuary') h += '<p class="note">Tides move water both ways here, so read this as what reaches this water, not a verdict on the beach.</p>';
    if (d.broken && d.broken.length) h += '<p class="warn">The water company links <b>' + d.broken.length + '</b> overflow' + (d.broken.length === 1 ? '' : 's') + ' to this bathing water that the river map does not connect to it (marked “company-listed” below). Either the map has a gap here or the company\'s list is wrong, so check ' + (d.broken.length === 1 ? 'it' : 'them') + ' too.</p>';
    h += '<div class="seg" role="group" aria-label="How far upstream">' + [10000, 25000, 50000].map(c => '<button type="button" data-cap="' + c + '" aria-pressed="' + (c === d.cap) + '">' + c / 1000 + ' km</button>').join('') + '</div><div class="small">How far up the river to look</div>';
  }
  h += !s.on_network ? '<div class="key"><span><i class="k-no"></i>Overflow within 5 km</span></div>' : '<div class="key"><span><i class="k-river"></i>River upstream</span><span><i class="k-up"></i>Overflow draining here, sized by 2025 hours</span>' + (showCircle ? '<span><i class="k-no"></i>In the circle, not draining here</span>' : '') + '</div>';
  if (s.on_network && (s.kind === 'river' || s.kind === 'lake')) {
    h += '<div class="circle"><p>A 5 km circle, the usual way to ask “what\'s near my swim spot”, would flag <b>' + circ.length + '</b> overflow' + (circ.length === 1 ? '' : 's') + ' here. ' +
      (nc ? '<b>' + nc + '</b> ' + (nc === 1 ? 'sits downstream or on a river that can\'t' : 'sit downstream or on rivers that can\'t') + ' flow here' + (um ? ' and ' + um + ' on streams the river map doesn\'t hold' : '') + '. ' : um ? um + (um === 1 ? ' sits on a stream' : ' sit on streams') + ' the river map doesn\'t hold. ' : '') +
      (missed ? 'It misses <b>' + missed + '</b> upstream ' + (missed === 1 ? 'one that does.' : 'ones that do.') : 'It misses none of the upstream ones at this distance.') + '</p>' +
      '<button class="toggle" type="button" id="tc" aria-pressed="' + showCircle + '">' + (showCircle ? 'Hide the circle' : 'Show the circle on the map') + '</button></div>';
  }
  const rows = rowsShown(d);
  if (rows.length) {
    h += '<table><caption>' + (!s.on_network ? 'Within 5 km' : showCircle ? 'Draining here, and in the circle' : 'Draining here, nearest first') + '</caption><thead><tr><th scope="col">Overflow</th><th scope="col">' + (s.on_network ? 'River' : 'Away') + '</th><th scope="col">2025</th><th scope="col">Now</th></tr></thead><tbody>' +
      rows.map(o => {
        const tag = o.role === 'upstream' ? '' : o.role === 'direct' ? 'straight into the water' : o.role === 'not_connected' ? (o.in_circle ? 'in circle · ' : '') + 'can\'t flow here on the map' : o.role === 'unmapped' ? (o.in_circle ? 'in circle · ' : '') + 'unmapped stream' : o.role === 'upstream_far' ? (o.in_circle ? 'in circle · ' : '') + 'over ' + capkm + ' km upstream' : '';
        return '<tr data-uid="' + esc(o.uid) + '" class="' + (o.status === 1 ? 'spill' : '') + '"><td>' + (o.status === 1 ? '<span class="dot" aria-hidden="true"></span>' : '') + esc(titleCase(o.site)) +
          '<span class="s">' + esc(o.company || '') + into(o.receiving) + (tag ? ' · ' + tag : '') + (o.listed ? ' · company-listed' : '') + '</span></td>' +
          '<td class="num">' + (o.river_m != null ? km(o.river_m) : o.circle_m != null ? km(o.circle_m) : '') + '</td><td class="num">' + (o.hours == null ? '–' : fmt(o.hours) + ' h') + '</td><td>' + liveText(o) + (o.status === 1 ? '<span class="s">' + since(o.status_since) + '</span>' : '') + '</td></tr>';
      }).join('') + '</tbody></table>';
  }
  $('#facts').innerHTML = h;
  const w = d.walk;
  $('#foot').innerHTML = (w ? '<details><summary>The Cypher behind this</summary><p class="small">Everything on this page comes from one embedded <a href="https://relatedb.ai" rel="noopener">Relate</a> graph of England\'s rivers: every stretch of river is a node and every FLOWS_TO edge follows the water. The walk upstream ran ' + w.statements + ' small Cypher statements over ' + fmt(w.reaches) + ' river reaches in ' + w.ms + ' ms, one hop at a time:</p><pre>' + esc(w.hop) + '</pre>' +
      '<p class="small">One hop per statement, keeping each reach once, because a single variable-length pattern enumerates every path through a braided river: on the Thames that ran out of memory. Live status is written into the same graph every 10 minutes' + (d.feed ? ' (last: ' + esc(clock(d.feed.at)) + ', ' + d.feed.sources + ' of 9 company feeds)' : '') + '.</p></details>' : '') +
    '<p class="src">Rivers: OS Open Rivers, contains OS data © Crown copyright and database right. Spill hours: Environment Agency storm overflow returns for 2025. Live status: the water companies\' storm overflow feeds. Bathing waters and classifications: Environment Agency. <a href="#/how">Method and limits</a>.</p>';
  $('#facts').querySelectorAll('.seg button').forEach(b => b.onclick = () => { if (+b.dataset.cap === cap) return; $('#facts').querySelectorAll('.seg button').forEach(x => x.disabled = true); location.hash = d.P.hash + (+b.dataset.cap === 25000 ? '' : '/' + b.dataset.cap / 1000); });
  const tc = $('#tc'); if (tc) tc.onclick = () => { showCircle = !showCircle; renderFacts(d); if (map && map.getSource('ovf')) drawMap(d, true); };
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
    '<b>' + esc(titleCase(o.site)) + '</b>' + esc(o.company || '') + (o.receiving && !JUNK.test(o.receiving) ? '<br>Into ' + esc(titleCase(o.receiving)) : '') +
    '<br>2025: ' + (o.hours == null ? 'no data' : fmt(o.hours) + ' hours' + (o.spills != null ? ', ' + fmt(o.spills) + ' spills' : '')) +
    '<br>Now: ' + liveText(o) + (o.status === 1 ? ' ' + since(o.status_since) : '') +
    (o.river_m != null ? '<br>' + km(o.river_m) + ' upstream by river' : '')).addTo(map);
  if (!fromMap) map.easeTo({center: [o.lon, o.lat], duration: 400});
}

/* ---------- how ---------- */
function renderHow() {
  if (!NUM) { $('#howbody').innerHTML = '<p class="muted">Loading…</p>'; numP.then(renderHow); return; }
  const h = NUM.headline, b = NUM.baselines, c = NUM.company_listed_check;
  $('#howbody').innerHTML =
    '<p>Upstream loads England\'s river network into a <a href="https://relatedb.ai" rel="noopener">Relate</a> graph, a single-file database embedded in the server: ' +
    'every stretch of river from OS Open Rivers is a node, joined by FLOWS_TO edges that follow the water. Each storm overflow from the Environment Agency\'s 2025 returns is attached to the river it spills into, and each bathing water to the river it is sampled on. To answer a page, the server walks upstream from the swim spot one hop per Cypher statement. The same file also holds live state: every 10 minutes the server writes the water companies\' feed changes into it, and the question box\'s agent stores each answer in it.</p>' +
    '<h3>The measurement</h3><p>For all ' + NUM.sites + ' river and lake bathing waters on the mapped network, we compared the circle around each site with the river graph. A circle can\'t tell which way water flows, so it flags overflows that sit downstream or on another river, and misses ones further up the river.</p>' +
    '<div class="tw"><table><thead><tr><th scope="col">Circle</th><th scope="col">Flags</th><th scope="col">Can\'t flow there</th><th scope="col">Unmapped stream</th><th scope="col">Upstream within ' + NUM.upstream_cap_m / 1000 + ' km of river it misses</th><th scope="col">Their 2025 hours</th></tr></thead><tbody>' +
    Object.entries(b).map(([r, v]) => '<tr><td>' + r / 1000 + ' km</td><td>' + fmt(v.circle) + '</td><td>' + fmt(v.not_connected) + '</td><td>' + fmt(v.unmapped) + '</td><td>' + fmt(v.missed) + '</td><td>' + fmt(v.missed_hours) + '</td></tr>').join('') +
    '</tbody></table></div><p class="small">The river graph finds ' + fmt(h.graph_upstream) + ' overflows upstream within ' + NUM.upstream_cap_m / 1000 + ' km of river, which spilled for ' + fmt(h.graph_upstream_hours_2025) + ' hours in 2025. An overflow on the same stretch of river as the site counts only if it is above the sampling point. Measured ' + esc(NUM.measured_at) + (NUM.commit ? ' on commit ' + esc(NUM.commit) : '') + '.</p>' +
    '<h3>A check against the water companies</h3><p>In their 2025 returns, companies list some overflows as linked to a bathing water. For these sites they list ' + c.listed + '. The river graph places ' + c.upstream + ' of them upstream of the site; ' + c.downstream_or_other_river + ' sit downstream or on another river, and ' + c.not_on_mapped_rivers_or_far + ' on streams the river map doesn\'t hold or further than the graph looks. Where the company lists an overflow the map can\'t connect, the page says so.</p>' +
    '<h3>Limits</h3><ul><li>An overflow is attached to a river only if it lies within 250 m of one. Overflows on small unmapped streams can\'t be traced and are shown as such.</li>' +
    '<li>OS Open Rivers has breaks. Before building the graph, links drawn against the flow are reversed when that makes them reach the sea, dead ends are joined to the river they stop short of, and side channels that leave a river are joined back to it. A stretch the repairs can\'t route to the sea is still walked upstream, but may miss water arriving from a break.</li>' +
    '<li>A lake site counts the whole stretch of lake within 2 km of the sampling point and everything that flows into it, because a lake mixes.</li>' +
    '<li>Distance along the river is a proxy for impact. Dilution, rainfall and travel time are not modelled, and this is not a water test.</li>' +
    '<li>Coast and estuaries are tidal: water moves both ways, so those pages list what drains in nearby rather than what is upstream.</li>' +
    '<li>Live status comes from each company\'s public feed and is as current as they are. Some monitors report offline; the page counts them separately rather than as not spilling.</li>' +
    '<li>The question box uses a language model through a spending-capped relay. When the cap is reached it answers from questions already stored in the graph.</li></ul>' +
    '<h3>Sources</h3><ul><li>OS Open Rivers, Ordnance Survey, Open Government Licence. Contains OS data © Crown copyright and database right.</li>' +
    '<li>Event Duration Monitoring annual returns 2025, Environment Agency, Open Government Licence.</li><li>Storm overflow activity feeds of nine English water companies (via the National Storm Overflow Hub).</li>' +
    '<li>Bathing water designations and classifications, Environment Agency.</li><li>Place and postcode search: postcodes.io (Ordnance Survey and ONS open data).</li></ul>' +
    '<p class="small">Built by Touko Ursin with AI agents (Claude). Source: <a href="https://github.com/ToukoUrsin/upstream" rel="noopener">github.com/ToukoUrsin/upstream</a>.</p>';
}

/* ---------- routing ---------- */
function show(which) {
  document.body.classList.toggle('reading', which === 'how');
  $('#how').hidden = which !== 'how'; $('#home').hidden = which !== 'home'; $('#site').hidden = which !== 'site';
}
function route() {
  const h = location.hash;
  const m = h.match(/^#\/s\/([^/]+)(?:\/(10|25|50))?$/);
  const p = h.match(/^#\/p\/(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)(?:\/(10|25|50))?$/);
  if (m || p) {
    cap = (m ? m[2] : p[3]) ? +(m ? m[2] : p[3]) * 1000 : 25000;
    show('site'); $('#sheet').scrollTop = 0; window.scrollTo(0, 0);
    if (map) setTimeout(() => map.resize(), 0);
    if (m) openPlace('s', decodeURIComponent(m[1])); else openPlace('p', [+p[1], +p[2]]);
  } else if (h === '#/how') { show('how'); view = 'how'; document.title = 'How this was measured · Upstream'; renderHow(); window.scrollTo(0, 0); }
  else {
    show('home'); view = 'home'; req++; current = null; cap = 25000;
    document.title = 'Upstream: what drains into your swim spot';
    ensureMap().then(() => { map.resize(); clearOverlay(); }).catch(() => { $('#map').innerHTML = '<p class="note">The map could not load. Search below instead.</p>'; });
    if (Date.now() - nowAt > 5 * 60e3) loadNow();
  }
}
window.addEventListener('hashchange', route);
sitesP.then(() => { renderList(); renderNow(); drawSites(); }).catch(() => { $('#list').innerHTML = '<p class="empty">The list of bathing waters didn\'t load. Reload the page to try again.</p>'; });
numP.then(renderProof);
askBox($('#ask-home'), 'home', {}, 'home');
route();
