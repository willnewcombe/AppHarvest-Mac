'use strict';
if (!Array.prototype.at)
  Object.defineProperty(Array.prototype, 'at', {
    value: function (i) {
      return this[i < 0 ? this.length + i : i];
    },
  });
const $ = (id) => document.getElementById(id);
const paths = {
  priorities: 'M4 22V3m0 1c5-5 10 5 16 0v11c-6 5-11-5-16 0',
  acquisition: 'M2 4h20l-8 9v6l-4 2v-8z',
  countries: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  subscriptions: 'M3 9V4l3 3a8 8 0 0 1 14 2M21 15v5l-3-3a8 8 0 0 1-14-2M8 12l3 3 5-6',
  overview: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  apps: 'M3 8l9-5 9 5-9 5zM3 12l9 5 9-5M3 16l9 5 9-5',
  activity: 'M2 12h5l3-9 4 18 3-9h5',
  exports: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  settings: 'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7zM13 10h4v4h-4zM7 16h4v4H7z',
  sync: 'M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6m-5 5a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  down: 'M6 9l6 6 6-6',
  right: 'M9 6l6 6-6 6',
  back: 'M15 6l-6 6 6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  cash: 'M2 5h20v14H2zM5 9V8h1m12 8h1v-1M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  calendar: 'M4 5h16v16H4zM4 10h16M8 3v4m8-4v4',
  db: 'M3 6c0-5 18-5 18 0S3 11 3 6v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
  folder: 'M3 19V5h7l2 3h9v11z',
  graph: 'M4 20V9m5 11V4m6 16v-6m5 6V7',
  file: 'M5 3h9l5 5v13H5zM13 3v6h6M9 13h6m-6 4h6',
  copy: 'M9 9h12v12H9zM6 15H3V3h12v3',
  stop: 'M5 5h14v14H5z',
  alert: 'M12 3 2 21h20zM12 10v4m0 3v.25',
  check: 'M4 12l5 5L20 6',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
  key: 'M14 4a5 5 0 1 1-2 9l-7 7H3v-4l7-7a5 5 0 0 1 4-5M16 8v.1',
  guitar: 'M19 3l2 2-10 10-2-2zM12 11Q7 8 6 13Q0 14 5 19Q10 24 11 18Q16 17 13 12',
  thermo: 'M10 13V5a2 2 0 1 1 4 0v8a4 4 0 1 1-4 0M12 11v6M17 6h3m-3 4h2',
  radiator: 'M4 5h16v14H4zM8 5v14m4-14v14m4-14v14M6 19v2m12-2v2',
  torque: 'M14 8a5 5 0 0 0 2 2l5-4a6 6 0 0 1-7 8l-7 7-4-4 7-7a6 6 0 0 1 8-7z',
  mix: 'M8 3h8M10 3v7L4 20h16l-6-10V3M8 14h8',
  heart: 'M12 21 4 13C-3 5 7 0 12 7c5-7 15-2 8 6z',
  calc: 'M5 3h14v18H5zM8 7h8M9 12h.2m5.6 0h.2M9 16h.2m5.6 0h.2',
};
function icon(k, n = 17) {
  return `<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k] || paths.file}"/></svg>`;
}
function tile(k, c = '', n = 17) {
  return `<span class="tile ${c}">${icon(k, n)}</span>`;
}
function esc(x) {
  return String(x ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
const num = (x) => Number(x).toLocaleString('en-GB');
const clk = (t) => new Date(t * 1000).toLocaleTimeString('en-GB');
const stamp = (t) =>
  new Date(t * 1000).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
const fmt = (s, year = false) =>
  new Date(s + 'T12:00:00').toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    ...(year ? { year: 'numeric' } : {}),
  });
const size = (n) =>
  n > 1e6 ? (n / 1e6).toFixed(1) + ' MB' : n > 1e3 ? (n / 1e3).toFixed(1) + ' KB' : n + ' B';
const views = {
  priorities: 'Priorities',
  acquisition: 'Acquisition',
  countries: 'Countries',
  subscriptions: 'Subscriptions',
  overview: 'Overview',
  apps: 'My apps',
  activity: 'Sync centre',
  exports: 'Exports',
  settings: 'Settings',
};
const hints = {
  priorities: 'Choose an app and plan a measurable experiment',
  acquisition: 'From discovery to first download',
  countries: 'Demand and proceeds by App Store territory',
  subscriptions: 'Subscriber activity and renewal signals',
  overview: 'All apps',
  apps: 'Daily Sales and Trends reports',
  activity: 'Progress, analytics requests and report checks',
  exports: 'Files for ChatGPT and local analysis',
  settings: 'Connection, updates, AI tools and sync options',
};
let state = { apps: {}, days: {}, counts: {}, files: {}, byapp: {}, logs: [], recent: [], issues: [] };
let page = 'overview',
  app = '',
  days = 30,
  metric = 'money',
  curr = '',
  query = '',
  tab = 'analytics',
  last = '',
  start = '',
  closeTimer,
  noticeTimer,
  loaded = false,
  setupOpen = false,
  connected = true;
let readonly = true;

const send = (action, extra = {}) => {
  if (connected && window.webkit?.messageHandlers?.harvest)
    window.webkit.messageHandlers.harvest.postMessage(JSON.stringify({ action, ...extra }));
};
function toast(message) {
  clearTimeout(noticeTimer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  noticeTimer = setTimeout(() => ($('toast').hidden = true), 4900);
}
function fatal(message) {
  $('body').innerHTML =
    `<div class="box empty">${tile('alert', 'gold', 23)}<h2>AppHarvest needs attention</h2><p>${esc(message)}</p></div>`;
}
window.hostEnded = () => {
  connected = false;
  if (!state.fatal)
    fatal(
      'The local engine closed. Check ~/Library/Application Support/AppHarvest/Launch.log and reopen the app.',
    );
};
window.fromHost = (s) => receive(JSON.parse(atob(s)));
function receive(msg) {
  if (msg.quitForUpdate === true) {
    send('quitForUpdate');
    connected = false;
    return;
  }
  if (msg.insight) {
    acceptReport(msg);
    return;
  }
  if (msg.fatal) {
    state.fatal = msg.fatal;
    fatal(msg.fatal);
    return;
  }
  if (msg.startup) {
    $('body').textContent = msg.startup;
    return;
  }
  if (msg.notice) {
    toast(msg.notice);
    if (msg.notice.startsWith('Key saved')) {
      setupOpen = false;
      last = '';
    }
  }
  if (!msg.counts) {
    if (!loaded && msg.notice) $('body').textContent = msg.notice;
    return;
  }
  loaded = true;
  Object.assign(state, msg);
  if (!Object.keys(state.apps).includes(app)) app = '';
  render();
}
function btn(txt, act, ico, cl = '', disable = false) {
  return `<button class="btn ${cl}" data-act="${act}" ${disable ? 'disabled' : ''}>${ico ? icon(ico, 15) : ''}${esc(txt)}</button>`;
}
function go(txt, page) {
  return `<button class="link" data-go="${page}">${esc(txt)}${icon('arrow', 14)}</button>`;
}
function nav(k) {
  const badge = k === 'apps' ? Object.keys(state.apps).length : 0;
  const ready = k === 'settings' && state.update?.state === 'ready';
  const status =
    k === 'activity'
      ? syncBadge()
      : ready
        ? '<span class="badge updateReady" aria-label="Update ready" title="An update is ready to install when you quit">Update</span>'
        : badge
          ? `<span class="badge ${k === 'activity' ? 'warn' : ''}">${badge}</span>`
          : '';
  return `<button data-go="${k}" class="${k === page ? 'active' : ''}">${icon(k, 18)}${views[k]}${status}</button>`;
}
function select(id, label, options, current, ico) {
  return `<label class="select">${ico ? icon(ico, 15) : ''}${esc(label)}${icon('down', 13)}<select aria-label="${esc(label)}" id="${id}">${options.map(([key, val]) => `<option value="${esc(key)}" ${String(key) === String(current) ? 'selected' : ''}>${esc(val)}</option>`).join('')}</select></label>`;
}
function chip(t, c = '') {
  return `<span class="chip ${c}">${esc(t)}</span>`;
}
function swap(id, h) {
  let el = $(id);
  if (el._html !== h) {
    el.innerHTML = h;
    el._html = h;
  }
}
function alertBox(title, desc, action = '', warning = false, loading = false) {
  return `<div class="row notice ${warning ? 'yellow' : ''}">${loading ? '<i class="spin"></i>' : icon(warning ? 'alert' : 'clock', 19)}<div class="space"><b>${esc(title)}</b><small>${esc(desc)}</small></div>${action}</div>`;
}
function label(k) {
  let a = k.split('/');
  if (a[0] === 'sales')
    return [a[2], a[5], a[6]].filter(Boolean).join(' · ').replaceAll('_', ' ').toLowerCase();
  if (a[0] === 'finance') return 'Finance · ' + a.slice(2).join(' · ');
  if (k === 'apps') return 'App catalogue';
  if (k === 'sync') return 'Sync interrupted';
  if (k === 'sync/analytics') return 'Analytics check interrupted';
  if (state.apps[a[0]])
    return state.apps[a[0]].name + ' · ' + (a[1] === 'analytics' ? 'Analytics' : a.at(-1));
  return a[1] === 'analytics' ? 'App analytics' : 'Store data';
}
function dates() {
  let keys = Object.keys(state.days).sort();
  if (!keys.length && !asOf && !reportPages.includes(page)) return [];
  const lastDate = new Date(
    (asOf || keys.at(-1) || new Date().toISOString().slice(0, 10)) + 'T12:00:00Z',
  );
  return Array.from({ length: days }, (_, i) =>
    new Date(+lastDate - 86400000 * (days - 1 - i)).toISOString().slice(0, 10),
  );
}
const money = (x) =>
  curr && curr !== 'UNK'
    ? new Intl.NumberFormat('en-GB', { style: 'currency', currency: curr }).format(x)
    : num(x) + (curr ? ' ' + curr : '');
function currencies(ds) {
  let codes = new Set();
  for (let d of ds)
    for (let a of Object.values(state.days[d] || {}))
      for (let k of Object.keys(a)) if (k !== 'units') codes.add(k);
  let opts = [...codes].sort();
  if (!codes.has(curr)) curr = codes.has('GBP') ? 'GBP' : opts[0] || '';
  return opts;
}
function series(ds, key, id = '') {
  return ds.map((d) => {
    const daily = state.days[d];
    if (!daily) return null;
    return (id ? [daily[id]] : Object.values(daily)).reduce((s, v) => s + (v?.[key] || 0), 0);
  });
}
const sum = (a) => a.reduce((s, x) => s + (x || 0), 0);
function spark(a, color, css = 'mini') {
  if (!a.length || !a.some((x) => x)) return '';
  let lo = Math.min(0, ...a),
    hi = Math.max(0, ...a),
    path = '',
    prev = false;
  a.forEach((v, i) => {
    if (v !== null)
      path +=
        (prev ? 'L' : 'M') + (i * 100) / (a.length - 1) + ' ' + (29 - ((v - lo) * 26) / (hi - lo));
    prev = v !== null;
  });
  return `<svg class="${css}" viewBox="0 0 100 32" preserveAspectRatio="none"><path d="${path}" fill="none" stroke="${color}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>`;
}
let plot = null;
function graph(ds) {
  const vals = series(ds, metric === 'money' ? curr : 'units', app);
  if (!vals.length)
    return '<div class="empty"><p>Daily sales will appear here after your first download.</p></div>';
  const lo = Math.min(0, ...vals),
    hi = Math.max(0, ...vals) || 1,
    c = metric === 'money' ? '#00957e' : '#5079cc';
  const w = 550,
    h = 180,
    l = 58,
    r = 535,
    t = 13,
    b = 151;
  const px = (i) => l + ((r - l) * i) / (vals.length - 1),
    py = (v) => b - ((v - lo) * (b - t)) / (hi - lo);
  let line = '',
    fill = '',
    s = '',
    dots = '',
    open = false,
    from = 0;
  vals.forEach((v, i) => {
    if (v !== null) {
      if (!open) from = i;
      const seg = (open ? 'L' : 'M') + px(i) + ' ' + py(v);
      fill += seg;
      line += seg;
      open = true;
      if (vals.length <= 8 || (vals[i - 1] == null && vals[i + 1] == null) || i === vals.length - 1)
        dots += `<circle cx="${px(i)}" cy="${py(v)}" r="3.4" fill="${c}" stroke="white" stroke-width="1.4"/>`;
      if (vals[i + 1] == null) {
        fill += `L${px(i)} ${py(0)}L${px(from)} ${py(0)}Z`;
        open = false;
      }
    }
  });
  for (let i = 0; i <= 4; i++) {
    let v = lo + ((hi - lo) * i) / 4,
      y = py(v);
    let txt = Number(v.toFixed(2)).toLocaleString('en-GB', {
      notation: Math.abs(v) > 9999 ? 'compact' : 'standard',
    });
    s += `<path d="M${l} ${y}H${r}" stroke="#e4ebeb" stroke-dasharray="4 4"/><text x="${l - 9}" y="${y + 4}" text-anchor="end">${txt}</text>`;
  }
  for (let j = 0; j < 5; j++) {
    let i = Math.round(((vals.length - 1) * j) / 4);
    s += `<text x="${px(i)}" y="173" text-anchor="${j === 4 ? 'end' : j === 0 ? 'start' : 'middle'}">${fmt(ds[i])}</text>`;
  }
  plot = { ds, vals, px, py, w, l, r };
  return `<div class="graph" id="graph"><svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" font-size="11" fill="#6a8082"><defs><linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${c}" stop-opacity=".22"/><stop offset="100%" stop-color="${c}" stop-opacity=".015"/></linearGradient></defs>${s}<path d="${fill}" fill="url(#fade)"/><path d="${line}" stroke="${c}" fill="none" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>${dots}<g id="cursor"></g></svg><div class="chartTip" id="tip" hidden></div></div>`;
}
function chartPointer(e) {
  const el = $('graph');
  if (!el || !plot) return;
  const tip = $('tip'),
    cursor = $('cursor');
  if (!el.contains(e.target)) {
    tip.hidden = true;
    cursor.textContent = '';
    return;
  }
  const rect = el.getBoundingClientRect(),
    { ds, vals, px, py, w, l, r } = plot;
  let i = Math.round(
    Math.max(0, Math.min(1, (((e.clientX - rect.left) * w) / rect.width - l) / (r - l))) *
      (vals.length - 1),
  );
  const v = vals[i];
  tip.hidden = false;
  tip.innerHTML =
    fmt(ds[i], true) +
    '<b>' +
    (v === null ? 'No report' : metric === 'money' ? money(v) : num(v) + ' downloads') +
    '</b>';
  tip.style.left = Math.min(rect.width - tip.offsetWidth - 5, (px(i) * rect.width) / w + 9) + 'px';
  cursor.innerHTML = `<path d="M${px(i)} 13V151" stroke="#94b6b3" stroke-dasharray="3 3"/>${v !== null ? `<circle cx="${px(i)}" cy="${py(v)}" r="4.5" fill="#096" stroke="white" stroke-width="2"/>` : ''}`;
}
document.addEventListener('mousemove', chartPointer);
function appIcon(name) {
  let s = name.toLowerCase();
  const [k, c] = s.includes('guitar')
    ? ['guitar', 'purple']
    : s.includes('torque')
      ? ['torque', 'blue']
      : s.includes('radiator')
        ? ['radiator', 'coral']
        : s.includes('mix')
          ? ['mix', 'gold']
          : s.includes('life')
            ? ['heart', 'coral']
            : /(pt100|thermo|type k)/.test(s)
              ? ['thermo', '']
              : ['calc', 'ink'];
  return tile(k, c, 19);
}
function switcher(opts, active) {
  return (
    '<div class="switcher">' +
    opts
      .map(([k, v]) => `<button data-act="${k}" class="${k === active ? 'on' : ''}">${esc(v)}</button>`)
      .join('') +
    '</div>'
  );
}
function health() {
  const c = state.counts;
  const pairs = [
    ['Sales & trends', 'sales', 'graph', ''],
    ['Analytics', 'analytics', 'activity', 'blue'],
    ['Financial reports', 'finance', 'cash', 'purple'],
    ['Store data', 'catalog', 'apps', 'gold'],
  ];
  return `<div class="box pad"><div class="row between"><h2>Local archive</h2>${icon('db')}</div><div class="health">${pairs.map(([name, k, ico, col]) => `<div>${tile(ico, col, 16)}${name}<strong>${num(c[k] || 0)}</strong></div>`).join('')}</div><div class="row between rule"><span class="small">${reviewCount() ? num(reviewCount()) + ' to review' : 'Saved sources'}</span>${go('Sync centre', 'activity')}</div></div>`;
}
function overview(ds) {
  const cash = series(ds, curr, app),
    units = series(ds, 'units', app),
    valid = ds.filter((d) => d in state.days).length;
  const count = Object.keys(state.apps).length;
  function card(k, c, name, val, foot, extra) {
    return `<div class="box metric"><div class="metricLabel">${tile(k, c, 16)}${name}</div><div class="big">${esc(val)}</div><small>${esc(foot)}</small>${extra}</div>`;
  }
  return `<div class="vstack">
 ${app ? `<div class="row between">${go('All apps', 'apps')}<small>${esc(state.apps[app].bundle)} · ID ${esc(app)}</small></div>` : ''}
 <div class="stats">
 ${card('cash', '', 'Est. proceeds', valid && curr ? money(sum(cash)) : '–', curr ? curr + ' only · before expenses' : 'No proceeds reported', curr && money(sum(cash)).length < 11 ? spark(cash, '#059e85') : '')}
 ${card('exports', 'blue', 'App downloads', valid ? num(sum(units)) : '–', 'Excludes updates & redownloads', spark(units, '#628ae3'))}
 ${card('calendar', 'purple', 'Daily coverage', valid + ' / ' + days, 'Days with sales reports', `<div class="bar" style="position:absolute;right:16px;width:30%;top:54px;background:#efecf9"><div style="background:#9778d9;width:${(valid * 100) / days}%"></div></div>`)}
 </div>
 <div class="grid"><div class="box"><div class="row between head"><h2>Daily trends</h2>${switcher(
   [
     ['money', 'Proceeds'],
     ['units', 'Downloads'],
   ],
   metric,
 )}</div>
 ${graph(ds)}<div class="legend"><span class="dot" style="background:${metric === 'money' ? '#00957e' : '#5079cc'}"></span>${metric === 'money' ? 'Est. proceeds' + (curr ? ' (' + esc(curr) + ')' : '') : 'App downloads'}<span class="space"></span>${ds.length ? fmt(ds[0]) + ' – ' + fmt(ds.at(-1), true) : ''}</div></div>${health()}</div>
 ${app ? `<div class="box pad"><h2>App details</h2><p class="compact">Primary locale · ${esc(state.apps[app].locale)} &nbsp; / &nbsp; Analytics segments saved · ${num(state.byapp[app] || 0)}</p>${appSyncInfo(app)}</div>` : `<div class="box"><div class="row between head"><h2>Top apps</h2>${go('View all ' + count, 'apps')}</div>${appTable(ds, true)}</div>`}
 </div>`;
}
function appTable(ds, short = false) {
  let items = Object.entries(state.apps).map(([id, a]) => ({
    ...a,
    id,
    units: series(ds, 'units', id),
    cash: series(ds, curr, id),
  }));
  if (ds.some((d) => state.days[d]?.other))
    items.push({
      id: 'other',
      name: 'Unmatched products',
      units: series(ds, 'units', 'other'),
      cash: series(ds, curr, 'other'),
    });
  items.sort(
    (a, b) => sum(b.cash) - sum(a.cash) || sum(b.units) - sum(a.units) || a.name.localeCompare(b.name),
  );
  items = items.filter(
    (a) => short || [a.name, a.bundle, a.id].join(' ').toLowerCase().includes(query.toLowerCase()),
  );
  if (!items.length) return '<p class="empty">No matching apps.</p>';
  if (short) items = items.slice(0, 5);
  return `<table><thead><tr><th>App</th><th class="right">Downloads</th><th class="trendCol right">Trend</th><th class="right">Est. proceeds</th><th></th></tr></thead><tbody>${items.map((a) => `<tr ${a.id === 'other' ? '' : `data-go="overview" data-app="${esc(a.id)}" tabindex="0"`}><td><div class="row">${appIcon(a.name)}<div><span class="appname">${esc(a.name)}</span>${short ? '' : `<small>${esc(a.bundle || a.id)}</small>`}</div></div></td><td class="right">${ds.length ? num(sum(a.units)) : '–'}</td><td class="trendCol right">${spark(a.units, '#329c91', 'trend') || '–'}</td><td class="right cash">${curr ? money(sum(a.cash)) : '–'}</td><td class="right dim">${a.id === 'other' ? '' : icon('right', 14)}</td></tr>`).join('')}</tbody></table>`;
}
const docs = {
  'Start-here.txt': 'Analysis instructions and cautions',
  'Apps.csv': 'Portfolio names and app IDs',
  'Sales.csv': 'Units and estimated proceeds by period',
  'Finance.csv': 'Fiscal periods and final proceeds',
  'Analytics.csv': 'Selected daily engagement and usage metrics',
  'Coverage.csv': 'Available report types and date ranges',
  'Reviews.csv': 'Monthly rating counts for written reviews',
  'Releases.csv': 'Versions and store status',
};
function exportsPage() {
  const f = state.files,
    has = Object.keys(docs).some((x) => f[x]),
    db = f['Portfolio.duckdb'];
  return `<div class="vstack"><div class="box pad"><div class="row between"><h2>Share with ChatGPT</h2>${btn('Open Share folder', 'show:share', 'folder', 'primary', !has)}</div><p class="compact">Drag the files you want into a chat. Start with the instructions, sales and coverage.</p><p class="minor">These files can contain sensitive commercial data. Review them before sharing. Keys, individual subscriber IDs, raw review text and tester feedback stay out of this folder.</p></div>
 <div class="box files">${Object.entries(docs)
   .map(
     ([k, v]) =>
       `<div class="row">${tile('file', k.endsWith('.txt') ? 'purple' : '')}<div class="space"><b>${k}</b><small style="display:block">${v}</small></div><small class="right">${f[k] ? size(f[k][0]) + ' · ' + stamp(f[k][1]) : 'Not built'}</small>${btn('Reveal', 'show:' + k, 'folder', 'slim', !f[k])}</div>`,
   )
   .join('')}</div>
 <div class="box pad"><div class="row between"><h2>Private archive</h2>${btn('Show database', 'show:database', 'db', 'slim', !db)}</div><p class="compact">${db ? 'Portfolio.duckdb · ' + size(db[0]) + ' · ' + stamp(db[1]) : 'Run a sync or rebuild your exports to create Portfolio.duckdb.'}</p><p class="minor">The database and raw files may include sensitive fields. Give local agents read-only access only when needed.</p><div class="row rule">${btn('Rebuild exports', 'export', 'sync', '', state.busy || !state.recent.length)}${btn('Reveal import log', 'show:errors', 'file', '', !f['Import-errors.csv'])}</div></div></div>`;
}
function updatePanel() {
  const u = state.update;
  if (!u) return '';
  const working = ['checking', 'building'].includes(u.state);
  const ready = u.state === 'ready';
  const status = {
    checking: 'Checking GitHub',
    building: 'Preparing ' + (u.available || 'update'),
    ready: (u.available || 'Update') + ' ready',
    current: 'Up to date',
    error: 'Needs attention',
    unmanaged: 'Local build',
    installed: 'Updated',
  }[u.state];
  const tone =
    u.state === 'error' ? 'yellow' : ready || ['current', 'installed'].includes(u.state) ? '' : 'grey';
  const when = u.checked ? `<small>Last checked ${esc(stamp(u.checked))}</small>` : '';
  const check = !u.managed
    ? ''
    : ready
      ? btn('Restart & update', 'updateRestart', 'sync', 'primary', state.busy)
      : btn(u.state === 'error' ? 'Retry' : 'Check now', 'updateCheck', 'sync', '', working);
  return `<div class="row between setting">
    <div role="status">
      <div class="row wrap"><h2>AppHarvest ${esc(u.version)}</h2>${working ? '<i class="spin"></i>' : ''}${status ? chip(status, tone) : ''}</div>
      ${u.message ? `<p>${esc(u.message)}</p>` : ''}
      ${when}
    </div>${check}
  </div>${
    u.managed
      ? `
  <div class="row between setting">
    <div><h3><label for="updateAuto">Automatic updates</label></h3>
    <p>Check GitHub for new versions of AppHarvest at launch. Updates install when you quit, including any you find with <b>Check now</b>.</p></div>
    <input id="updateAuto" type="checkbox" ${u.enabled ? 'checked' : ''}>
  </div>`
      : ''
  }`;
}
function mcpPanel() {
  return `<div class="box" id="mcp" hidden>
    <div class="row between setting">
      <div>
        <div class="row wrap"><h2><label for="mcpToggle">Allow local AI tools</label></h2><span id="mcpState"></span></div>
        <p id="mcpScope">Give AI apps on this Mac read-only summaries of your apps, sales, acquisition, subscriptions, countries and sync status. These tools can’t change data, start a sync or access your private key or raw reports.</p>
        <p id="mcpPrivacy"><b>Summaries include commercial figures.</b> Your AI app may send them to its provider.</p>
        <small id="mcpMessage" role="status"></small>
      </div>
      <input id="mcpToggle" type="checkbox" aria-describedby="mcpScope mcpPrivacy mcpMessage">
    </div>
    <div id="mcpSetup" hidden>
      <div class="row between setting">
        <div><h3>Codex</h3><p>If you have the Codex CLI, paste the copied command into Terminal, press Return and reopen Codex.</p></div>
        ${btn('Copy Codex command', 'mcpCopy:codex', 'copy')}
      </div>
      <div class="row between setting">
        <div><h3>Other AI apps</h3><p>If your app supports local MCP and uses <b>mcpServers</b>, paste the copied JSON into its MCP settings. If you already use other servers, add just the <b>appharvest</b> entry.</p></div>
        ${btn('Copy setup', 'mcpCopy:json', 'copy')}
      </div>
    </div>
  </div>`;
}
function refreshMcp() {
  const m = state.mcp;
  $('mcp').hidden = !m;
  if (!m) return;
  const enabled = m.enabled === true;
  const available = m.available === true;
  $('mcpToggle').checked = enabled;
  $('mcpToggle').disabled = !available && !enabled;
  $('mcpSetup').hidden = !enabled || !available;
  $('mcpMessage').textContent = m.message || '';
  swap(
    'mcpState',
    !available ? chip('MCP unavailable', 'yellow') : enabled ? chip('MCP on') : chip('MCP off', 'grey'),
  );
}
function settings() {
  return `<div class="vstack"><div class="box">
 <div class="row between setting"><div><h2>App Store Connect</h2><p>${state.key ? 'Saved team key ending in ' + esc(state.key) + ' · macOS Keychain' : 'Connect once, then sync whenever you choose.'}</p></div>${state.key ? btn(setupOpen ? 'Cancel' : 'Change key', 'editKey', 'key') : ''}</div>
 ${setupOpen || !state.key ? `<div class="setting"><p><b>1. Find your team key.</b> In App Store Connect, open Users and Access → Integrations → App Store Connect API → Team Keys. Copy the Issuer ID and the Key ID for the same key.</p>
 <p><b>2. Find your vendor number.</b> Look beside your organisation in Payments and Financial Reports. Separate multiple numbers with commas.</p>
 <p><b>3. Choose the matching .p8 file.</b> The Mac file picker saves the key to Keychain. Keep a secure backup of the original.</p>
 <details class="keyHelp"><summary>Which permissions do I need?</summary><p>A Sales and Reports team key can read sales and existing analytics. Some app lists, financial data and other reports may be unavailable. An Admin can create new analytics requests. Leave read-only sync on for everyday use.</p></details><div class="formgrid"><label class="field">Issuer ID<input id="issuer" autocomplete="off" spellcheck="false" placeholder="Team issuer UUID"></label><label class="field">Key ID<input id="kid" autocomplete="off" spellcheck="false"></label><label class="field">Vendor numbers<input id="vendors" autocomplete="off" placeholder="Comma separated"></label></div><div class="row between">${btn('Choose .p8 and save', 'save', 'key', 'primary')}${btn('Apple team keys', 'show:apple', 'arrow', 'slim')}</div></div>` : ''}
 <div class="row between setting"><div><h3>Read-only sync</h3><p>On each launch, only download existing reports. Turn off to allow requests for new analytics snapshots and ongoing reports with an Admin key. Your Apple key keeps its original permissions.</p></div><input id="readonly" aria-label="Read-only sync" type="checkbox"></div>
 </div><div class="box" id="updates"></div>
 ${mcpPanel()}
 <div class="box"><div class="setting"><h2>Sync options</h2><p>Runs only when you start it. Closing the window lets an active download finish.</p></div>
 <div class="row between setting"><div><h3>Quick sync</h3><p>Check sales history, analytics and the latest 13 finance periods.</p></div>${btn('Quick sync', 'quick', 'sync')}</div>
 <div class="row between setting"><div><h3>Full sync</h3><p>Also check older financial reports, app metadata, reviews, builds and specialist reports. The first pass can take over an hour.</p></div>${btn('Full sync', 'full', 'sync')}</div></div>
 <div class="box row between pad"><div><h3>Local archive</h3><p class="compact">~/AppHarvest Data</p></div>${btn('Open data folder', 'show:archive', 'folder')}</div></div>`;
}
// Keep the key form mounted when sync or update progress changes.
function refreshSettings() {
  swap('updates', updatePanel());
  refreshMcp();
  if ($('updateAuto')) $('updateAuto').checked = state.update.enabled;
  $('readonly').checked = readonly;
  $('readonly').disabled = !!state.busy;
  for (const button of $('body').querySelectorAll('[data-act]')) {
    const action = button.dataset.act;
    if (['editKey', 'save'].includes(action)) button.disabled = !!state.busy;
    if (['quick', 'full'].includes(action)) button.disabled = state.busy || !state.key;
    if (action === 'show:archive') button.disabled = !state.recent.length;
  }
}
function render() {
  const ds = dates(),
    options = currencies(ds);
  swap(
    'nav',
    ['overview', 'apps', 'priorities'].map(nav).join('') +
      '<div class="navGroup">Performance</div>' +
      reportPages.map(nav).join('') +
      '<div class="navGroup">Archive</div>' +
      ['activity', 'exports'].map(nav).join(''),
  );
  swap('bottom', nav('settings'));
  swap('local', syncSidebar());
  $('title').textContent = page === 'overview' && app ? state.apps[app].name : views[page];
  $('subtitle').textContent =
    page === 'overview'
      ? (app ? 'Daily Sales and Trends' : Object.keys(state.apps).length + ' apps') +
        (ds.length ? '  ·  Through ' + fmt(ds.at(-1), true) : '')
      : hints[page];
  const range = ['overview', 'apps', 'priorities', ...reportPages].includes(page);
  const period = range
    ? select(
        'range',
        days + ' days',
        [7, 30, 90, 365].map((n) => [n, n + ' days']),
        days,
        'calendar',
      )
    : '';
  const currency =
    range && !['acquisition', 'subscriptions'].includes(page) && options.length > 1
      ? select(
          'curr',
          curr,
          options.map((c) => [c, c]),
          curr,
        )
      : '';
  const sync = state.busy
    ? page === 'activity'
      ? stopControl() || chip(state.stage === 'Exporting' ? 'Exporting' : 'Syncing')
      : '<button class="btn" data-go="activity"><i class="spin"></i>Syncing</button>'
    : !state.key
      ? btn('Connect', 'setup', 'key', 'primary')
      : `<div class="split">${btn('Sync now', 'full', 'sync', 'primary')}<button class="btn primary" data-act="menu" aria-label="More sync options">${icon('down', 15)}</button></div>`;
  swap('controls', currency + period + sync);
  swap('banner', syncBanner());
  swap('filters', range ? filters(ds) : '');
  const hash = [page, app, setupOpen, state.key, state.busy, readonly].join('/');
  if (last === hash && page === 'apps' && $('query')) {
    swap('allApps', appTable(ds));
    return;
  }
  let body = '';
  if (page === 'overview') body = overview(ds);
  if (reportPages.includes(page)) body = deepView(ds);
  if (page === 'priorities') body = priorityView(ds);
  if (page === 'apps')
    body = `<div class="box"><div class="row between head"><h2>All apps</h2><div class="search"><input id="query" type="search" placeholder="Search apps" value="${esc(query)}" aria-label="Search apps"></div></div><div id="allApps">${appTable(ds)}</div></div>`;
  if (page === 'activity')
    body =
      '<div class="vstack"><div id="runCard"></div><div class="box"><div class="runTabs" id="runTabs"></div><div id="runView"></div></div></div>';
  if (page === 'exports') body = exportsPage();
  if (page === 'settings') body = settings();
  if (['overview', 'apps'].includes(page))
    body += `<p class="minor">Uses downloaded daily reports only. Gaps indicate missing days. App downloads count positive new app units. Proceeds include refunds and stay in the selected currency.${state.skipped ? ' ' + num(state.skipped) + ' unreadable items skipped.' : ''}</p>`;
  if (!state.apps || !Object.keys(state.apps).length) {
    if (range && !ds.length && !reportPages.includes(page))
      body = `<div class="box empty">${tile('apps', '', 25)}<h2>Your portfolio starts here</h2><p>${state.key ? 'Use Sync now to collect your apps, sales history and available reports.' : 'Connect your App Store Connect team key to compare downloads, proceeds and subscriptions across your apps. Your reports stay on this Mac.'}</p>${btn(state.key ? 'Start full sync' : 'Set up AppHarvest', state.key ? 'full' : 'setup', 'sync', 'primary', state.busy)}</div>`;
  }
  swap('body', body);
  if (page === 'settings') refreshSettings();
  if (page === 'activity') refreshSync();
  last = hash;
}
function navigate(k, id = '', keepTab = false) {
  page = k;
  app = reportPages.includes(k) ? id || app : id;
  query = '';
  last = '';
  setupOpen = false;
  if (k === 'activity' && !keepTab) {
    tab = 'analytics';
    syncFilter = 'all';
    openSyncApp = '';
  }
  render();
  $('workspace').scrollTop = 0;
}
function menu(el) {
  const p = $('pop'),
    r = el.getBoundingClientRect();
  p.innerHTML =
    [
      ['full', 'Full sync', 'Sales, analytics, finance and store data'],
      ['quick', 'Quick sync', 'Sales, analytics and recent finance'],
      ['analytics', 'Check analytics', 'Read-only check of existing requests'],
      ['export', 'Rebuild exports', 'Use saved files only'],
    ]
      .map(
        ([k, title, d]) =>
          `<button data-act="${k}">${icon(k === 'export' ? 'exports' : 'sync')}<span>${title}<small>${d}</small></span></button>`,
      )
      .join('') +
    `<button data-go="settings">${icon('settings')}${readonly ? 'Read-only sync' : 'Analytics requests enabled'}</button>`;
  p.style.top = r.bottom + 7 + 'px';
  p.style.right = window.innerWidth - r.right + 'px';
  p.hidden = false;
}
document.addEventListener('click', (e) => {
  let el = e.target.closest('[data-go],[data-act]');
  const visible = !$('pop').hidden;
  $('pop').hidden = true;
  if (!el || el.disabled || !loaded) return;
  const { go, act, app: id } = el.dataset;
  if (go) {
    navigate(go, id);
    return;
  }
  if (handleInsightAction(act, el) || syncAction(act, el)) return;
  if (act === 'menu') {
    if (!visible) menu(el);
    return;
  }
  if (act === 'setup') {
    navigate('settings');
    return;
  }
  if (act === 'updateCheck' || act === 'updateRestart') {
    send(act);
    return;
  }
  if (act === 'mcpCopy:json' || act === 'mcpCopy:codex') {
    if (state.mcp?.enabled && state.mcp.available) send('mcpCopy', { kind: act.split(':')[1] });
    return;
  }
  if (act === 'editKey') {
    setupOpen = !setupOpen;
    render();
    return;
  }
  if (act === 'save') {
    const obj = {};
    for (let k of ['issuer', 'kid', 'vendors']) {
      obj[k] = $(k).value.trim();
      if (!obj[k]) {
        $(k).focus();
        toast('Enter all three fields before selecting a key.');
        return;
      }
    }
    send('setup', obj);
    return;
  }
  if (act.startsWith('show:')) {
    send('show', { file: act.slice(5) });
    return;
  }
  if (['full', 'quick', 'export', 'analytics'].includes(act)) {
    if (!state.busy) {
      send('run', { mode: act, readOnly: act === 'analytics' || readonly });
      toast(
        act === 'analytics'
          ? 'Checking existing analytics requests…'
          : act === 'export'
            ? 'Rebuilding local exports…'
            : 'Starting ' + act + ' sync…',
      );
    }
    return;
  }
  if (act === 'stop') {
    send('stop');
    return;
  }
  if (['units', 'money'].includes(act)) metric = act;
  render();
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'query') {
    query = e.target.value;
    swap('allApps', appTable(dates()));
  }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'mcpToggle') {
    send('mcpToggle', { enabled: e.target.checked });
    return;
  }
  if (e.target.id === 'updateAuto') {
    send('updateAuto', { enabled: e.target.checked });
    return;
  }
  if (e.target.id === 'scope') app = e.target.value;
  if (e.target.id === 'asOf') asOf = e.target.value;
  if (e.target.id === 'range') days = Number(e.target.value);
  if (e.target.id === 'curr') curr = e.target.value;
  if (e.target.id === 'readonly') {
    readonly = e.target.checked;
  }
  render();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') $('pop').hidden = true;
  if (e.key === 'Enter' && e.target.matches('tr[data-go]')) e.target.click();
});
window.addEventListener('resize', () => ($('pop').hidden = true));
send('init');
setInterval(() => {
  if (connected && !document.hidden) send(loaded ? 'poll' : 'init');
}, 3000);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) send('init');
});
