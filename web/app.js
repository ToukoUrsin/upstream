'use strict';
const $ = s => document.querySelector(s);
const fmt = n => n == null ? '–' : Math.round(n).toLocaleString('en-GB');
const km = m => m == null ? '' : (m < 950 ? Math.round(m / 100) / 10 : Math.round(m / 100) / 10).toLocaleString('en-GB') + '\u00a0km';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const KIND = {river: 'River', lake: 'Lake', estuary: 'Estuary', coast: 'Coast'};
const KINDS = {river: 'Rivers', lake: 'Lakes', estuary: 'Estuaries', coast: 'Coast'};
let SITES = [], NUM = null, current = null, cap = 25000, showCircle = false, req = 0;

/* ---------- data ---------- */
const sitesP = fetch('/sites.json').then(r => r.json()).then(d => (SITES = d));
const numP = fetch('/numbers.json').then(r => r.json()).then(d => (NUM = d)).catch(() => null);

/* ---------- home ---------- */
function norm(s) { return s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9 ]/g, ' '); }
function renderList() {
  const q = norm($('#q').value.trim());
  const words = q.split(/\s+/).filter(Boolean);
  const hits = SITES.filter(s => { const t = norm([s.name, s.district, s.river, KIND[s.kind], s.kind === 'lake' && s.lat > 54.1 && s.lon < -2.6 ? 'lake district cumbria' : ''].join(' ')); return words.every(w => t.includes(w)); });
  if (!hits.length) { $('#list').innerHTML = '<p class="empty">No bathing water matches “' + esc($('#q').value.trim()) + '”. Search by bathing water name, river, lake or council area (e.g. Cornwall).</p>'; return; }
  let html = '';
  for (const k of ['river', 'lake', 'estuary', 'coast']) {
    const g = hits.filter(s => s.kind === k); if (!g.length) continue;
    html += '<h3>' + KINDS[k] + ' <span class="muted">' + g.length + '</span></h3><ul>' +
      g.map(s => '<li><a href="#/s/' + encodeURIComponent(s.id) + '"><span class="n">' + esc(s.name) + '</span><span class="d">' + esc(s.district || '') + '</span></a></li>').join('') + '</ul>';
  }
  $('#list').innerHTML = html;
}
function renderProof() {
  if (!NUM) return;
  const h = NUM.headline;
  $('#proof').innerHTML = 'Around England\'s ' + NUM.sites + ' river and lake bathing waters, a 5&nbsp;km circle flags <b>' + fmt(h.circle_overflows) +
    '</b> storm overflows. <b>' + fmt(h.circle_not_connected) + '</b> of them sit on rivers that can\'t flow there. The circle misses <b>' + fmt(h.missed_by_circle) +
    '</b> upstream overflows that do, which spilled for <b>' + fmt(h.missed_hours_2025) + ' hours</b> in 2025.';
}
$('#q').addEventListener('input', renderList);
$('#q').addEventListener('keydown', e => { if (e.key !== 'Enter') return; e.preventDefault(); const a = $('#list a'); if (a) location.hash = a.getAttribute('href'); });

/* ---------- map ---------- */
let map = null, mapReady = null, popup = null;
function loadMapLib() {
  if (window.maplibregl) return Promise.resolve();
  return new Promise((ok, bad) => {
    const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/vendor/maplibre-gl.css'; document.head.appendChild(l);
    const s = document.createElement('script'); s.src = '/vendor/maplibre-gl.js'; s.onload = ok; s.onerror = bad; document.head.appendChild(s);
  });
}
const PAL = {linen: '#F4EFE4', water: '#DCE6EA', rule: '#D9CFBC', sepia: '#6B5E4B', ink: '#2A2620', prussian: '#1E4D78', carmine: '#A8231C'};
function ensureMap() {
  if (mapReady) return mapReady;
  mapReady = loadMapLib().then(() => new Promise(ok => {
    map = new maplibregl.Map({container: 'map', style: 'https://tiles.openfreemap.org/styles/positron', center: [-1.8, 53.9], zoom: 9,
      attributionControl: {compact: true, customAttribution: 'Rivers: OS Open Rivers © Crown copyright · Overflows: Environment Agency, water companies'}});
    map.addControl(new maplibregl.NavigationControl({showCompass: false}), 'top-right');
    map.on('load', () => {
      const set = (id, p, v) => { if (map.getLayer(id)) map.setPaintProperty(id, p, v); };
      set('background', 'background-color', PAL.linen);
      set('water', 'fill-color', PAL.water);
      set('waterway', 'line-color', '#C3D2D9');
      set('park', 'fill-color', '#EAE5D6'); set('landcover_wood', 'fill-color', '#E8E3D3');
      set('landuse_residential', 'fill-color', '#EEE8DA');
      set('building', 'fill-color', '#E6DECD');
      for (const l of map.getStyle().layers) {
        if (l.type === 'symbol' && l.paint && 'text-color' in (l.paint || {})) map.setPaintProperty(l.id, 'text-color', '#5E5342');
        if (/highway|road/.test(l.id) && l.type === 'line') map.setPaintProperty(l.id, 'line-color', /casing/.test(l.id) ? '#E2D9C6' : '#FBF8F1');
      }
      map.addSource('river', {type: 'geojson', data: fc([])});
      map.addSource('circle', {type: 'geojson', data: fc([])});
      map.addSource('ovf', {type: 'geojson', data: fc([])});
      map.addSource('site', {type: 'geojson', data: fc([])});
      map.addLayer({id: 'river', type: 'line', source: 'river', layout: {'line-cap': 'round', 'line-join': 'round'},
        paint: {'line-color': PAL.prussian, 'line-width': ['interpolate', ['linear'], ['zoom'], 7, 1.6, 11, 3, 14, 5], 'line-opacity': .9}});
      map.addLayer({id: 'circle', type: 'line', source: 'circle', paint: {'line-color': PAL.sepia, 'line-width': 1.25, 'line-dasharray': [3, 3]}});
      map.addLayer({id: 'ovf-other', type: 'circle', source: 'ovf', filter: ['!=', ['get', 'role'], 'upstream'],
        paint: {'circle-radius': 4.5, 'circle-color': PAL.linen, 'circle-stroke-color': PAL.sepia, 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'ovf-pulse', type: 'circle', source: 'ovf', filter: ['all', ['==', ['get', 'role'], 'upstream'], ['==', ['get', 'live'], 1]],
        paint: {'circle-radius': 10, 'circle-color': PAL.carmine, 'circle-opacity': .25, 'circle-stroke-width': 0}});
      map.addLayer({id: 'ovf-up', type: 'circle', source: 'ovf', filter: ['==', ['get', 'role'], 'upstream'],
        paint: {'circle-radius': ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'hours'], 0]], 0, 4, 10, 6, 40, 11],
                'circle-color': PAL.carmine, 'circle-stroke-color': '#FBF8F1', 'circle-stroke-width': 1.5}});
      map.addLayer({id: 'site', type: 'circle', source: 'site', paint: {'circle-radius': 8, 'circle-color': '#FBF8F1', 'circle-stroke-color': PAL.ink, 'circle-stroke-width': 3}});
      for (const id of ['ovf-up', 'ovf-other']) {
        map.on('click', id, e => { const f = e.features[0]; focusRow(f.properties.uid, true); });
        map.on('mouseenter', id, () => map.getCanvas().style.cursor = 'pointer');
        map.on('mouseleave', id, () => map.getCanvas().style.cursor = '');
      }
      pulse();
      const at = document.querySelector('.maplibregl-ctrl-attrib'); if (at) at.classList.remove('maplibregl-compact-show');
      ok();
    });
  }));
  return mapReady;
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

/* ---------- site ---------- */
async function openSite(id) {
  const my = ++req;
  await sitesP;
  const s = SITES.find(x => x.id === id);
  if (!s) { $('#h-site').textContent = 'Not found'; $('#meta').textContent = ''; $('#facts').innerHTML = '<p>No bathing water with this id. <a href="#/">See all swim spots</a>.</p>'; return; }
  $('#h-site').textContent = s.name;
  $('#meta').textContent = [s.river && s.river.trim() ? s.river : KIND[s.kind], s.district, s.cls ? 'rated ' + s.cls + (s.cls_year ? ' by the EA in ' + s.cls_year : ' by the EA') : 'not yet rated by the EA'].filter(Boolean).join(' · ');
  $('#facts').innerHTML = '<p class="big muted">Tracing the river…</p>';
  document.title = s.name + ' · Upstream';
  const mp = ensureMap();
  let d;
  try {
    const r = await fetch('/api/site/' + encodeURIComponent(id) + '?cap=' + cap);
    if (!r.ok) throw new Error(r.status);
    d = await r.json();
  } catch (e) {
    if (my !== req) return;
    $('#facts').innerHTML = '<p>Couldn\'t reach the server to trace this river.</p><button class="retry" type="button" id="retry">Try again</button>';
    $('#retry').onclick = () => openSite(id);
    return;
  }
  if (my !== req) return;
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
  map.getSource('circle').setData(fc(showCircle || !s.on_network ? [{type: 'Feature', geometry: {type: 'LineString', coordinates: circlePoly(s.lon, s.lat, 5000)}}] : []));
  const shown = d.overflows.filter(o => o.role === 'upstream' || o.role === 'direct' || ((showCircle || !s.on_network) && o.in_circle));
  map.getSource('ovf').setData(fc(shown.map(o => ({type: 'Feature', properties: {uid: o.uid, role: o.role === 'direct' ? 'upstream' : o.role, live: o.live, hours: o.hours},
    geometry: {type: 'Point', coordinates: [o.lon, o.lat]}}))));
  if (fit) {
    const b = new maplibregl.LngLatBounds([s.lon, s.lat], [s.lon, s.lat]);
    for (const o of d.overflows) if (o.role === 'upstream' || o.role === 'direct') b.extend([o.lon, o.lat]);
    if (showCircle || !s.on_network) circlePoly(s.lon, s.lat, 5000).forEach(p => b.extend(p));
    if (b.getNorthEast().lng - b.getSouthWest().lng < 0.02) map.jumpTo({center: [s.lon, s.lat], zoom: 12.5});
    else map.fitBounds(b, {padding: {top: 40, bottom: 30, left: 30, right: 50}, maxZoom: 13, duration: 0});
  }
}
function liveText(o) {
  if (o.live === 1) return 'spilling';
  if (o.live === 0) return 'no';
  if (o.live === -1) return 'offline';
  return 'no feed';
}
function since(ms) {
  if (!ms) return '';
  const h = (Date.now() - ms) / 3.6e6;
  return h < 1 ? 'for ' + Math.max(1, Math.round(h * 60)) + ' min' : h < 48 ? 'for ' + Math.round(h) + ' h' : 'since ' + new Date(ms).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'});
}
function renderFacts(d) {
  const s = d.site, up = d.overflows.filter(o => o.role === 'upstream'), dir = d.overflows.filter(o => o.role === 'direct');
  const main = up.concat(dir), hours = main.reduce((a, o) => a + (o.hours || 0), 0), now = main.filter(o => o.live === 1);
  const circ = d.overflows.filter(o => o.in_circle);
  const nc = circ.filter(o => o.role === 'not_connected').length, um = circ.filter(o => o.role === 'unmapped').length;
  const missed = up.filter(o => !o.in_circle).length;
  const capkm = d.cap / 1000, fetched = new Date(d.live.fetched * 1000);
  const tz = fetched.toLocaleString('en-GB', {hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short'});
  let h = '';
  if (!s.on_network) {
    h += '<p class="big">No mapped river flows into this bathing water.</p><p class="line muted">There is nothing to follow upstream. Below: overflows within 5 km, for reference only; they may not drain here.</p>';
  } else {
    const where = s.kind === 'lake' ? 'drain into this lake within ' + capkm + ' km of river, or straight into it within 2 km' : s.kind === 'coast' ? 'drain here through rivers reaching the sea within 3 km (looking ' + capkm + ' km up them), or straight into the sea within 2 km' : s.kind === 'estuary' ? 'drain into this estuary within ' + capkm + ' km of river, or straight into it within 2 km' : 'drain here within ' + capkm + ' km of river';
    h += main.length ? '<p class="big"><em>' + main.length + '</em> storm overflow' + (main.length === 1 ? '' : 's') + ' ' + where + '.</p>' : '<p class="big">No storm overflows ' + where + '.</p>';
    h += '<p class="line">' + (main.length ? 'Together they spilled for <b>' + fmt(hours) + ' hours</b> in 2025.' : 'None recorded upstream in the 2025 returns.') + '</p>';
    if (main.length) h += '<p class="line ' + (now.length ? 'now' : '') + '">' + (now.length ? (now.length + ' spilling now') : 'None spilling now') + ' <span class="small">· water company feeds, ' + esc(tz) + '</span></p>';
    if (s.kind === 'coast' || s.kind === 'estuary') h += '<p class="note">Tides move water both ways here, so read this as what reaches this water, not a verdict on the beach.</p>';
    h += '<div class="seg" role="group" aria-label="How far upstream">' + [10000, 25000, 50000].map(c => '<button type="button" data-cap="' + c + '" aria-pressed="' + (c === d.cap) + '">' + c / 1000 + ' km</button>').join('') + '</div><div class="small">How far up the river to look</div>';
  }
  h += !s.on_network ? '<div class="key"><span><i class="k-no"></i>Overflow within 5 km</span></div>' : '<div class="key"><span><i class="k-river"></i>River upstream</span><span><i class="k-up"></i>Overflow draining here, sized by 2025 hours</span>' + (showCircle ? '<span><i class="k-no"></i>In the circle, not draining here</span>' : '') + '</div>';
  if (s.on_network && (s.kind === 'river' || s.kind === 'lake')) {
    h += '<div class="circle"><p>A 5 km circle, the usual way to ask “what\'s near my swim spot”, would flag <b>' + circ.length + '</b> overflow' + (circ.length === 1 ? '' : 's') + ' here. ' +
      (nc ? '<b>' + nc + '</b> ' + (nc === 1 ? 'sits on a river that can\'t' : 'sit on rivers that can\'t') + ' flow here' + (um ? ' and ' + um + ' on streams the river map doesn\'t hold' : '') + '. ' : um ? um + (um === 1 ? ' sits on a stream' : ' sit on streams') + ' the river map doesn\'t hold. ' : '') +
      (missed ? 'It misses <b>' + missed + '</b> upstream ' + (missed === 1 ? 'one that does.' : 'ones that do.') : 'It misses none of the upstream ones at this distance.') + '</p>' +
      '<button class="toggle" type="button" id="tc" aria-pressed="' + showCircle + '">' + (showCircle ? 'Hide the circle' : 'Show the circle on the map') + '</button></div>';
  }
  const rows = d.overflows.filter(o => o.role === 'upstream' || o.role === 'direct' || ((showCircle || !s.on_network) && o.in_circle));
  if (rows.length) {
    h += '<table><caption>' + (!s.on_network ? 'Within 5 km' : showCircle ? 'Draining here, and in the circle' : 'Draining here, nearest first') + '</caption><thead><tr><th scope="col">Overflow</th><th scope="col">' + (s.on_network ? 'River' : 'Away') + '</th><th scope="col">2025</th><th scope="col">Now</th></tr></thead><tbody>' +
      rows.map(o => {
        const tag = o.role === 'upstream' ? '' : o.role === 'direct' ? 'straight into the water' : o.role === 'not_connected' ? 'in circle · can\'t flow here' : o.role === 'unmapped' ? 'in circle · unmapped stream' : o.role === 'upstream_far' ? 'in circle · over ' + capkm + ' km upstream' : '';
        return '<tr data-uid="' + esc(o.uid) + '" class="' + (o.live === 1 ? 'spill' : '') + '"><td>' + (o.live === 1 ? '<span class="dot" aria-hidden="true"></span>' : '') + esc(titleCase(o.site)) +
          '<span class="s">' + esc(o.company || '') + (o.receiving ? ' · into ' + esc(titleCase(o.receiving)) : '') + (tag ? ' · ' + tag : '') + (o.listed ? ' · company-listed' : '') + '</span></td>' +
          '<td class="num">' + (o.river_m != null ? km(o.river_m) : o.circle_m != null ? km(o.circle_m) : '') + '</td><td class="num">' + (o.hours == null ? '–' : fmt(o.hours) + ' h') + '</td><td>' + liveText(o) + (o.live === 1 ? '<span class="s">' + since(o.live_since) + '</span>' : '') + '</td></tr>';
      }).join('') + '</tbody></table>';
  }
  h += '<details><summary>The Cypher behind this</summary><p class="small">Run on an embedded <a href="https://relatedb.ai" rel="noopener">Relate</a> graph of ' + 'England\'s rivers: every reach is a node, every FLOWS_TO edge follows the water. This page\'s queries took ' + d.query_ms + ' ms.</p><pre>' + esc(d.cypher) + '</pre></details>';
  h += '<p class="src">Rivers: OS Open Rivers, contains OS data © Crown copyright and database right. Spill hours: Environment Agency storm overflow returns for 2025. Live status: the water companies\' storm overflow feeds (' + esc(d.live.source) + '). Bathing waters and classifications: Environment Agency. <a href="#/how">Method and limits</a>.</p>';
  $('#facts').innerHTML = h;
  $('#facts').querySelectorAll('.seg button').forEach(b => b.onclick = () => { if (+b.dataset.cap === cap) return; cap = +b.dataset.cap; $('#facts').querySelectorAll('.seg button').forEach(x => x.disabled = true); history.replaceState(null, '', '#/s/' + encodeURIComponent(s.id) + (cap === 25000 ? '' : '/' + cap / 1000)); openSite(s.id); });
  const tc = $('#tc'); if (tc) tc.onclick = () => { showCircle = !showCircle; renderFacts(d); if (map && map.getSource('ovf')) drawMap(d, true); };
  $('#facts').querySelectorAll('tr[data-uid]').forEach(tr => tr.onclick = () => focusRow(tr.dataset.uid, false));
}
function titleCase(s) { return String(s || '').toLowerCase().replace(/(^|[\s(\-\/])([a-z])/g, (m, a, b) => a + b.toUpperCase()).replace(/\b(Cso|Stw|Wwtw|Sps|Ps|Tps|Sso|So|Cs|Wtw)\b/g, w => w.toUpperCase()); }
function focusRow(uid, fromMap) {
  const o = current && current.overflows.find(x => x.uid === uid); if (!o) return;
  document.querySelectorAll('tr.on').forEach(t => t.classList.remove('on'));
  const tr = document.querySelector('tr[data-uid="' + CSS.escape(uid) + '"]');
  if (tr) { tr.classList.add('on'); if (fromMap) tr.scrollIntoView({block: 'nearest', behavior: 'smooth'}); }
  if (!map) return;
  if (popup) popup.remove();
  popup = new maplibregl.Popup({closeButton: true, offset: 10, maxWidth: '280px'}).setLngLat([o.lon, o.lat]).setHTML(
    '<b>' + esc(titleCase(o.site)) + '</b>' + esc(o.company || '') + (o.receiving ? '<br>Into ' + esc(titleCase(o.receiving)) : '') +
    '<br>2025: ' + (o.hours == null ? 'no data' : fmt(o.hours) + ' hours' + (o.spills != null ? ', ' + fmt(o.spills) + ' spills' : '')) +
    '<br>Now: ' + liveText(o) + (o.live === 1 ? ' ' + since(o.live_since) : '') +
    (o.river_m != null ? '<br>' + km(o.river_m) + ' upstream by river' : '')).addTo(map);
  if (!fromMap) map.easeTo({center: [o.lon, o.lat], duration: 400});
}

/* ---------- how ---------- */
function renderHow() {
  if (!NUM) { $('#howbody').innerHTML = '<p class="muted">Loading…</p>'; numP.then(renderHow); return; }
  const h = NUM.headline, b = NUM.baselines, c = NUM.company_listed_check;
  $('#howbody').innerHTML =
    '<p>Upstream loads England\'s river network into a <a href="https://relatedb.ai" rel="noopener">Relate</a> graph: ' +
    'every stretch of river from OS Open Rivers is a node, joined by FLOWS_TO edges that follow the water. Each storm overflow from the Environment Agency\'s 2025 returns is attached to the river it spills into, and each bathing water to the river it is sampled on. One Cypher query then walks upstream from the swim spot.</p>' +
    '<h3>The measurement</h3><p>For all ' + NUM.sites + ' river and lake bathing waters on the mapped network, we compared the river graph (looking ' + NUM.upstream_cap_m / 1000 + ' km upstream) with the usual circle around the site.</p>' +
    '<div class="tw"><table><thead><tr><th scope="col">Circle</th><th scope="col">Flags</th><th scope="col">Can\'t flow there</th><th scope="col">Unmapped stream</th><th scope="col">Upstream it misses</th><th scope="col">Their 2025 hours</th></tr></thead><tbody>' +
    Object.entries(b).map(([r, v]) => '<tr><td>' + r / 1000 + ' km</td><td>' + fmt(v.circle) + '</td><td>' + fmt(v.not_connected) + '</td><td>' + fmt(v.unmapped) + '</td><td>' + fmt(v.missed) + '</td><td>' + fmt(v.missed_hours) + '</td></tr>').join('') +
    '</tbody></table></div><p class="small">The river graph finds ' + fmt(h.graph_upstream) + ' overflows upstream within ' + NUM.upstream_cap_m / 1000 + ' km of river, which spilled for ' + fmt(h.graph_upstream_hours_2025) + ' hours in 2025. Measured ' + esc(NUM.measured_at) + (NUM.commit ? ' on commit ' + esc(NUM.commit) : '') + '.</p>' +
    '<h3>A check against the water companies</h3><p>In their 2025 returns, companies list some overflows as linked to a bathing water. For these sites they list ' + c.listed + '. The river graph places ' + c.upstream + ' of them upstream of the site; ' + c.downstream_or_other_river + ' sit downstream or on another river, and ' + c.not_on_mapped_rivers_or_far + ' on streams the river map doesn\'t hold.</p>' +
    '<h3>Limits</h3><ul><li>An overflow is attached to a river only if it lies within 250 m of one. Overflows on small unmapped streams can\'t be traced and are shown as such.</li>' +
    '<li>OS Open Rivers has breaks: some links are drawn against the flow and some rivers stop short of the next link. Before building the graph, a link is reversed where two links of the same river meet head to head and it then reaches the sea, and a dead end is joined to a sea-reaching link within 150 m.</li>' +
    '<li>A lake site is placed on the nearest point of the lake\'s centreline. Overflows straight into the same lake within 2 km also count, because a lake mixes.</li>' +
    '<li>Distance along the river is a proxy for impact. Dilution, rainfall and travel time are not modelled.</li>' +
    '<li>Coast and estuaries are tidal: water moves both ways, so those pages list what drains in nearby rather than what is upstream.</li>' +
    '<li>Live status comes from each company\'s public feed and is as current as they are. Some monitors report offline.</li></ul>' +
    '<h3>Sources</h3><ul><li>OS Open Rivers, Ordnance Survey, Open Government Licence. Contains OS data © Crown copyright and database right.</li>' +
    '<li>Event Duration Monitoring annual returns 2025, Environment Agency, Open Government Licence.</li><li>Storm overflow activity feeds of nine English water companies (via the National Storm Overflow Hub).</li>' +
    '<li>Bathing water designations and classifications, Environment Agency.</li></ul>' +
    '<p class="small">Built by Touko Ursin with AI agents (Claude). Source: <a href="https://github.com/ToukoUrsin/upstream" rel="noopener">github.com/ToukoUrsin/upstream</a>.</p>';
}

/* ---------- routing ---------- */
function route() {
  const h = location.hash;
  const m = h.match(/^#\/s\/([^/]+)(?:\/(10|25|50))?$/);
  for (const id of ['home', 'site', 'how']) $('#' + id).hidden = true;
  if (m) { cap = m[2] ? +m[2] * 1000 : 25000; $('#site').hidden = false; openSite(decodeURIComponent(m[1])); if (map) setTimeout(() => map.resize(), 0); window.scrollTo(0, 0); }
  else if (h === '#/how') { $('#how').hidden = false; document.title = 'How this was measured · Upstream'; renderHow(); window.scrollTo(0, 0); }
  else { $('#home').hidden = false; document.title = 'Upstream: what drains into your swim spot'; req++; }
}
window.addEventListener('hashchange', route);
sitesP.then(renderList).catch(() => { $('#list').innerHTML = '<p class="empty">The list of bathing waters didn\'t load. Reload the page to try again.</p>'; });
numP.then(renderProof);
route();
