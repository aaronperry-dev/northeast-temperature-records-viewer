/* Northeast Temperature Records Dashboard.
 * data/records.json (built by build.py) lists, for each ThreadEx and ASOS/AWOS station, the daily temperature records broken or tied in the last weeks.  This page draws them on the same vector
 * basemap as the other map pages (basemap.js), totals them by kind and by day, and lists them.
 *
 * Marker design: shape and color give the kind of record (triangle up red = record high, triangle down blue = record low, circle orange = record warm low, square purple = record cold
 * high), so the kind never rests on color alone.  Size gives how far the old record was beaten (one degree-class per step); a white-filled (dark-filled on dark maps) outlined marker is a tie.  One marker per station: its
 * largest record in the period, with a number when there are more.  When both networks are displayed, official ThreadEx stations show a thin outer ring.
 * Place names step aside for the markers (BM.reserve).
 */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const SVGNS = 'http://www.w3.org/2000/svg';
  const sv = (tag, attrs, text) => { const e = document.createElementNS(SVGNS, tag); for (const k in attrs || {}) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };
  const FONT = '"Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif';
  const CREDIT = 'Data compiled and map created by Aaron Perry (aaronperry-dev.github.io)';
  const VECTOR_ATTR = '<a href="https://www.naturalearthdata.com/">Natural Earth</a>, US Census Bureau, <a href="https://www.geonames.org/">GeoNames</a>';

  // ------------------------------------------------------------------------------------------------ the four kinds of record
  const TYPES = {
    hx: { label: 'Record High', short: 'High', shape: 'up', dir: 1 },
    hn: { label: 'Record Warm Low', short: 'Warm Low', shape: 'circle', dir: 1 },
    ln: { label: 'Record Low', short: 'Low', shape: 'down', dir: -1 },
    lx: { label: 'Record Cold High', short: 'Cold High', shape: 'square', dir: -1 },
  };
  const ORDER = ['hx', 'hn', 'ln', 'lx'];
  const SETS = { hl: ['hx', 'ln'], hx: ['hx'], ln: ['ln'], hn: ['hn'], lx: ['lx'], all: ORDER };
  const COLORS = {
    light: { hx: '#d7301f', ln: '#2166ac', hn: '#d95f0e', lx: '#7b3294' },
    dark: { hx: '#fb6a4a', ln: '#6baed6', hn: '#fd8d3c', lx: '#b39ddb' },
  };
  const SIZES = [{ lab: 'Tied', r: 6.2 }, { lab: '1–2°', r: 7.0 }, { lab: '3–5°', r: 8.5 }, { lab: '6–9°', r: 10.5 }, { lab: '10°+', r: 13 }];
  const radius = (e) => (e.tie ? SIZES[0].r : e.m < 3 ? SIZES[1].r : e.m < 6 ? SIZES[2].r : e.m < 10 ? SIZES[3].r : SIZES[4].r);

  const S = { theme: 'light', base: 'light', period: '7', day: null, type: 'hl', source: 'all', sort: 'm', states: true, counties: true, labels: true, shore: true, grat: false, scale: true, legend: true, lgMin: false, values: true, ties: true, sel: -1, panel: true };
  let D = null, map = null, items = [], scaleCtl = null, tipTimer = 0, townBoxes = [];
  const mcol = (t) => COLORS[S.base][t];
  const yearList = (y) => (y.length > 1 ? y.slice(0, -1).join(', ') + ' and ' + y[y.length - 1] : String(y[0]));
  const prevText = (e) => `${e.p}\u00b0 in ${yearList(e.y)}`;      // "48° in 2019", "48° in 1975 and 2015"
  const marginText = (e) => (e.tie ? 'Tied' : '+' + e.m + '\u00b0');
  const prelimTip = (e) => `Preliminary ACIS observation window (obs code ${e.obs_t} vs. settled archive code ${e.settled_t}); daily max/min may shift relative to a midnight-to-midnight report until finalized.`;

  // ------------------------------------------------------------------------------------------------ dates and station networks
  const fmtDay = (d, wd) => new Date(d + 'T00:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', weekday: wd ? 'short' : undefined, timeZone: 'UTC' });
  const fmtLong = (d) => new Date(d + 'T00:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
  const typeSet = () => SETS[S.type] || SETS.hl;
  const stationSrc = (idx) => (D && D.stations[idx] && D.stations[idx].src) || 'thr';
  const inSource = (idx) => S.source === 'all' || stationSrc(idx) === S.source;
  const hasBothSources = () => !!(D && D.stations.some((s) => (s.src || 'thr') === 'thr') && D.stations.some((s) => s.src === 'asos'));
  const srcLabel = (src) => (src === 'asos' ? 'ASOS/AWOS' : 'ThreadEx');
  const sourceName = () => (S.source === 'thr' ? 'ThreadEx only' : S.source === 'asos' ? 'ASOS/AWOS only' : 'All stations');

  function periodDates() {
    if (!D) return [];
    if (S.period === 'day') return [S.day && D.dates.includes(S.day) ? S.day : D.through];
    return D.dates.slice(-Math.max(1, +S.period || 7));
  }
  function periodLabel() {
    const ds = periodDates();
    if (!ds.length) return '';
    return ds.length === 1 ? fmtDay(ds[0], true) : `${fmtDay(ds[0])} – ${fmtDay(ds[ds.length - 1])}`;
  }
  // records in the period (filtered by station network, ties only if they are switched on), before the kind filter
  function periodEvents() {
    const set = new Set(periodDates());
    return D.events.filter((e) => set.has(e.d) && inSource(e.s) && (S.ties || !e.tie));
  }
  const shown = () => { const ts = typeSet(); return periodEvents().filter((e) => ts.includes(e.t)); };

  // ------------------------------------------------------------------------------------------------ icons
  function shapePath(shape, x, y, r) {
    if (shape === 'up') return `M${x} ${y - r * 1.1}L${x + r * 1.0} ${y + r * 0.8}L${x - r * 1.0} ${y + r * 0.8}Z`;
    if (shape === 'down') return `M${x} ${y + r * 1.1}L${x + r * 1.0} ${y - r * 0.8}L${x - r * 1.0} ${y - r * 0.8}Z`;
    if (shape === 'circle') { const rc = r * 0.9; return `M${x - rc} ${y}A${rc} ${rc} 0 1 0 ${x + rc} ${y}A${rc} ${rc} 0 1 0 ${x - rc} ${y}Z`; }
    return `M${x - r * 0.85} ${y - r * 0.85}H${x + r * 0.85}V${y + r * 0.85}H${x - r * 0.85}Z`;
  }
  function icon(t, size, color, hollow) {
    const s = sv('svg', { width: size, height: size, viewBox: `0 0 ${size} ${size}`, class: 'ico', 'aria-hidden': 'true' });
    const r = size * 0.38;
    s.appendChild(sv('path', { d: shapePath(TYPES[t].shape, size / 2, size / 2, r), fill: hollow ? 'var(--surface)' : (color || `var(--${t})`), stroke: color || `var(--${t})`, 'stroke-width': hollow ? 1.6 : 0.8, 'stroke-opacity': hollow ? 0.85 : 1, 'stroke-linejoin': 'round' }));
    return s;
  }

  // ------------------------------------------------------------------------------------------------ data
  function prepare(d) {
    d.events.forEach((e) => { e.m = e.tie ? 0 : TYPES[e.t].dir * (e.v - e.p); });
    d.last = d.dates[d.dates.length - 1];
    return d;
  }
  async function loadData() {
    $('#loading').style.display = 'block';
    try {
      const r = await fetch('data/records.json?t=' + Math.floor(Date.now() / 60000));
      if (!r.ok) throw new Error('records.json ' + r.status);
      D = prepare(await r.json());
      if (!D.stations || !D.events || !D.dates || !D.dates.length) throw new Error('records.json is empty');
    } catch (e) {
      console.warn(e);
      D = null;
      $('#nodata').style.display = 'flex';
      $('#runinfo').textContent = 'No data';
      $('#side').hidden = true; $('#legend').hidden = true; $('#lgTab').hidden = true;
      if (map) { map.invalidateSize(); BM.redraw(); }
    }
    $('#loading').style.display = 'none';
  }
  function fillDays() {
    const sel = $('#selDay');
    sel.textContent = '';
    for (const d of D.dates.slice().reverse()) { const o = el('option', null, fmtDay(d, true)); o.value = d; sel.appendChild(o); }
    if (!S.day || !D.dates.includes(S.day)) S.day = D.through;
    sel.value = S.day;
  }
  function fillSources() {
    const sel = $('#selSource');
    const nThr = D.stations.filter((s) => (s.src || 'thr') === 'thr').length;
    const nAsos = D.stations.filter((s) => s.src === 'asos').length;
    sel.options[0].textContent = `All Stations (${D.stations.length})`;
    sel.options[1].textContent = `ThreadEx (${nThr})`;
    sel.options[2].textContent = `ASOS / AWOS (${nAsos})`;
  }
  function runInfo() {
    const ri = $('#runinfo');
    ri.textContent = '';
    ri.appendChild(document.createTextNode(`Data through ${fmtLong(D.through)}`));
    const iso = /T\d\d:\d\dZ$/.test(D.generated) ? D.generated.replace(/Z$/, ':00Z') : D.generated;
    const built = new Date(iso);
    if (!isNaN(built)) ri.appendChild(document.createTextNode(' · built ' + built.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })));
    const age = (Date.now() - new Date(D.through + 'T12:00:00Z')) / 864e5;
    if (age > 3.5) ri.appendChild(el('span', 'flag', 'not updated for ' + Math.floor(age) + ' days'));
    document.title = 'Northeast Temperature Records Dashboard';
  }

  // ------------------------------------------------------------------------------------------------ totals
  function renderTiles() {
    const box = $('#tiles'), pe = periodEvents(), ts = typeSet();
    box.textContent = '';
    for (const t of ORDER) {
      const ev = pe.filter((e) => e.t === t), broken = ev.filter((e) => !e.tie).length, tied = ev.length - broken, stn = new Set(ev.map((e) => e.s)).size;
      const b = el('button', 'tile' + (ts.includes(t) ? ' on' : ' off'));
      b.type = 'button';
      b.setAttribute('aria-pressed', ts.includes(t) && S.type !== 'all' ? 'true' : 'false');
      b.title = (S.type === t ? 'Show highs and lows again' : 'Show only ' + TYPES[t].label.toLowerCase() + 's');
      const tl = el('span', 'tl'); tl.appendChild(icon(t, 14)); tl.appendChild(document.createTextNode(TYPES[t].label + 's'));
      b.appendChild(tl);
      b.appendChild(el('span', 'tn', String(broken)));
      b.appendChild(el('span', 'ts', `${stn} station${stn === 1 ? '' : 's'}` + (S.ties && tied ? ` · ${tied} tied` : '')));
      b.addEventListener('click', () => { S.type = S.type === t ? 'hl' : t; syncControls(); render(); });
      box.appendChild(b);
    }
  }
  function renderXtra() {
    const x = $('#xtra'), ev = shown().filter((e) => !e.tie);
    x.textContent = '';
    const line = (parts) => { const p = el('div'); parts.forEach((s) => p.appendChild(typeof s === 'string' ? document.createTextNode(s) : s)); x.appendChild(p); };
    if (ev.length) {
      const top = ev.slice().sort((a, b) => b.m - a.m || (a.d < b.d ? 1 : -1))[0], st = D.stations[top.s];
      line(['Largest margin: ', el('b', null, `+${top.m}°F`), ` at ${st.n}, ${st.st} (${fmtDay(top.d)}, ${TYPES[top.t].label.toLowerCase()})`]);
    }
    const ds = periodDates(), last = ds[ds.length - 1], i = D.dates.indexOf(last);
    if (D.reporting_by_src && S.source !== 'all') {
      const total = D.stations.filter((s) => (s.src || 'thr') === S.source).length;
      const rep = (D.reporting_by_src[S.source] || [])[i] ?? 0;
      line([`${rep} of ${total} ${srcLabel(S.source)} stations reported on ${fmtDay(last)}`]);
    } else if (D.reporting_by_src && hasBothSources()) {
      const repThr = (D.reporting_by_src.thr || [])[i] ?? 0;
      const repAsos = (D.reporting_by_src.asos || [])[i] ?? 0;
      line([`${D.reporting[i]} of ${D.stations.length} stations reported on ${fmtDay(last)} (${repThr} ThreadEx, ${repAsos} ASOS/AWOS)`]);
    } else {
      line([`${D.reporting[i]} of ${D.stations.length} stations reported on ${fmtDay(last)}`]);
    }
  }

  // ------------------------------------------------------------------------------------------------ records per day (stacked bars)
  function niceTicks(max) {
    const steps = [1, 2, 5, 10, 20, 25, 50, 100];
    const step = steps.find((s) => max / s <= 4) || 100, top = Math.max(step, Math.ceil(max / step) * step), ticks = [];
    for (let v = 0; v <= top; v += step) ticks.push(v);
    return { top, ticks };
  }
  function renderChart() {
    const host = $('#chart');
    host.textContent = '';
    const ts = typeSet(), W = Math.max(260, host.clientWidth || 360), H = 150, m = { l: 26, r: 2, t: 8, b: 20 };
    const n = D.dates.length, bw = (W - m.l - m.r) / n, inP = new Set(periodDates());
    const counts = D.dates.map((d) => ORDER.filter((t) => ts.includes(t)).map((t) => D.events.filter((e) => e.d === d && e.t === t && inSource(e.s) && (S.ties || !e.tie)).length));
    const kinds = ORDER.filter((t) => ts.includes(t));
    const totals = counts.map((c) => c.reduce((a, b) => a + b, 0)), { top, ticks } = niceTicks(Math.max(1, ...totals));
    const y = (v) => m.t + (H - m.t - m.b) * (1 - v / top);
    const svg = sv('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Records per day over the last ${n} days, for ${kinds.map((t) => TYPES[t].label.toLowerCase()).join(' and ')}. The list below has the same numbers.` });
    for (const v of ticks) { svg.appendChild(sv('line', { class: 'gl', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) })); svg.appendChild(sv('text', { x: m.l - 5, y: y(v) + 3.5, 'text-anchor': 'end' }, String(v))); }
    const first = D.dates.findIndex((d) => inP.has(d)), lastI = n - 1 - D.dates.slice().reverse().findIndex((d) => inP.has(d));
    if (first >= 0) svg.appendChild(sv('rect', { class: 'band', x: m.l + first * bw, y: m.t, width: (lastI - first + 1) * bw, height: H - m.t - m.b }));
    const step = Math.ceil(n / 7);
    D.dates.forEach((d, i) => {
      const x = m.l + i * bw + 1, w = Math.max(2, bw - 2);
      let acc = 0;
      counts[i].forEach((c, k) => {
        if (!c) return;
        const y1 = y(acc + c), y0 = y(acc), h = Math.max(1, y0 - y1 - 1.5);
        svg.appendChild(sv('rect', { class: 'bar', x, y: y0 - h, width: w, height: h, rx: 1.5, fill: `var(--${kinds[k]})`, opacity: inP.has(d) ? 1 : 0.45 }));
        acc += c;
      });
      if ((n - 1 - i) % step === 0) svg.appendChild(sv('text', { x: m.l + (i + 0.5) * bw, y: H - 5, 'text-anchor': 'middle' }, fmtDay(d)));
      const hit = sv('rect', { class: 'hit', x: m.l + i * bw, y: m.t, width: bw, height: H - m.t - m.b, tabindex: 0, role: 'button', 'aria-label': `${fmtDay(d, true)}: ${totals[i]} records. Press to show this day.` });
      hit.addEventListener('pointermove', (ev) => chartTip(d, counts[i], kinds, ev.clientX, ev.clientY));
      hit.addEventListener('focus', () => { const r = hit.getBoundingClientRect(); chartTip(d, counts[i], kinds, r.left + r.width / 2, r.top); });
      hit.addEventListener('pointerleave', hideChartTip);
      hit.addEventListener('blur', hideChartTip);
      hit.addEventListener('click', () => { S.period = 'day'; S.day = d; hideChartTip(); syncControls(); render(); });
      hit.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); hit.dispatchEvent(new Event('click')); } });
      svg.appendChild(hit);
    });
    host.appendChild(svg);
    const tip = el('div', 'ctip'); tip.id = 'ctip'; host.appendChild(tip);
    $('#chartNote').textContent = `last ${n} days`;
    const lg = $('#chartLegend');
    lg.textContent = '';
    for (const t of kinds) { const s = el('span'); s.appendChild(icon(t, 13)); s.appendChild(document.createTextNode(TYPES[t].label + 's')); lg.appendChild(s); }
    if (S.ties) lg.appendChild(el('span', null, 'ties are counted'));
  }
  function chartTip(d, c, kinds, cx, cy) {
    const tip = $('#ctip'), host = $('#chart');
    tip.textContent = '';
    tip.appendChild(el('div', 'ctt', fmtDay(d, true)));
    const total = c.reduce((a, b) => a + b, 0);
    if (!total) tip.appendChild(el('div', 'ctr', 'No records'));
    kinds.forEach((t, k) => { if (!c[k]) return; const r = el('div', 'ctr'); r.appendChild(el('span', 'tk')); r.lastChild.style.background = `var(--${t})`; r.appendChild(document.createTextNode(TYPES[t].label + 's ')); r.appendChild(el('b', null, String(c[k]))); tip.appendChild(r); });
    tip.style.display = 'block';
    const hr = host.getBoundingClientRect(), w = tip.offsetWidth;
    tip.style.left = Math.max(0, Math.min(hr.width - w, cx - hr.left - w / 2)) + 'px';
    tip.style.top = Math.max(0, cy - hr.top - tip.offsetHeight - 10) + 'px';
  }
  function hideChartTip() { const t = $('#ctip'); if (t) t.style.display = 'none'; }

  // ------------------------------------------------------------------------------------------------ the list
  function renderTable() {
    const box = $('#tbl'), ev = shown().slice();
    box.textContent = '';
    const broken = ev.filter((e) => !e.tie).length;
    $('#tblTitle').textContent = `Records, ${periodLabel()}`;
    if (!ev.length) { box.appendChild(el('div', 'tnone', 'No records were broken or tied in this period.')); return; }
    const nm = (e) => D.stations[e.s].n;
    ev.sort(S.sort === 'd' ? (a, b) => (a.d < b.d ? 1 : a.d > b.d ? -1 : b.m - a.m) : S.sort === 'n' ? (a, b) => nm(a).localeCompare(nm(b)) || (a.d < b.d ? 1 : -1) : (a, b) => b.m - a.m || (a.d < b.d ? 1 : -1) || nm(a).localeCompare(nm(b)));
    const LIM = 400;
    for (const e of ev.slice(0, LIM)) {
      const st = D.stations[e.s], row = el('div', 'trow' + (e.s === S.sel ? ' sel' : ''));
      row.setAttribute('role', 'listitem'); row.tabIndex = 0; row.dataset.s = e.s;
      row.appendChild(icon(e.t, 16, null, e.tie));
      const who = el('div', 'who');
      who.appendChild(el('b', null, `${st.n}, ${st.st}`));
      const meta = el('small');
      meta.appendChild(document.createTextNode(`${fmtDay(e.d)} \u00b7 ${TYPES[e.t].label}`));
      const src = st.src || 'thr';
      if (src === 'asos') {
        meta.appendChild(document.createTextNode(' \u00b7 '));
        meta.appendChild(el('span', 'sbadge asos', st.code || 'ASOS'));
      } else if (hasBothSources()) {
        meta.appendChild(document.createTextNode(' \u00b7 '));
        meta.appendChild(el('span', 'sbadge thr', 'ThreadEx'));
      }
      if (e.prelim) {
        meta.appendChild(document.createTextNode(' \u00b7 '));
        const pb = el('span', 'sbadge prelim', 'Prelim');
        pb.title = prelimTip(e);
        meta.appendChild(pb);
      }
      who.appendChild(meta);
      row.appendChild(who);
      row.appendChild(el('div', 'val', e.v + '\u00b0'));
      row.appendChild(el('div', 'prev', prevText(e)));
      row.appendChild(el('div', 'mar' + (e.tie ? ' tie' : ''), marginText(e)));
      const go = () => setSel(e.s, { pan: true });
      row.addEventListener('click', go);
      row.addEventListener('keydown', (k) => { if (k.key === 'Enter') go(); });
      box.appendChild(row);
    }
    if (ev.length > LIM) box.appendChild(el('div', 'tnone', `${ev.length - LIM} more not listed. Shorten the period to see them.`));
    box.title = `${broken} broken, ${ev.length - broken} tied`;
  }

  function setSel(si, o) {
    o = o || {};
    S.sel = si;
    document.querySelectorAll('.trow').forEach((r) => r.classList.toggle('sel', +r.dataset.s === si));
    if (si >= 0) {
      const row = $(`.trow[data-s="${si}"]`);
      if (row && o.scroll) row.scrollIntoView({ block: 'nearest' });
      if (o.pan) { const st = D.stations[si]; map.setView([st.lat, st.lon], Math.max(map.getZoom(), 7), { animate: false }); }
    }
    drawMarkers();
  }

  // ------------------------------------------------------------------------------------------------ the map layer
  function buildItems() {
    const by = new Map();
    for (const e of shown()) { if (!by.has(e.s)) by.set(e.s, []); by.get(e.s).push(e); }
    items = [];
    for (const [s, evs] of by) {
      evs.sort((a, b) => b.m - a.m || (a.d < b.d ? 1 : -1));
      const st = D.stations[s];
      items.push({ s, lat: st.lat, lon: st.lon, top: evs[0], evs, x: 0, y: 0, r: radius(evs[0]) });
    }
    items.sort((a, b) => a.top.m - b.top.m || (stationSrc(a.s) === 'thr' ? 1 : 0) - (stationSrc(b.s) === 'thr' ? 1 : 0));
    if (S.sel >= 0 && !inSource(S.sel)) S.sel = -1;
    $('#empty').hidden = items.length > 0;
  }
  // Where the basemap put its names (place and state names, city dots), kept in map-layer coordinates so they follow the map while it is panned.
  function snapLabels() {
    const toL = (x, y) => map.containerPointToLayerPoint(L.point(x, y));
    townBoxes = (BM.labelBoxes || []).map((r) => { const a = toL(r[0], r[1]), c = toL(r[2], r[3]); return [a.x, a.y, c.x, c.y]; });
  }
  function project() {
    if (!map) return;
    for (const it of items) { const p = map.latLngToContainerPoint([it.lat, it.lon]); it.x = p.x; it.y = p.y; }
  }
  function drawMarkers() {
    const wrap = $('#mapwrap'), cv = $('#mk'), w = wrap.clientWidth, h = wrap.clientHeight, dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (!map || !items.length) return;
    project();
    paintMarkers(ctx, w, h, true);
  }
  // draws the markers onto any canvas context (the screen, or the PNG export)
  function paintMarkers(ctx, w, h, withSel) {
    const dark = S.base === 'dark', outline = dark ? '#0b0f14' : '#ffffff', tieFill = dark ? '#1a212b' : '#ffffff', thrRing = dark ? '#e8edf4' : '#1c2840', halo = dark ? 'rgba(8,12,16,0.9)' : 'rgba(255,255,255,0.9)', ink = dark ? '#e6eaee' : '#232d35';
    const bothSrc = hasBothSources() && S.source === 'all';
    for (const it of items) {
      if (it.x < -30 || it.y < -30 || it.x > w + 30 || it.y > h + 30) continue;
      const e = it.top, col = mcol(e.t), r = it.r, isThr = bothSrc && stationSrc(it.s) === 'thr';
      const path = new Path2D(shapePath(TYPES[e.t].shape, it.x, it.y, r));
      ctx.lineJoin = 'round';
      if (isThr) { ctx.lineWidth = e.tie ? 5.6 : 5.2; ctx.strokeStyle = thrRing; ctx.stroke(path); }
      ctx.lineWidth = e.tie ? 3.6 : 3.2; ctx.strokeStyle = outline; ctx.stroke(path);
      if (e.tie) {
        ctx.fillStyle = tieFill; ctx.fill(path);
        ctx.save(); ctx.globalAlpha = 0.85; ctx.lineWidth = 1.6; ctx.strokeStyle = col; ctx.stroke(path); ctx.restore();
      } else { ctx.fillStyle = col; ctx.fill(path); }
      if (it.evs.length > 1) {
        const bx = it.x + r * 0.95, by = it.y - r * 0.95;
        ctx.beginPath(); ctx.arc(bx, by, 7, 0, 6.2832); ctx.fillStyle = dark ? '#e6eaee' : '#1c2840'; ctx.fill(); ctx.lineWidth = 1.4; ctx.strokeStyle = outline; ctx.stroke();
        ctx.fillStyle = dark ? '#0b0f14' : '#ffffff'; ctx.font = `700 9.5px ${FONT}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(String(it.evs.length), bx, by + 0.5);
      }
    }
    if (S.values) {
      // Each temperature goes beside its marker: right, then left, above, below, taking the first spot that is clear of every map name, the other markers and the other numbers.
      // A number with no clear spot is left off (the hover card still has it).
      const boxes = items.map((it) => { const pad = bothSrc && stationSrc(it.s) === 'thr' ? 3.5 : 2; return [it.x - it.r - pad, it.y - it.r - pad, it.x + it.r + pad, it.y + it.r + pad]; });
      for (const r of townBoxes) { const a = map.layerPointToContainerPoint(L.point(r[0], r[1])), c = map.layerPointToContainerPoint(L.point(r[2], r[3])); boxes.push([a.x, a.y, c.x, c.y]); }
      const clash = (b) => boxes.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
      ctx.font = `700 11.5px ${FONT}`; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
      for (const it of items.slice().reverse()) {                    // biggest margins first, so they get the best spots
        if (it.x < 0 || it.y < 0 || it.x > w || it.y > h) continue;
        const t = it.top.v + '\u00b0', tw = ctx.measureText(t).width, g = it.r + 4;
        const spot = [
          { x: it.x + g, y: it.y, a: 'left', b: [it.x + g - 2, it.y - 8, it.x + g + tw + 2, it.y + 8] },
          { x: it.x - g, y: it.y, a: 'right', b: [it.x - g - tw - 2, it.y - 8, it.x - g + 2, it.y + 8] },
          { x: it.x, y: it.y - it.r - 9, a: 'center', b: [it.x - tw / 2 - 2, it.y - it.r - 17, it.x + tw / 2 + 2, it.y - it.r - 1] },
          { x: it.x, y: it.y + it.r + 10, a: 'center', b: [it.x - tw / 2 - 2, it.y + it.r + 2, it.x + tw / 2 + 2, it.y + it.r + 18] },
        ].find((sp) => !clash(sp.b));
        if (!spot) continue;
        boxes.push(spot.b);
        ctx.textAlign = spot.a; ctx.lineWidth = 3; ctx.strokeStyle = halo; ctx.strokeText(t, spot.x, spot.y); ctx.fillStyle = ink; ctx.fillText(t, spot.x, spot.y);
      }
    }
    if (withSel && S.sel >= 0) {
      const it = items.find((i) => i.s === S.sel);
      if (it) { ctx.beginPath(); ctx.arc(it.x, it.y, it.r + 6, 0, 6.2832); ctx.lineWidth = 2.4; ctx.strokeStyle = dark ? '#6ea3ff' : '#2563d6'; ctx.stroke(); }
    }
  }
  // the basemap places its names around these boxes
  function reserve() {
    if (!map || !items.length) return [];
    project();
    return items.map((it) => [it.x - it.r - 1, it.y - it.r - 1, it.x + it.r + 1, it.y + it.r + 1]);
  }

  // ------------------------------------------------------------------------------------------------ hover and tap
  const nearest = (pt) => {
    let best = null, bd = 1e9;
    for (const it of items) { const d = (it.x - pt.x) ** 2 + (it.y - pt.y) ** 2, lim = (it.r + 6) ** 2; if (d <= lim && d < bd) { bd = d; best = it; } }
    return best;
  };
  function showTip(it) {
    const tip = $('#tip'), st = D.stations[it.s];
    tip.textContent = '';
    const src = st.src || 'thr';
    const tt = el('div', 'tt', `${st.n}, ${st.st}`);
    const tags = [];
    if (src === 'asos' && st.code) tags.push(st.code);
    tags.push(srcLabel(src));
    if (st.por) tags.push(`since ${st.por}`);
    tt.appendChild(el('small', 'tsrc', tags.join(' \u00b7 ')));
    tip.appendChild(tt);
    const evs = it.evs.slice().sort((a, b) => (a.d < b.d ? 1 : a.d > b.d ? -1 : b.m - a.m));
    for (const e of evs.slice(0, 6)) {
      const r = el('div', 'tr'), l = el('span');
      const k = el('i', 'tk'); k.style.background = mcol(e.t); l.appendChild(k);
      l.appendChild(document.createTextNode(`${fmtDay(e.d)} ${TYPES[e.t].short} ${e.v}\u00b0`));
      if (e.prelim) {
        const pb = el('span', 'tprelim', 'Prelim');
        pb.title = prelimTip(e);
        l.appendChild(document.createTextNode(' '));
        l.appendChild(pb);
      }
      r.appendChild(l); r.appendChild(el('b', null, marginText(e)));
      tip.appendChild(r);
      const sub = (e.tie ? 'Ties the record: ' : 'Previously set: ') + prevText(e)
        + (e.prelim ? ` \u00b7 prelim obs code ${e.obs_t} vs. ${e.settled_t}` : '');
      tip.appendChild(el('div', 'tsub', sub));
    }
    if (evs.length > 6) tip.appendChild(el('div', 'tp', `${evs.length - 6} more in the list`));
    tip.style.display = 'block';
    placeTip(it.x, it.y, it.r);
  }
  function placeTip(x, y, r) {
    const tip = $('#tip'), wrap = $('#mapwrap'), w = tip.offsetWidth, h = tip.offsetHeight, W = wrap.clientWidth, H = wrap.clientHeight;
    let left = x + r + 10, top = y - h / 2;
    if (left + w > W - 6) left = x - r - 10 - w;
    left = Math.max(6, left); top = Math.max(6, Math.min(H - h - 6, top));
    tip.style.left = left + 'px'; tip.style.top = top + 'px';
  }
  const hideTip = () => { $('#tip').style.display = 'none'; };

  // ------------------------------------------------------------------------------------------------ legend
  function renderLegend() {
    const lg = $('#legend'), tab = $('#lgTab'), ts = typeSet();
    const on = S.legend && D;
    lg.hidden = !(on && !S.lgMin); tab.hidden = !(on && S.lgMin);
    if (lg.hidden) return;
    lg.textContent = '';
    const lt = el('div', 'lt'); lt.appendChild(el('span', null, 'Records Broken or Tied'));
    const mn = el('button', 'quiet', '−'); mn.type = 'button'; mn.title = 'Shrink the legend'; mn.setAttribute('aria-label', 'Shrink the legend');
    mn.addEventListener('click', () => { S.lgMin = true; try { localStorage.setItem('ntr-lgmin', '1'); } catch (e) { /* private mode */ } renderLegend(); });
    lt.appendChild(mn); lg.appendChild(lt);
    const lk = el('div', 'lk');
    for (const t of ORDER.filter((t) => ts.includes(t))) { const s = el('span'); s.appendChild(icon(t, 16, mcol(t))); s.appendChild(document.createTextNode(TYPES[t].label)); lk.appendChild(s); }
    lg.appendChild(lk);
    lg.appendChild(el('div', 'sztitle', 'Size: how far the old record was beaten (°F)'));
    const sz = el('div', 'sz'), szShape = ts.length === 1 ? TYPES[ts[0]].shape : 'up';
    SIZES.forEach((z, i) => {
      const d = el('div'), px = Math.round(z.r * 2.6), s = sv('svg', { width: px, height: px, viewBox: `0 0 ${px} ${px}`, class: 'ico', 'aria-hidden': 'true' });
      s.appendChild(sv('path', { d: shapePath(szShape, px / 2, px / 2, z.r), fill: i === 0 ? 'var(--surface)' : 'var(--muted)', stroke: 'var(--muted)', 'stroke-width': i === 0 ? 1.6 : 0.8, 'stroke-opacity': i === 0 ? 0.85 : 1, 'stroke-linejoin': 'round' }));
      d.appendChild(s); d.appendChild(document.createTextNode(z.lab)); sz.appendChild(d);
    });
    lg.appendChild(sz);
    if (S.values) lg.appendChild(el('div', 'sztitle', 'Numbers: the temperature that set the record'));
    if (hasBothSources() && S.source === 'all') lg.appendChild(el('div', 'sztitle', 'Outer ring: official ThreadEx long-record site'));
  }

  // ------------------------------------------------------------------------------------------------ PNG export: title band, the map as it is on screen, legend, credit band
  function paneCanvas(p) { const pane = map.getPane(p); return pane && pane.querySelector('canvas'); }
  function exportPng() {
    if (!D || !map) return;
    const r0 = $('#map').getBoundingClientRect(), W = Math.round(r0.width), H = Math.round(r0.height), sc = 2, HEAD = 56, FOOT = 46, dark = S.base === 'dark';
    const cv = document.createElement('canvas'); cv.width = W * sc; cv.height = (H + HEAD + FOOT) * sc;
    const c = cv.getContext('2d'); c.scale(sc, sc);
    c.fillStyle = '#1c2840'; c.fillRect(0, 0, W, HEAD);
    c.fillStyle = '#ffffff'; c.textBaseline = 'alphabetic'; c.textAlign = 'left';
    c.font = `700 19px ${FONT}`; c.fillText('Northeast Temperature Records', 14, 25);
    c.font = `500 13px ${FONT}`; c.fillStyle = 'rgba(255,255,255,0.85)';
    c.fillText(`${periodLabel()}  ·  ${sourceName()}  ·  ${typeSet().map((t) => TYPES[t].label + 's').join(', ')}  ·  data through ${fmtLong(D.through)}`, 14, 45);
    c.save(); c.beginPath(); c.rect(0, HEAD, W, H); c.clip();
    c.fillStyle = dark ? '#0d1721' : '#cfe0ec'; c.fillRect(0, HEAD, W, H);
    for (const cvs of [paneCanvas('base'), paneCanvas('bnd'), $('#mk')]) {
      if (!cvs) continue;
      const r = cvs.getBoundingClientRect();
      c.drawImage(cvs, r.left - r0.left, HEAD + r.top - r0.top, r.width, r.height);
    }
    if (S.legend) drawLegendOn(c, 10, HEAD + H - 10, dark);
    c.restore();
    c.fillStyle = '#1c2840'; c.fillRect(0, HEAD + H, W, FOOT);
    c.textBaseline = 'middle'; c.textAlign = 'left';
    c.fillStyle = '#ffffff'; c.font = `600 12.5px ${FONT}`; c.fillText(CREDIT, 12, HEAD + H + 15);
    c.fillStyle = 'rgba(255,255,255,0.75)'; c.font = `500 11px ${FONT}`;
    c.fillText('Records: NOAA ThreadEx & ASOS/AWOS via ACIS (preliminary data). Basemap: Natural Earth, US Census Bureau, GeoNames.', 12, HEAD + H + 33);
    cv.toBlob((b) => {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(b); a.download = `ne-temperature-records-${D.through}.png`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    }, 'image/png');
  }
  function drawLegendOn(c, x, yb, dark) {
    const bothSrc = hasBothSources() && S.source === 'all';
    const ts = ORDER.filter((t) => typeSet().includes(t)), pad = 10, rowH = 20, w = 272, h = pad * 2 + 20 + ts.length * rowH + 20 + 46 + (S.values ? 18 : 0) + (bothSrc ? 18 : 0);
    const y = yb - h;
    c.fillStyle = dark ? 'rgba(26,33,43,0.95)' : 'rgba(255,255,255,0.95)'; c.strokeStyle = dark ? '#2f3947' : '#d3d9e2'; c.lineWidth = 1;
    c.beginPath(); c.roundRect(x, y, w, h, 10); c.fill(); c.stroke();
    const ink = dark ? '#e8edf4' : '#1a2230', muted = dark ? '#9aa6b6' : '#5d6b7d';
    c.textBaseline = 'middle'; c.textAlign = 'left'; c.fillStyle = ink; c.font = `700 13px ${FONT}`; c.fillText('Records Broken or Tied', x + pad, y + pad + 8);
    let yy = y + pad + 20 + rowH / 2;
    for (const t of ts) {
      c.fillStyle = mcol(t); c.fill(new Path2D(shapePath(TYPES[t].shape, x + pad + 8, yy, 6.5)));
      c.fillStyle = ink; c.font = `500 12px ${FONT}`; c.fillText(TYPES[t].label, x + pad + 24, yy); yy += rowH;
    }
    c.fillStyle = muted; c.font = `500 11px ${FONT}`; c.fillText('Size: how far the old record was beaten (°F)', x + pad, yy + 4);
    let xx = x + pad + 8; const base = yy + 34;
    const szShape = ts.length === 1 ? TYPES[ts[0]].shape : 'up', tieFill = dark ? '#1a212b' : '#ffffff';
    SIZES.forEach((z, i) => {
      const r = z.r * 0.8, p = new Path2D(shapePath(szShape, xx, base - r - 4, r));
      if (i === 0) { c.lineJoin = 'round'; c.fillStyle = tieFill; c.fill(p); c.save(); c.globalAlpha = 0.85; c.lineWidth = 1.6; c.strokeStyle = muted; c.stroke(p); c.restore(); } else { c.fillStyle = muted; c.fill(p); }
      c.fillStyle = muted; c.font = `500 10.5px ${FONT}`; c.textAlign = 'center'; c.fillText(z.lab, xx, base + 6); xx += 42;
    });
    c.textAlign = 'left';
    let ly = base + 26;
    if (S.values) { c.fillStyle = muted; c.font = `500 11px ${FONT}`; c.fillText('Numbers: the temperature that set the record', x + pad, ly); ly += 18; }
    if (bothSrc) { c.fillStyle = muted; c.font = `500 11px ${FONT}`; c.fillText('Outer ring: official ThreadEx long-record site', x + pad, ly); }
  }

  // ------------------------------------------------------------------------------------------------ rendering and controls
  function render() {
    if (!D) return;
    hideTip();
    buildItems();
    renderTiles(); renderXtra(); renderChart(); renderTable(); renderLegend();
    BM.redraw();                                   // the place names step aside for the markers
    drawMarkers();
    saveHash();
  }
  function syncControls() {
    $('#selPeriod').value = S.period; $('#selType').value = S.type; $('#selSource').value = S.source; $('#selSort').value = S.sort;
    $('#ctlDay').hidden = S.period !== 'day';
    if (D && S.day) $('#selDay').value = S.day;
  }
  function setBase(k) {
    S.base = k === 'dark' ? 'dark' : 'light';
    $('#selBase').value = S.base;
    BM.set({ theme: S.base });
    drawMarkers(); renderLegend();
  }
  function setTheme(t) {
    S.theme = t === 'dark' ? 'dark' : 'light';
    document.body.classList.toggle('dark', S.theme === 'dark');
    $('#btnTheme').textContent = S.theme === 'dark' ? 'Light' : 'Dark';
    try { localStorage.setItem('ntr-theme', S.theme); } catch (e) { /* private mode */ }
    setBase(S.theme);
    if (D) { renderChart(); }
    saveHash();
  }
  function setScale(on) {
    S.scale = on;
    if (on && !scaleCtl) scaleCtl = L.control.scale({ metric: false, imperial: true, position: 'bottomright', maxWidth: 110 }).addTo(map);
    else if (!on && scaleCtl) { map.removeControl(scaleCtl); scaleCtl = null; }
  }

  // the address after # keeps the view: #period=7&type=hl&src=asos&day=2026-12-14&theme=dark&lat=42.5&lon=-73&zoom=6
  let hashTimer = 0;
  function saveHash() {
    clearTimeout(hashTimer);
    hashTimer = setTimeout(() => {
      if (!map) return;
      const c = map.getCenter(), p = new URLSearchParams();
      p.set('period', S.period); p.set('type', S.type);
      if (S.source !== 'all') p.set('src', S.source);
      if (S.period === 'day' && S.day) p.set('day', S.day);
      if (S.sort !== 'm') p.set('sort', S.sort);
      if (S.theme === 'dark') p.set('theme', 'dark');
      if (S.base !== S.theme) p.set('basemap', S.base);
      p.set('lat', c.lat.toFixed(3)); p.set('lon', c.lng.toFixed(3)); p.set('zoom', String(map.getZoom()));
      try { history.replaceState(null, '', '#' + p.toString()); } catch (e) { /* sandboxed frame */ }
    }, 250);
  }
  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1)), o = {};
    if (['1', '3', '7', '14', '30', '45', 'day'].includes(p.get('period'))) S.period = p.get('period');
    if (SETS[p.get('type')]) S.type = p.get('type');
    if (['all', 'thr', 'asos'].includes(p.get('src'))) S.source = p.get('src');
    if (/^\d{4}-\d{2}-\d{2}$/.test(p.get('day') || '')) S.day = p.get('day');
    if (['m', 'd', 'n'].includes(p.get('sort'))) S.sort = p.get('sort');
    if (p.get('theme') === 'dark' || p.get('theme') === 'light') o.theme = p.get('theme');
    if (p.get('basemap') === 'dark' || p.get('basemap') === 'light') o.base = p.get('basemap');
    const lat = parseFloat(p.get('lat')), lon = parseFloat(p.get('lon')), z = parseFloat(p.get('zoom'));
    if (isFinite(lat) && isFinite(lon) && isFinite(z)) o.view = [lat, lon, z];
    return o;
  }

  // ------------------------------------------------------------------------------------------------ pop-up panels and start
  function closePops() { document.querySelectorAll('.pop').forEach((p) => { p.hidden = true; }); $('#btnLayers').setAttribute('aria-expanded', 'false'); }
  function initMap(h) {
    map = L.map('map', { zoomControl: true, zoomSnap: 0.5, zoomDelta: 0.5, wheelPxPerZoomLevel: 90, zoomAnimation: false, fadeAnimation: false, markerZoomAnimation: false,
      minZoom: 5, maxZoom: 11, preferCanvas: true, attributionControl: true, worldCopyJump: false });
    for (const [n, z] of [['base', 200], ['bnd', 300]]) { const p = map.createPane(n); p.style.zIndex = z; p.style.pointerEvents = 'none'; }
    map.attributionControl.setPrefix(false);
    map.attributionControl.addAttribution(VECTOR_ATTR);
    BM.init(map);
    BM.reserve = reserve;
    BM.onDraw = () => { snapLabels(); drawMarkers(); };
    if (h.view) map.setView([h.view[0], h.view[1]], h.view[2]); else map.fitBounds([[38.3, -80.9], [47.6, -66.6]]);          // Erie to Downeast Maine, Cape May to the border
    map.setMaxBounds([[36.0, -83.0], [50.5, -60.0]]);
    setScale(S.scale);
    map.on('move zoom resize', drawMarkers);
    map.on('moveend', saveHash);
    map.on('mousemove', (e) => {
      const it = nearest(e.containerPoint);
      map.getContainer().style.cursor = it ? 'pointer' : '';
      if (it) { clearTimeout(tipTimer); showTip(it); } else hideTip();
    });
    map.on('mouseout', hideTip);
    map.on('movestart', hideTip);
    map.on('click', (e) => {
      const it = nearest(e.containerPoint);
      if (!it) { hideTip(); if (S.sel >= 0) setSel(-1); return; }
      showTip(it); clearTimeout(tipTimer); tipTimer = setTimeout(hideTip, 6000);        // a tap on a phone has no hover: the card stays a few seconds
      setSel(it.s === S.sel ? -1 : it.s, { scroll: true });
    });
  }

  function bind() {
    $('#selPeriod').addEventListener('change', (e) => { S.period = e.target.value; syncControls(); render(); });
    $('#selDay').addEventListener('change', (e) => { S.day = e.target.value; render(); });
    $('#selType').addEventListener('change', (e) => { S.type = e.target.value; render(); });
    $('#selSource').addEventListener('change', (e) => { S.source = e.target.value; render(); });
    $('#selSort').addEventListener('change', (e) => { S.sort = e.target.value; renderTable(); saveHash(); });
    $('#btnTheme').addEventListener('click', () => setTheme(S.theme === 'dark' ? 'light' : 'dark'));
    $('#btnLayers').addEventListener('click', () => { const p = $('#popLayers'), open = p.hidden; closePops(); p.hidden = !open; $('#btnLayers').setAttribute('aria-expanded', String(open)); });
    document.querySelectorAll('.popclose').forEach((b) => b.addEventListener('click', closePops));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closePops(); hideTip(); } });
    $('#selBase').addEventListener('change', (e) => { setBase(e.target.value); saveHash(); });
    $('#chkStates').addEventListener('change', (e) => { S.states = e.target.checked; BM.set({ states: S.states }); });
    $('#chkCounties').addEventListener('change', (e) => { S.counties = e.target.checked; BM.set({ counties: S.counties }); });
    $('#chkLabels').addEventListener('change', (e) => { S.labels = e.target.checked; BM.set({ labels: S.labels }); });
    $('#chkShore').addEventListener('change', (e) => { S.shore = e.target.checked; BM.set({ shore: S.shore }); });
    $('#chkGrat').addEventListener('change', (e) => { S.grat = e.target.checked; BM.set({ grat: S.grat }); });
    $('#chkScale').addEventListener('change', (e) => setScale(e.target.checked));
    $('#chkLegend').addEventListener('change', (e) => { S.legend = e.target.checked; renderLegend(); });
    $('#chkValues').addEventListener('change', (e) => { S.values = e.target.checked; BM.redraw(); drawMarkers(); renderLegend(); });
    $('#chkTies').addEventListener('change', (e) => { S.ties = e.target.checked; render(); });
    $('#lgTab').addEventListener('click', () => { S.lgMin = false; try { localStorage.setItem('ntr-lgmin', '0'); } catch (e) { /* private mode */ } renderLegend(); });
    $('#btnPng').addEventListener('click', exportPng);
    $('#btnPanel').addEventListener('click', () => {
      S.panel = !S.panel; $('#side').hidden = !S.panel; $('#btnPanel').setAttribute('aria-pressed', String(S.panel));
      map.invalidateSize(); drawMarkers(); BM.redraw();
    });
    const dlg = $('#dlgHelp');
    $('#btnHelp').addEventListener('click', () => (dlg.showModal ? dlg.showModal() : dlg.setAttribute('open', '')));
    $('#helpClose').addEventListener('click', () => (dlg.close ? dlg.close() : dlg.removeAttribute('open')));
    window.addEventListener('resize', () => { if (D) { renderChart(); drawMarkers(); } });
    if (window.ResizeObserver) new ResizeObserver(() => { if (D) renderChart(); }).observe($('#side'));
    document.addEventListener('pointerdown', (e) => { if (!e.target.closest('.pop') && !e.target.closest('#btnLayers')) closePops(); });
  }

  async function start() {
    const h = readHash();
    S.lgMin = window.innerWidth < 700;
    try { const v = localStorage.getItem('ntr-lgmin'); if (v === '1' || v === '0') S.lgMin = v === '1'; } catch (e) { /* private mode */ }
    let th = h.theme;
    try { th = th || localStorage.getItem('ntr-theme'); } catch (e) { /* private mode */ }
    if (window.matchMedia && window.innerWidth < 860) { S.panel = true; }
    S.theme = th === 'dark' ? 'dark' : 'light'; S.base = h.base || S.theme;
    document.body.classList.toggle('dark', S.theme === 'dark');
    $('#btnTheme').textContent = S.theme === 'dark' ? 'Light' : 'Dark';
    initMap(h);
    bind();
    BM.set({ states: S.states, counties: S.counties, labels: S.labels, shore: S.shore, grat: S.grat, theme: S.base, relief: false });
    $('#selBase').value = S.base;
    BM.load('basemap.json?v=' + window.BUILD);
    await loadData();
    if (D) {
      fillDays(); fillSources(); syncControls(); runInfo(); render();
    }
    window.__app = { S, get D() { return D; }, map, render, get items() { return items; }, exportPng };
    window.__ready = true;
  }
  start();
})();
