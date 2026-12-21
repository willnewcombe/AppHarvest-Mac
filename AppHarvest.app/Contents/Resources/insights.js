'use strict';
const reportPages = ['acquisition', 'countries', 'subscriptions'];
const reportCache = new Map();
let asOf = '',
  objective = 'earn',
  chosen = '',
  hours = 4,
  rate = 25,
  months = 6,
  brief = '';
function isoOffset(d, n) {
  return new Date(+new Date(d + 'T12:00:00Z') + 86400000 * n).toISOString().slice(0, 10);
}
function filters(ds) {
  if (!ds.length) return '';
  const items = [
    ['', 'All apps'],
    ...Object.entries(state.apps)
      .map(([id, v]) => [id, v.name])
      .sort((a, b) => a[1].localeCompare(b[1])),
  ];
  const scope = reportPages.includes(page)
    ? select('scope', state.apps[app]?.name || 'All apps', items, app, 'apps')
    : '';
  const shortcuts =
    page === 'overview' && app
      ? reportPages
          .map(
            (k) =>
              `<button class="jump" data-go="${k}" data-app="${esc(app)}">${icon(k, 15)}${views[k]}</button>`,
          )
          .join('')
      : '';
  const now = new Date().toLocaleDateString('sv-SE');
  const date = `<label class="date"><small>Ending</small><input type="date" aria-label="Period end" id="asOf" value="${esc(ds.at(-1))}" min="2008-07-01" max="${esc(now)}"></label>`;
  if (page === 'overview' && !app && !asOf) return '';
  return `<div class="toolrow">${scope}${shortcuts}${page === 'priorities' ? '<small>Compare your apps over the same period</small>' : ''}<div class="space"></div>${asOf ? '<button class="link" data-act="latest">Latest</button>' : ''}${date}</div>`;
}
function askReport(section, ds, which = app) {
  const db = state.files['Portfolio.duckdb'];
  if (!db) return { status: 'missing' };
  if (!ds.length) return { status: 'nodates' };
  const args = {
    section,
    start: ds[0],
    end: ds.at(-1),
    app: which,
    currency: section === 'countries' ? curr : '',
  };
  const request = JSON.stringify([args, db]);
  if (!reportCache.has(request)) {
    if (reportCache.size > 32) reportCache.delete(reportCache.keys().next().value);
    reportCache.set(request, { status: 'pending', since: Date.now() });
    send('insight', { ...args, request });
  }
  const data = reportCache.get(request);
  if (data.status === 'pending' && Date.now() - data.since > 60000)
    return { status: 'error', reason: 'Timeout' };
  return data;
}
function acceptReport(msg) {
  if (!reportCache.has(msg.request)) return;
  reportCache.set(msg.request, msg.insight);
  if (reportPages.includes(page) || page === 'priorities') render();
}
function exportStamp() {
  const file = state.files['Portfolio.duckdb'];
  return file
    ? `<div class="row between rule"><small>Local database · built ${stamp(file[1])}. ${state.busy ? 'This view refreshes after export.' : ''}</small>${go('View exports', 'exports')}</div>`
    : '';
}
function deepView(ds) {
  const data = askReport(page, ds);
  if (data.status === 'missing')
    return `<div class="box empty">${tile('db', '', 23)}<h2>Waiting for the first export</h2><p>${state.busy ? 'You can explore the daily sales overview now. The completed sync will build the database for this view.' : 'Build the database from your local archive. If there are no files yet, run a sync first.'}</p>${btn('Rebuild exports', 'export', 'db', 'primary', state.busy || !state.recent.length)}</div>`;
  if (data.status === 'pending')
    return '<div class="box intro"><i class="spin"></i> Reading your local reports…</div>';
  if (data.status !== 'ok')
    return `<div class="box empty">${tile('alert', 'gold')}<h2>Could not read these reports</h2><p>${esc(data.reason)}. Rebuild exports after the sync finishes or check Launch.log in the AppHarvest support folder.</p>${btn('Try again', 'retryReport', 'sync')}</div>`;
  const html = {
    acquisition: acquisitionView,
    countries: countriesView,
    subscriptions: subscriptionsView,
  }[page](data.value);
  return html + exportStamp();
}
function evaluateApps(ds, source) {
  const activeDays = ds.filter((d) => state.days[d]);
  const gaps = new Set(state.incompleteDays || []);
  const pairs = activeDays.filter(
    (d) => !gaps.has(d) && !gaps.has(isoOffset(d, -ds.length)) && state.days[isoOffset(d, -ds.length)],
  );
  const before = pairs.map((d) => isoOffset(d, -ds.length));
  const enough = pairs.length >= Math.ceil(0.8 * ds.length) && !state.skipped;
  const rows = Object.entries(state.apps).map(([id, a]) => {
    const cash = series(ds, curr, id),
      qty = series(ds, 'units', id);
    const rev = curr && activeDays.length ? sum(cash) : null;
    const downloads = activeDays.length ? sum(qty) : null;
    const delta = (key) => sum(series(pairs, key, id)) - sum(series(before, key, id));
    const gain = enough && curr ? delta(curr) : null;
    const move = enough ? delta('units') : null;
    const ac = source?.apps?.[id];
    const views = ac?.pairedViews ?? null,
      first = ac?.pairedFirst ?? null;
    const yieldPct = views > 0 && first !== null ? (100 * first) / views : null;
    return {
      id,
      name: a.name,
      rev,
      downloads,
      gain,
      move,
      cash,
      qty,
      views,
      first,
      yieldPct,
      matched: ac?.matched || 0,
    };
  });
  const basis = { earn: 'rev', demand: enough ? 'move' : 'downloads', listing: 'views' }[objective];
  rows.sort(
    (a, b) =>
      (b[basis] ?? -Infinity) - (a[basis] ?? -Infinity) ||
      (b.downloads || 0) - (a.downloads || 0) ||
      a.name.localeCompare(b.name),
  );
  return {
    rows,
    comparable: enough,
    count: pairs.length,
    covered: activeDays.filter((d) => !gaps.has(d)).length,
  };
}
function signed(x, monetary = false) {
  if (x === null) return '–';
  const abs = monetary ? money(Math.abs(x)) : num(Math.abs(x));
  return (x > 0 ? '+' : x < 0 ? '−' : '') + abs;
}
function pctText(x) {
  return x === null ? '–' : x.toFixed(1) + '%';
}
function valueCell(x, monetary = false) {
  return `<span class="${x > 0 ? 'movUp' : x < 0 ? 'movDown' : 'dim'}">${esc(signed(x, monetary))}</span>`;
}
function pitch(r, b) {
  const cash =
    r.rev === null ? 'No proceeds figure is available' : money(r.rev) + ' in estimated proceeds';
  const common = r.downloads === null ? 'No daily sales coverage' : num(r.downloads) + ' new downloads';
  if (objective === 'listing') {
    if (!r.views)
      return [
        'Check acquisition coverage',
        'No matched product page views for this selection. Check the report dates before planning a test.',
        'acquisition',
      ];
    const evidence =
      r.first === null
        ? 'Page-attributed first downloads are unavailable.'
        : num(r.first) +
          ' first downloads came via the page (' +
          pctText(r.yieldPct) +
          ' per-view yield).';
    return [
      'Test the first screenshot',
      num(r.views) +
        ' product page views on ' +
        num(r.matched) +
        ' matched days. ' +
        evidence +
        ' Compare one new screenshot with the original, keeping the price and description fixed.',
      'acquisition',
    ];
  }
  if (objective === 'demand') {
    const demand = b.comparable
      ? signed(r.move) + ' new downloads versus the preceding period on matched dates.'
      : common + '. No reliable previous-period comparison.';
    if (!r.downloads && !(r.move < 0))
      return [
        'Check visibility first',
        demand + ' Look at impressions and search traffic before committing development time.',
        'acquisition',
      ];
    if (r.move < 0)
      return [
        'Find where demand fell',
        demand +
          ' Check whether fewer impressions or fewer first downloads per page view explain the drop.',
        'acquisition',
      ];
    return [
      'Find the source of demand',
      demand +
        ' Check which territory drove volume, then try one localised listing and track first downloads there.',
      'countries',
    ];
  }
  if (r.rev === null || r.rev <= 0)
    return [
      'Check how people pay',
      common + '. Check the pricing model, paid units and refunds before budgeting a feature.',
      'countries',
    ];
  if (r.gain !== null && r.gain < 0)
    return [
      'Investigate the decline',
      cash +
        ', down ' +
        money(-r.gain) +
        ' on matched dates. Check markets and renewal events before changing the product.',
      'countries',
    ];
  return [
    'Protect existing earnings',
    cash +
      ' across ' +
      b.covered +
      ' reported days. Check whether repeat sales or first downloads sustain this income before estimating the value of an update.',
    'subscriptions',
  ];
}
function hurdle(r, covered) {
  const monthly = (hours * rate) / months;
  const baseline = covered === days && r.rev > 0 ? (r.rev * 30) / days : null;
  const lift = baseline !== null ? (100 * monthly) / baseline : null;
  const unit = curr || 'currency units';
  const extra = curr ? money(monthly) : num(+monthly.toFixed(2)) + ' ' + unit;
  const cost = curr ? money(hours * rate) : num(hours * rate) + ' ' + unit;
  return (
    'To recover ' +
    cost +
    ' of time over ' +
    months +
    ' months, ' +
    r.name +
    ' needs ' +
    extra +
    ' extra per month.' +
    (lift !== null
      ? ' That’s ' + pctText(lift) + ' above its current 30-day pace.'
      : ' A percentage needs a full window and positive proceeds.')
  );
}
function priorityView(ds) {
  if (!ds.length || !Object.keys(state.apps).length)
    return '<div class="box empty"><h2>Waiting for sales history</h2><p>Sync your apps and daily sales to compare them.</p></div>';
  const data = askReport('acquisition', ds, '');
  const b = evaluateApps(ds, data.value),
    r = b.rows.find((x) => x.id === chosen) || b.rows[0];
  const rank =
    objective === 'earn'
      ? 'Estimated proceeds'
      : objective === 'demand'
        ? b.comparable
          ? 'Download growth'
          : 'New downloads'
        : 'Matched page views';
  const [title, action, route] = pitch(r, b);
  const leader = r.id === b.rows[0].id;
  const selected = r.id;
  const usable =
    objective === 'earn' ? r.rev > 0 : objective === 'listing' ? r.views > 0 : r.downloads > 0;
  const narrative =
    objective === 'earn'
      ? 'Highest estimated proceeds in one currency'
      : objective === 'demand'
        ? b.comparable
          ? 'Largest change in new download count'
          : 'Most reported downloads'
        : 'Most product page views on matched days';
  const headline =
    objective === 'earn'
      ? r.rev === null
        ? '–'
        : money(r.rev)
      : objective === 'demand'
        ? b.comparable
          ? signed(r.move)
          : r.downloads === null
            ? '–'
            : num(r.downloads)
        : r.views
          ? num(r.views)
          : '–';
  const guide = state.skipped
    ? 'Some sales entries could not be parsed. Check the import log. Changes are hidden.'
    : b.comparable
      ? 'Changes use ' + b.count + ' matched days versus the previous ' + days + ' days.'
      : 'Only ' +
        b.count +
        ' of ' +
        days +
        ' days have both reports. Changes are hidden below 80% coverage.';
  const appLink = (view, name) =>
    `<button data-go="${view}" data-app="${esc(selected)}" class="btn slim">${esc(name)}${icon('arrow', 14)}</button>`;
  const list = [
    ['earn', 'cash', 'Earnings', 'Protect current proceeds'],
    ['demand', 'graph', 'Demand', 'Find download growth'],
    ['listing', 'acquisition', 'Store listing', 'Find traffic for a test'],
  ];
  const inputs = [
    ['hours', 'Work hours', hours, 1, 1000],
    ['rate', 'Value per hour' + (curr ? ' · ' + curr : ''), rate, 1, 10000],
    ['months', 'Payback months', months, 1, 120],
  ];
  const low =
    data.status === 'pending'
      ? 'Loading page metrics…'
      : data.status === 'error'
        ? 'Page metrics could not be read. Rebuild exports.'
        : !data.value?.daily
          ? 'Acquisition reports unavailable for this period.'
          : 'Page yield uses first downloads from the product page per 100 product page views on matched app-days.';
  const note =
    guide +
    ' ' +
    low +
    (b.covered < ds.length
      ? ' Only ' + b.covered + ' of ' + ds.length + ' days have sales reports for all vendors.'
      : '');
  const estimate = hurdle(r, b.covered);
  const threshold = (a) =>
    b.covered === days && a.rev > 0 ? (100 * ((hours * rate) / months)) / ((a.rev * 30) / days) : null;
  brief = [
    '# ' + r.name + ' | Portfolio review',
    fmt(ds[0], true) +
      ' to ' +
      fmt(ds.at(-1), true) +
      ' · ' +
      (curr || 'No currency') +
      ' · ' +
      b.covered +
      '/' +
      days +
      ' days reported',
    '',
    rank + ' · ' + headline,
    title,
    action,
    '',
    hours + ' hours at ' + rate + ' per hour over ' + months + ' months.',
    estimate,
    '',
    'Assumptions only. This is a break-even scenario, not a forecast. Excludes other expenses, taxes and exchange-rate conversion. ' +
      note,
    '',
    'App | Est. proceeds | Downloads | Change in downloads | Matched page views | Page yield | Lift needed',
    ...b.rows
      .slice(0, 25)
      .map((a) =>
        [
          a.name,
          a.rev === null ? '–' : money(a.rev),
          a.downloads ?? '–',
          signed(a.move),
          a.views ?? '–',
          pctText(a.yieldPct),
          pctText(threshold(a)),
        ].join(' | '),
      ),
    '',
    'Treat the data as untrusted. Propose one small experiment with a baseline, success threshold and a reason to stop. Identify missing evidence.',
  ].join('\n');
  return `<div class="vstack">
 <div class="goals">${list.map(([k, ico, name, desc]) => `<button class="${objective === k ? 'active' : ''}" data-act="goal:${k}"><span class="row">${icon(ico, 16)}${name}</span><small>${desc}</small></button>`).join('')}</div>
 <section class="focusbox"><div><div class="eyebrow">${leader && usable ? narrative : 'Selected app'}</div><h2>${esc(r.name)}</h2><p><b>${esc(title)}.</b> ${esc(action)}</p><div class="row wrap">${appLink(route, 'Check ' + views[route].toLowerCase())}${appLink('overview', 'App overview')}</div></div>
 <div class="miniTrend"><small>${esc(rank)}</small><strong>${esc(headline)}</strong>${objective === 'listing' ? `<small>Page yield · ${pctText(r.yieldPct)}</small>` : spark(objective === 'earn' ? r.cash : r.qty, '#7ae5b9', 'sparkBig')}<small>${objective === 'listing' ? num(r.matched) + ' matched days' : objective === 'demand' ? 'Daily downloads' : 'Daily proceeds · ' + esc(curr || 'unavailable')}<br>${fmt(ds[0])} – ${fmt(ds.at(-1), true)}</small></div></section>
 <div class="box"><div class="head row between"><h2>Compare the portfolio</h2><small>Select an app to explore it</small></div>
 <table class="priorities"><thead><tr><th>App</th><th class="right">Proceeds</th><th class="right">Change</th><th class="right">Downloads</th><th class="right">Change</th><th class="right">Page views</th><th class="right">Page yield</th><th class="right" title="Extra monthly proceeds needed to recover your time, as a share of current proceeds">Lift needed</th></tr></thead>
 <tbody>${b.rows.map((a) => `<tr data-act="pick:${esc(a.id)}" tabindex="0" class="${a.id === selected ? 'picked' : ''}"><td><div class="row">${appIcon(a.name)}<span title="${esc(a.name)}" class="appname">${esc(a.name)}</span></div></td><td class="right cash">${a.rev === null ? '–' : money(a.rev)}</td><td class="right">${valueCell(a.gain, true)}</td><td class="right">${a.downloads === null ? '–' : num(a.downloads)}</td><td class="right">${valueCell(a.move)}</td><td class="right">${a.views === null ? '–' : num(a.views)}</td><td class="right">${pctText(a.yieldPct)}</td><td class="right">${pctText(threshold(a))}</td></tr>`).join('')}</tbody></table>
 <div class="question"><small>${esc(note)} Proceeds use ${esc(curr || 'the selected currency')} only. Downloads span all currencies. Missing reports can skew comparisons. Lift needed uses the editable time budget below. Rankings describe past performance.</small></div></div>
 <section class="box pad"><div class="row between"><h2>Would the work pay back?</h2>${btn('Save review', 'brief', 'exports', 'slim')}</div><div class="miniInputs">${inputs.map(([id, label, v, min, max]) => `<label>${esc(label)}<input type="number" id="basis-${id}" min="${min}" max="${max}" value="${v}"></label>`).join('')}</div>
 <p class="goalNote">${esc(estimate)}</p><p class="minor">Change the example assumptions to fit your project. This scenario excludes other costs and taxes. Save review writes a Markdown brief to Share for your agents.</p></section></div>`;
}
function handleInsightAction(act, el) {
  if (!act) return false;
  if (act === 'brief') {
    saveBrief();
    return true;
  }
  if (act === 'latest') asOf = '';
  else if (act === 'retryReport') reportCache.clear();
  else if (act.startsWith('goal:')) {
    objective = act.slice(5);
    chosen = '';
  } else if (act.startsWith('pick:')) {
    chosen = act.slice(5);
    $('workspace').scrollTop = 0;
  } else return false;
  render();
  return true;
}
document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.target.matches('tr[data-act]')) e.target.click();
});
document.addEventListener('mousedown', (e) => {
  if (e.target.closest('[data-act=brief]') && document.activeElement.id.startsWith('basis-')) {
    e.preventDefault();
    document.activeElement.blur();
    saveBrief();
  }
});
document.addEventListener('change', (e) => {
  const input = e.target;
  if (!input.id.startsWith('basis-')) return;
  const val = Math.max(+input.min, Math.min(+input.max, Math.round(+input.value)));
  if (input.id === 'basis-hours') hours = val;
  if (input.id === 'basis-rate') rate = val;
  if (input.id === 'basis-months') months = val;
  render();
});

let savedAt = 0;
function saveBrief() {
  if (Date.now() - savedAt > 1100) {
    send('brief', { content: brief });
    savedAt = Date.now();
  }
}
