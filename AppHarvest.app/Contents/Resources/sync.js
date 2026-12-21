'use strict';

// The collector counts completed checks, not elapsed time. Keep every progress
// bar scoped to a named batch, since a single app can contain many reports.
const runNames = {
  full: 'Full sync',
  quick: 'Quick sync',
  analytics: 'Analytics check',
  export: 'Export rebuild',
};
const phaseNames = {
  discover: 'Apps',
  requests: 'Requests',
  sales: 'Sales',
  analytics: 'Analytics',
  finance: 'Finance',
  catalogue: 'Store data',
  specialist: 'Specialist',
  export: 'Exports',
};
const outcomes = {
  running: 'Running',
  skipped: 'Skipped',
  waiting: 'Queued',
  done: 'Done',
  finished: 'Finished',
  incomplete: 'Incomplete',
  stopped: 'Stopped',
  failed: 'Failed',
};
const reportLabels = {
  ready: 'Ready',
  waiting: 'Waiting',
  partial: 'Partial',
  blocked: 'No access',
  error: 'Check failed',
  missing: 'No request',
  stopped: 'Inactive',
  unknown: 'Unconfirmed',
};
const requestNames = {
  ONGOING: 'Ongoing',
  ONE_TIME_SNAPSHOT: 'Historical snapshot',
  UNKNOWN: 'Older request',
};
let syncFilter = 'all',
  openSyncApp = '';
const waitingCount = () => state.analytics?.counts?.waiting ?? state.pending ?? 0;
const reviewCount = () => (state.warnings || 0) + (state.flags?.importErrors || 0);
const syncRows = () => state.analytics?.rows || [];
const syncStage = (r) => r?.stages?.find((x) => x.id === r.phase);
const plural = (n, label) => num(n) + ' ' + label + (n === 1 ? '' : 's');
function duration(t) {
  const n = Math.max(0, Math.floor(t));
  return (
    (n >= 3600 ? Math.floor(n / 3600) + 'h ' : '') +
    (n >= 60 ? (Math.floor(n / 60) % 60) + 'm ' : '') +
    (n % 60) +
    's'
  );
}
function syncClock(t, retry = false) {
  if (!t) return '';
  const now = Date.now() / 1000;
  return retry
    ? now >= t
      ? 'Retrying now'
      : 'Retry in ' + duration(Math.ceil(t - now))
    : duration(now - t);
}
const ticker = (t, retry = false) =>
  t ? `<span data-tick="${Number(t)}" data-retry="${retry ? 1 : 0}">${syncClock(t, retry)}</span>` : '';
setInterval(() => {
  if (document.hidden) return;
  for (const el of document.querySelectorAll('[data-tick]'))
    el.textContent = syncClock(+el.dataset.tick, el.dataset.retry === '1');
}, 1000);
function statusChip(value) {
  return chip(
    reportLabels[value] || 'Unchecked',
    value === 'ready'
      ? ''
      : value === 'waiting'
        ? 'wait'
        : !value || value === 'unknown'
          ? 'grey'
          : 'yellow',
  );
}
function syncLink(to, text, ico = 'arrow') {
  return `<button class="link" data-act="sync:${to}">${esc(text)}${icon(ico, 14)}</button>`;
}
function stopControl() {
  if (!state.busy || !state.owned || state.stage !== 'Syncing' || state.run?.phase === 'export')
    return '';
  return btn(state.stopping ? 'Stopping' : 'Stop & export', 'stop', 'stop', 'slim', state.stopping);
}
function unitsChecked(stage) {
  if (!stage?.total || stage.unit === 'steps') return '';
  const left = Math.max(0, stage.total - stage.done);
  return `${num(stage.done)} / ${num(stage.total)} ${esc(stage.unit)}${left && stage.state === 'running' ? ' · ' + num(left) + ' left' : ''}`;
}
function syncBar(stage) {
  if (!stage?.total || stage.unit === 'steps') return '';
  const percent = Math.min(100, (100 * stage.done) / stage.total);
  return `<div class="bar" role="progressbar" aria-label="${esc(stage.label)}" aria-valuenow="${stage.done}" aria-valuemax="${stage.total}"><div style="width:${percent}%"></div></div>`;
}
function syncTitle(r) {
  if (state.stopping && state.stage !== 'Exporting') return 'Stopping and saving your work';
  if (!r)
    return state.stage === 'Exporting'
      ? 'Rebuilding exports'
      : state.owned
        ? 'Starting ' + (runNames[state.mode] || 'sync').toLowerCase()
        : 'Watching another sync';
  const stage = syncStage(r);
  return (stage?.label || 'Syncing') + (r.appName ? ' · ' + r.appName : '');
}
function syncDetail(r) {
  if (!r) {
    const event = state.recent?.[0];
    if (!state.owned && event)
      return 'Last index update · ' + esc(label(event[0])) + ' · ' + esc(stamp(event[2]));
    return esc((state.owned && state.logs.at(-1)?.[1]) || 'Waiting for the first progress update…');
  }
  let text = r.detail
    .replaceAll(' | ', ' · ')
    .replaceAll('ONE_TIME_SNAPSHOT', 'Historical snapshot')
    .replaceAll('ONGOING', 'Ongoing');
  if (r.retry)
    return `<span class="retry">${esc(r.retry.status)} · ${ticker(r.retry.until, true)} · Attempt ${num(r.retry.attempt + 1)}</span> · ${esc(text)}`;
  const quiet = r.lastActivity && Date.now() / 1000 - r.lastActivity >= 15;
  return (
    (r.note ? esc(r.note) + ' ' : '') +
    esc(text) +
    (quiet ? ` · No new progress for ${ticker(r.lastActivity)}` : '')
  );
}
function syncBadge() {
  if (state.busy) return '<span class="badge liveBadge">Live</span>';
  if (reviewCount())
    return `<span class="badge warn" title="Needs review">${num(reviewCount())}</span>`;
  if (waitingCount())
    return `<span class="badge pendingBadge" title="Analytics waiting">${num(waitingCount())}</span>`;
  return '';
}
function syncSidebar() {
  const r = state.run,
    stage = syncStage(r);
  const latest = r?.mode === 'export' ? state.lastSync : r;
  const started = state.busy ? r?.started || state.start : 0;
  const activity = state.busy
    ? stage?.label || 'Sync in progress'
    : !state.key
      ? 'No team key'
      : reviewCount()
        ? num(reviewCount()) + ' to review'
        : waitingCount()
          ? num(waitingCount()) + ' waiting'
          : 'Local archive';
  const time = state.busy
    ? started
      ? ticker(started) + ' elapsed'
      : 'Checking archive…'
    : latest?.ended
      ? 'Last run ' + stamp(latest.ended)
      : state.recent[0]
        ? 'Checked ' + stamp(state.recent[0][2])
        : 'Stored on this Mac';
  return `<button class="syncSide" data-go="activity"><span class="row"><i class="dot ${state.busy ? 'pulse' : !state.key ? 'idle' : reviewCount() ? 'caution' : waitingCount() ? 'blue' : ''}"></i>${esc(activity)}</span><small>${time}</small></button>`;
}
function syncBanner() {
  if (page === 'activity') return '';
  const r = state.run;
  if (state.busy) {
    const stage = syncStage(r),
      count = unitsChecked(stage);
    return `<section class="syncStrip liveStrip" aria-label="Current sync">
      <div class="row"><i class="spin"></i><strong>${esc(syncTitle(r))}</strong>
      <span class="space syncMeta">${count}${count ? ' · ' : ''}${ticker(r?.started || state.start)}</span>
      ${syncLink('stages', 'View sync')}${stopControl()}</div>
      <div class="syncStripDetail">${syncDetail(r)}</div>${syncBar(stage)}</section>`;
  }
  if (!state.key && page !== 'settings')
    return alertBox(
      'Connect App Store Connect',
      'Add your team key to download reports to this Mac.',
      btn('Connect', 'setup', 'key', 'slim'),
    );
  const last = r?.mode === 'export' && r?.state === 'finished' && state.lastSync ? state.lastSync : r;
  const problem =
    ['failed', 'stopped', 'incomplete'].includes(last?.state) ||
    ['Failed', 'Incomplete', 'Stopped'].includes(state.result);
  if (page !== 'overview' && !problem) return '';
  const waiting = waitingCount(),
    review = reviewCount();
  if (!last && !waiting && !review && !state.result && !state.recent.length) return '';
  const title = last
    ? runNames[last.mode] + ' · ' + outcomes[last.state].toLowerCase()
    : state.result
      ? 'Sync · ' + state.result.toLowerCase()
      : 'Last archive check';
  const when = last?.ended || state.recent[0]?.[2];
  return `<div class="syncStrip syncIdle ${problem ? 'warnStrip' : ''}"><div class="row wrap">
    ${tile(problem ? 'alert' : last ? 'check' : 'clock', problem ? 'gold' : '', 16)}
    <div class="space"><b>${esc(title)}</b><small>${when ? esc(stamp(when)) : 'See sync details'}${last && last.mode !== 'export' ? ' · ' + num(last.saved) + ' saved' : ''}</small></div>
    ${waiting ? syncLink('waiting', num(waiting) + ' waiting', 'clock') : ''}
    ${review ? syncLink('issues', num(review) + ' to review', 'alert') : ''}
    ${syncLink(problem ? 'stages' : 'analytics', 'Sync centre')}
    </div>${problem && last?.note ? `<p>${esc(last.note)}</p>` : ''}</div>`;
}
function syncHero() {
  const r = state.run,
    live = state.busy,
    stage = syncStage(r),
    start = r?.started || state.start;
  const mode = runNames[r?.mode || state.mode];
  const active = r?.stages?.findIndex((s) => s.id === r.phase) ?? -1;
  const status = live
    ? r?.retry
      ? 'Retrying'
      : state.stopping
        ? 'Stopping'
        : 'Live'
    : outcomes[r?.state] || state.result || 'Idle';
  const title = live
    ? syncTitle(r)
    : r
      ? mode + ' ' + status.toLowerCase()
      : state.result
        ? 'Sync ' + state.result.toLowerCase()
        : state.recent.length
          ? 'Your local archive'
          : 'Ready for your first sync';
  const when = r?.ended || state.recent[0]?.[2];
  const info = live
    ? syncDetail(r)
    : r?.note
      ? esc(r.note)
      : r?.mode === 'export'
        ? 'Local database and share files rebuilt.' +
          (state.lastSync
            ? ' Previous ' +
              esc(runNames[state.lastSync.mode]).toLowerCase() +
              ' · ' +
              esc(stamp(state.lastSync.ended))
            : '')
        : r
          ? [
              plural(waitingCount(), 'analytics request') + ' waiting',
              num(reviewCount()) + ' to review',
              num(state.unavailable || 0) + ' unavailable',
              num(state.expired || 0) + ' expired',
            ].join(' · ')
          : state.recent.length
            ? 'Run a sync to see the full stage breakdown. Existing report checks are shown below.'
            : state.key
              ? 'Start a full sync to collect reports for every visible app.'
              : 'Connect your team key in Settings to start.';
  const metric = (n, caption) => `<div><b>${n}</b><small>${caption}</small></div>`;
  const stats = r
    ? metric(live ? ticker(start) : duration(r.ended - r.started), live ? 'Elapsed' : 'Duration') +
      (r.mode === 'export' ? '' : metric(num(r.saved), 'Files saved'))
    : '';
  const label = live
    ? (mode || 'Active sync') +
      (active >= 0 ? ' · Stage ' + (active + 1) + ' of ' + r.stages.length : '')
    : (r ? 'Last run' : 'Archive') + (when ? ' · ' + stamp(when) : '');
  return `<div class="box syncHero ${live ? 'running' : ''}"><div class="syncTop">
    <div class="space">
    <div class="row wrap"><span class="runLabel">${esc(label)}</span>
    ${live ? chip(status, r?.retry ? 'yellow' : '') : ''}
    ${r && r.mode !== 'export' ? '<small>' + (r.readOnly ? 'Read-only' : 'Requests enabled') + '</small>' : ''}</div>
    <h2>${live ? '<i class="spin"></i> ' : ''}${esc(title)}</h2>
    <p>${info}</p></div>
    <div class="syncFacts">${stats}</div></div>
    ${live && unitsChecked(stage) ? `<div class="phaseDetail"><div class="row between"><b>${unitsChecked(stage)}</b><small>${nextItem(r, stage)}</small></div>${syncBar(stage)}</div>` : ''}
    ${r ? `<div class="route">${r.stages.map((s) => `<button data-act="sync:stages" title="${esc(s.label + ' · ' + outcomes[s.state])}" class="${s.state}"><span></span><div>${s.state === 'done' ? icon('check', 13) : s.state === 'running' ? '<i class="dot pulse"></i>' : s.state === 'waiting' ? icon('clock', 12) : s.state === 'skipped' ? '–' : icon('alert', 13)}${esc(phaseNames[s.id])}</div></button>`).join('')}</div>` : ''}
    </div>`;
}
function nextItem(run, stage) {
  const order = run.appOrder;
  const index = order?.indexOf(run.appId) ?? -1;
  const next = stage.unit === 'apps' && index >= 0 && state.apps[order[index + 1]]?.name;
  const queued = run.stages.find((s) => s.state === 'waiting')?.label;
  return [
    stage.cached ? num(stage.cached) + ' cached' : '',
    next || queued ? 'Next · ' + esc(next || queued) : '',
  ]
    .filter(Boolean)
    .join(' · ');
}
function stagePanel(r) {
  if (!r)
    return `<div class="empty"><h3>${state.busy ? 'Waiting for stage information' : 'No stage history yet'}</h3><p>New runs record each stage here. You can also check recent archive activity.</p>${syncLink('recent', 'View recent checks')}</div>`;
  const live = state.busy && r.state === 'running';
  return `<div class="head"><h2>${live ? 'Sync progress' : 'Run breakdown'}</h2><p class="compact">Each bar tracks one batch. Checks include cached and skipped dates. Files saved include refreshed copies.</p></div>
    <div class="phaseRows">${r.stages
      .map((s) => {
        const detail = [
          [s.cached, 'cached'],
          [s.skipped, 'skipped'],
          [s.expired, 'expired'],
          [s.unavailable, 'unavailable'],
          [s.issues, 'flagged'],
        ]
          .filter(([n]) => n)
          .map(([n, name]) => num(n) + ' ' + name);
        const elapsed = s.ended
          ? duration(s.ended - s.started)
          : s.state === 'running'
            ? ticker(s.started)
            : '';
        return `<div class="phaseRow ${s.state}"><div><div class="row tight"><strong>${esc(s.label)}</strong></div><small>${detail.join(' · ') || elapsed}</small></div>
    <div>${s.state === 'skipped' ? '' : unitsChecked(s)}${s.state !== 'skipped' && s.total ? syncBar(s) : ''}</div>
    <div class="right">${s.started && s.id !== 'export' ? num(s.saved) + ' saved' : ''}</div>
    <div class="right">${chip(outcomes[s.state], s.state === 'done' ? '' : s.state === 'running' ? 'wait' : ['waiting', 'skipped'].includes(s.state) ? 'grey' : 'yellow')}</div></div>`;
      })
      .join(
        '',
      )}</div>${r.mode === 'export' && state.lastSync ? `<div class="head"><h3>Previous Apple sync</h3><p class="compact">${esc(runNames[state.lastSync.mode])} · ${esc(outcomes[state.lastSync.state])} · ${esc(stamp(state.lastSync.ended))}</p></div>` : ''}`;
}

function appReports() {
  const groups = new Map();
  function group(id) {
    if (!groups.has(id)) groups.set(id, { id, name: state.apps[id]?.name || 'App ' + id, rows: [] });
    return groups.get(id);
  }
  Object.keys(state.apps).forEach(group);
  syncRows().forEach((row) => group(row.app).rows.push(row));
  return [...groups.values()]
    .map((a) => ({
      ...a,
      waiting: a.rows.some((r) => r.state === 'waiting'),
      needs: a.rows.some((r) => !['ready', 'waiting'].includes(r.state)) || a.rows.length < 2,
      checked: Math.max(0, ...a.rows.map((r) => r.checked)),
    }))
    .sort(
      (a, b) =>
        Number(b.waiting) - Number(a.waiting) ||
        Number(b.needs) - Number(a.needs) ||
        a.name.localeCompare(b.name),
    );
}
function requestDetail(row) {
  const dates = [];
  if (row.requested) dates.push('Requested ' + stamp(row.requested));
  if (row.checked) dates.push('Checked ' + stamp(row.checked));
  if (row.state === 'waiting' && row.requested && Date.now() / 1000 < row.requested + 86400)
    dates.push('Try again after ' + stamp(row.requested + 86400));
  return `<div><div class="row wrap"><b>${esc(requestNames[row.mode])}</b>${statusChip(row.state)}</div>
  <p>${esc(row.detail)}</p><small>${esc(dates.join(' · '))}</small></div>`;
}
function requestTableRow(a) {
  const opened = openSyncApp === a.id;
  const cell = (mode) => statusChip(a.rows.find((r) => r.mode === mode)?.state);
  const unknown = a.rows.filter((r) => r.mode === 'UNKNOWN');
  const named = a.rows.filter((r) => r.mode !== 'UNKNOWN');
  const r = state.run;
  const index = r?.appOrder?.indexOf(a.id) ?? -1;
  const stage = r?.stages?.find((s) => s.id === 'analytics');
  const current = state.busy && r?.appId === a.id && ['requests', 'analytics'].includes(r.phase);
  const queued =
    state.busy &&
    index >= 0 &&
    (stage?.state === 'waiting' || (stage?.state === 'running' && index >= stage.done));
  const hint = current
    ? r.phase === 'requests'
      ? 'Checking requests'
      : 'Checking now'
    : queued
      ? 'Queued · ' + (index + 1) + ' of ' + r.appOrder.length
      : '';
  return `<tr data-act="syncApp" data-id="${esc(a.id)}" tabindex="0" aria-expanded="${opened}" class="syncAppRow ${opened ? 'opened' : ''}">
    <td><div class="row">${appIcon(a.name)}<div><span class="appname" title="${esc(a.name)}">${esc(a.name)}</span>
    ${hint ? '<small class="' + (current ? 'checkingNow' : '') + '">' + hint + '</small>' : unknown.length ? '<small>' + plural(unknown.length, 'older request') + '</small>' : ''}</div></div></td>
    ${!named.length && unknown.length ? `<td colspan="2"><div class="row wrap">${unknown.map((r) => statusChip(r.state)).join('')}</div></td>` : `<td>${cell('ONGOING')}</td><td>${cell('ONE_TIME_SNAPSHOT')}</td>`}
    <td class="right">${num(state.byapp[a.id] || 0)}</td>
    <td class="syncChecked">${a.checked ? esc(stamp(a.checked)) : 'Unchecked'}</td>
    <td class="dim right">${icon(opened ? 'down' : 'right', 14)}</td>
  </tr>${
    opened
      ? `<tr class="requestDetails"><td colspan="6">
    <div class="detailGrid">${a.rows.map(requestDetail).join('') || '<p>No check recorded for this app. Use Check analytics to look for requests.</p>'}</div>
    <div class="row between">${unknown.length ? '<small>Earlier versions did not link these checks to a request type. Check analytics to refresh.</small>' : '<small>Archived segments include earlier downloads.</small>'}
    ${a.rows.some((r) => ['missing', 'blocked', 'stopped'].includes(r.state)) ? go('Review key settings', 'settings') : ''}</div>
    </td></tr>`
      : ''
  }`;
}
function requestPanel() {
  const apps = appReports(),
    waiting = waitingCount(),
    pending = apps.filter((a) => a.waiting).length;
  const list = apps.filter((a) =>
    syncFilter === 'waiting' ? a.waiting : syncFilter === 'attention' ? a.needs : true,
  );
  const title = waiting
    ? plural(waiting, 'request') + ' waiting' + (pending ? ' across ' + plural(pending, 'app') : '')
    : 'Analytics by app';
  const note = waiting
    ? 'No files were available at the last check. New reports can take 24 to 48 hours, and some may have no eligible data.'
    : 'See the last check for each request type. Select any app for details.';
  return `<div class="requestsHead"><div><h2>${esc(title)}</h2><p>${note}</p></div>
    ${state.key ? btn('Check analytics', 'analytics', 'sync', '', state.busy) : btn('Connect', 'setup', 'key')}</div>
    <div class="row between wrap syncTools">${switcher(
      [
        ['filter:all', 'All apps ' + apps.length],
        ['filter:waiting', 'Waiting ' + pending],
        ['filter:attention', 'Other gaps ' + apps.filter((a) => a.needs).length],
      ],
      'filter:' + syncFilter,
    )}
    <small>Check analytics is read-only and skips sales.</small></div>
    ${
      list.length
        ? `<table class="requestTable"><thead><tr><th>App</th><th>Ongoing</th><th>Snapshot</th><th class="right">Segments</th><th>Last checked</th><th></th></tr></thead>
    <tbody>${list.map(requestTableRow).join('')}</tbody></table>`
        : `<div class="empty"><h3>${!apps.length ? 'No apps checked yet' : syncFilter === 'waiting' ? 'No requests waiting' : 'No other gaps'}</h3>
    <p>${apps.length ? 'Select All apps to see the full list.' : 'Your apps will appear after discovery.'}</p></div>`
    }
    <p class="syncFoot">Select an app for request times and next steps. Segments count all indexed analytics files, including previous requests. Ready means files were found, which may cover only part of a period.</p>`;
}
function issueAction(action) {
  if (action === 'settings') return go('Settings', 'settings');
  if (action === 'status' || action === 'errors') {
    const name = action === 'status' ? 'Status.csv' : 'Import-errors.csv';
    return btn(
      action === 'status' ? 'Status CSV' : 'Import log',
      'show:' + action,
      'folder',
      'slim',
      !state.files[name],
    );
  }
  const title = {
    analytics: 'Check analytics',
    quick: 'Quick sync',
    full: 'Full sync',
    export: 'Rebuild exports',
  }[action];
  return title
    ? btn(title, action, 'sync', 'slim', state.busy || (!state.key && action !== 'export'))
    : '';
}
function records(rows) {
  return (
    rows
      .map(([key, value, t]) => {
        const ok = value === 'OK',
          expired = value.startsWith('410'),
          unavailable = value.startsWith('404'),
          wait = value.includes('pending');
        let status = ok
          ? 'Saved'
          : expired
            ? 'Expired'
            : unavailable
              ? 'No file'
              : wait
                ? 'Waiting'
                : 'Review';
        if (ok && key.includes('/analytics/'))
          status = /\/(ONGOING|ONE_TIME_SNAPSHOT)$/.test(key)
            ? 'Requested'
            : key.split('/').length < 6
              ? 'Checked'
              : 'Saved';
        return `<div class="activity"><small title="${esc(stamp(t))}">${clk(t)}<br>${esc(new Date(t * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }))}</small>
    <div><span class="strong">${esc(label(key))}</span>${status === 'Review' ? `<small>${esc(value)}</small>` : ''}</div>
    ${chip(status, ok ? '' : wait ? 'wait' : status === 'Review' ? 'yellow' : 'grey')}</div>`;
      })
      .join('') || '<div class="empty">No checks recorded yet.</div>'
  );
}
function issuePanel() {
  const groups = state.flags?.groups || [];
  const rows = state.issues;
  if (!groups.length && !rows.length)
    return '<div class="empty"><h3>No flags to review</h3><p>Waiting, expired and unavailable reports are listed separately.</p></div>';
  return `<div class="head"><h2>What to check next</h2><p class="compact">These are the latest unresolved checks across your archive, including earlier runs.</p></div>
    ${groups
      .map(
        (
          g,
        ) => `<div class="flagGroup"><div class="row between"><h3>${esc(g.title)} ${chip(num(g.count), 'yellow')}</h3>${issueAction(g.action)}</div>
    <p>${esc(g.advice)}</p>${g.examples.map((x) => `<small>${esc(label(x.key))} · ${esc(x.state)} · ${esc(stamp(x.seen))}</small>`).join('')}</div>`,
      )
      .join('')}
    ${rows.length ? `<div class="row between head"><h3>Report details · ${num(rows.length)} of ${num(state.warnings)}</h3>${issueAction('status')}</div>${records(rows)}` : ''}`;
}
function syncPanel() {
  if (tab === 'stages') return stagePanel(state.run);
  if (tab === 'issues') return issuePanel();
  if (tab === 'logs')
    return `<div class="pad"><div class="log">${
      state.logs
        .slice()
        .reverse()
        .map(([t, x]) => `<span>${clk(t)}</span>  ${esc(x)}`)
        .join('\n') || 'No run started in this window yet. See Recent for other runs.'
    }</div></div>`;
  if (tab === 'recent')
    return `<div class="head"><div class="row between"><h2>Last known report status</h2>${issueAction('status')}</div>
    <p class="compact">${num(state.expired)} expired · ${num(state.unavailable)} unavailable. These checks are outside retention or returned no file. They are separate from requests still waiting.</p></div>
    ${records(state.recent)}<p class="syncFoot">Up to 80 recent checks. The full status CSV updates after export.</p>`;
  return requestPanel();
}
function syncTabs() {
  return [
    ['analytics', 'Analytics', waitingCount()],
    ['stages', 'Stages'],
    ['issues', 'Needs review', reviewCount()],
    ['recent', 'Recent'],
    ['logs', 'Run log'],
  ]
    .map(
      ([k, name, count]) =>
        `<button data-act="sync:${k}" aria-pressed="${tab === k}" class="${tab === k ? 'chosen' : ''}">${name}${count ? chip(num(count), k === 'issues' ? 'yellow' : 'wait') : ''}</button>`,
    )
    .join('');
}
function refreshSync() {
  swap('runCard', syncHero());
  swap('runTabs', syncTabs());
  const prior = document.querySelector('#runView .log')?.scrollTop;
  const focused = document.activeElement?.closest('#runView [data-act]');
  swap('runView', syncPanel());
  const log = document.querySelector('#runView .log');
  if (log && prior) log.scrollTop = prior;
  if (focused && !focused.isConnected) {
    const next = [...document.querySelectorAll('#runView [data-act]')].find(
      (el) => el.dataset.act === focused.dataset.act && el.dataset.id === focused.dataset.id,
    );
    next?.focus({ preventScroll: true });
  }
}
function syncAction(action, el) {
  if (!action) return false;
  if (action.startsWith('sync:')) {
    const to = action.slice(5);
    tab = to === 'waiting' ? 'analytics' : to;
    syncFilter = to === 'waiting' ? 'waiting' : 'all';
    openSyncApp = '';
    if (page !== 'activity') {
      navigate('activity', '', true);
      return true;
    }
    refreshSync();
    return true;
  }
  if (action === 'syncApp') {
    openSyncApp = openSyncApp === el.dataset.id ? '' : el.dataset.id;
  } else if (action.startsWith('filter:')) {
    syncFilter = action.slice(7);
    openSyncApp = '';
  } else return false;
  refreshSync();
  return true;
}
function appSyncInfo(id) {
  const reports = syncRows().filter((row) => row.app === id);
  if (!reports.length) return '';
  return `<div class="row rule wrap">${reports.map((r) => `<span>${esc(requestNames[r.mode])}</span>${statusChip(r.state)}`).join('')}
  <span class="space"></span>${syncLink('analytics', 'View requests')}</div>`;
}
