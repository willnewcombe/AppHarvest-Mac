'use strict';

function subscriptionsView(data) {
  const s = data || {};
  const n = (value) => (value == null ? '–' : num(value));
  const a = s.snapshot || {};
  const flow = s.flows || {};
  const asOf = s.date ? fmt(s.date, true) : 'No snapshot';
  const sources = s.sources || {};
  const from = [
    sources.standard && 'Analytics Standard',
    sources.legacy && 'Sales and Trends',
    sources.detailed && 'Analytics Detailed',
  ]
    .filter(Boolean)
    .join(', ');
  const missing = s.missingApps
    ? ` ${num(s.missingApps)} ${s.missingApps === 1 ? 'app has' : 'apps have'} activity in the period but no snapshot on this date.`
    : '';
  const skipped = s.skipped ? ` ${num(s.skipped)} rows could not be read.` : '';
  if (!s.eventDays && !s.date) {
    return `<div class="box empty">${tile('sync', 'purple', 25)}
            <h2>No subscription records in this period</h2>
            <p>A full sync checks subscription reports as well as analytics. Try a wider date range or check Sync centre for pending or restricted reports.${esc(skipped)}</p>
            <div class="row" style="max-width:170px;margin:auto">${go('View sync centre', 'activity')}</div>
            </div>`;
  }
  function stat(ico, colour, title, value, subtitle) {
    return `<div class="box metric"><div class="metricLabel">${tile(ico, colour, 16)}${title}</div><div class="big">${n(value)}</div><small>${esc(subtitle)}</small></div>`;
  }
  const defs = [
    ['offers', 'Offer starts'],
    ['starts', 'Paid starts'],
    ['converted', 'Offers to paid'],
    ['renewals', 'Renewals'],
    ['cancelled', 'Cancellations'],
    ['recovered', 'Billing recoveries'],
    ['refunds', 'Refunds'],
    ['instalments', 'Instalments'],
    ['offer_renewals', 'Offer renewals'],
    ['other', 'Other events'],
  ];
  const max = Math.max(1, ...defs.map(([k]) => flow[k] || 0));
  const bars = defs
    .filter(([k], i) => i < 5 || flow[k])
    .map(([k, title]) => {
      const count = flow[k] || 0;
      const cls = ['cancelled', 'refunds'].includes(k)
        ? 'sub-exit'
        : ['renewals', 'recovered'].includes(k)
          ? 'sub-retain'
          : '';
      return `<div class="sub-flow"><span>${title}</span><div class="sub-track"><span class="${cls}" style="width:${(100 * count) / max}%"></span></div><strong>${n(count)}</strong></div>`;
    })
    .join('');
  const off = a.off || 0;
  const rate = a.known ? (100 * off) / a.known : null;
  const ring =
    rate != null
      ? `<div class="sub-split"><div class="sub-ring" style="background:conic-gradient(#da9265 ${rate}%,#1c9e8c 0)"><div><b>${num(Math.round(rate * 10) / 10)}%</b><small>Turned off</small></div></div>
          <div class="sub-key">${[
            ['On', '#1c9e8c', a.known - off],
            ['Off', '#da9265', off],
            ['Unknown', '#d3dddd', a.paid - a.known],
          ]
            .map(
              ([t, c, v]) =>
                `<div class="row"><i class="dot" style="background:${c}"></i><span class="space">${t}</span><b>${n(v)}</b></div>`,
            )
            .join('')}</div></div>
          <p class="minor">Based on ${n(a.known)} paid subscriptions with known renewal status. People can switch renewal back on before expiry.</p>`
      : `<div class="sub-list"><p>${s.date ? 'No paid subscriptions with a reported auto-renew status on this date.' : 'No subscription state snapshot available.'}</p></div>
           <p class="minor">Auto-renew status comes from Apple’s Subscription State analytics report. The legacy sales report omits it.</p>`;
  const noEvents =
    '<p class="compact">No subscription event rows in this period. The snapshot can still show existing paid plans.</p>';
  const products = (s.plans || [])
    .map(
      (p) => `<tr>
        <td><b>${esc(p.name)}</b><small>${esc(p.owner)}</small></td>
        ${['paid', 'trials', 'off', 'starts', 'converted', 'renewals', 'cancelled'].map((k) => `<td class="right">${n(p[k])}</td>`).join('')}</tr>`,
    )
    .join('');
  const detail = s.date
    ? `Latest snapshot · ${asOf} · ${n(s.snapshotApps)} ${s.snapshotApps === 1 ? 'app' : 'apps'}.${missing}`
    : 'No state snapshot in this period.';
  return `<div class="vstack">
        ${missing || (s.date && s.end !== s.date) ? `<div class="notice row">${icon('clock')}<div>${esc(detail)}</div></div>` : ''}
        <div class="stats">
         ${stat('cash', '', 'Paid subscriptions', a.paid, s.date ? 'Includes paid offers · ' + asOf : asOf)}
         ${stat('clock', 'blue', 'Free trials', a.trials, s.date ? 'Active on ' + asOf : asOf)}
         ${stat('alert', 'gold', 'Billing retry', a.retry, s.date ? 'In grace period · ' + n(a.grace) : asOf)}
        </div>
        <div class="sub-grid">
         <div class="box pad">
           <div class="row between"><h2>Subscription events</h2>${chip(n(s.eventDays) + ' days with events', 'grey')}</div>
           ${s.eventDays ? `<div class="sub-list">${bars}</div>` : noEvents}
           <p class="minor">Counts include only reported events. Offer starts and conversions can involve different people. Cancellations include ended trials where reported.</p>
         </div>
         <div class="box pad">
           <h2>Auto-renew on paid plans</h2><p class="compact">${esc(asOf)}</p>
           ${ring}
         </div>
        </div>
        <div class="box sub-plans"><div class="row between head"><h2>Plans by app</h2><small>${n(s.plans.length)} of ${n(s.productCount)} plans</small></div>
           <table><thead><tr><th>Plan</th>${['Paid', 'Trials', 'Renew off', 'Paid starts', 'To paid', 'Renewals', 'Cancelled'].map((t) => `<th class="right">${t}</th>`).join('')}</tr></thead><tbody>${products}</tbody></table>
           <p class="small pad">Paid, trials and renew off use the latest snapshot. The other columns count events across the selected period. A dash means no matching data.</p>
        </div>
        <p class="small">${esc(from)}. ${n(s.stateDays)} days with state records. One report edition per app, date and report type. Recent days may still change.${esc(skipped)}</p>
      </div>`;
}
