'use strict';
function acquisitionView(data) {
  const total = data?.totals;
  const show = (v) => (v == null ? '–' : num(v));
  const appName = (id) => state.apps[id]?.name || id;
  const value = (row) =>
    row.pairedViews > 0 && row.pairedFirst != null ? (100 * row.pairedFirst) / row.pairedViews : null;
  const decimal = (n) => (n == null ? '–' : n.toLocaleString('en-GB', { maximumFractionDigits: 1 }));
  const order = (pairs) =>
    Object.entries(pairs).sort(
      ([, a], [, b]) => (b.first || 0) - (a.first || 0) || (b.views || 0) - (a.views || 0),
    );
  if (!total || !data.daily || !Object.keys(data.apps).length) {
    return `<div class="box empty">${tile('graph', 'blue', 24)}
           <h2>Waiting for acquisition data</h2>
           <p>No daily discovery or first download events were found in this period. Check Sync centre for pending reports, then run a Quick sync or widen the date range.</p></div>`;
  }
  const channels = order(data.channels);
  const max = Math.max(1, total.impressions, total.views, total.pageFirst);
  const ratio = value(total);
  const matched = `${num(data.matched)} of ${num(data.daily)} app-days with reports`;
  const steps = [
    ['Icon impressions', total.impressions],
    ['Product page views', total.views],
    ['First downloads from that page', total.pageFirst],
  ];
  function table(entries, isApp) {
    const colours = ['#099683', '#638bd6', '#9378d4', '#e5a44f', '#cf7886'];
    return `<div class="box"><div class="head row between">
            <h2>${isApp ? 'Compare apps' : 'Discovery channels'}</h2>
            <small>Ranked by first downloads</small></div>
            <div class="acq-table"><table><thead><tr><th>${isApp ? 'App' : 'Source'}</th>
            ${['Impressions', 'Page views', 'From page', 'First downloads', 'Per 100 views'].map((k) => `<th class="right">${k}</th>`).join('')}
            </tr></thead><tbody>${entries
              .map(([key, a], index) => {
                const colour = colours[index % colours.length];
                const title =
                  value(a) == null
                    ? 'Both reports required'
                    : `${num(a.pairedFirst)} first downloads from ${num(a.pairedViews)} page views on shared dates`;
                const route =
                  isApp && state.apps[key]
                    ? `data-go="overview" data-app="${esc(key)}" tabindex="0"`
                    : '';
                return `<tr ${route}><td><span class="acq-source" style="background:${colour}"></span>${esc(isApp ? appName(key) : key)}</td>
                <td class="right">${show(a.impressions)}</td><td class="right">${show(a.views)}</td>
                <td class="right">${show(a.pageFirst)}</td><td class="right">${show(a.first)}
                ${total.first && a.first ? `<div class="bar"><div style="background:${colour};width:${(a.first * 100) / total.first}%"></div></div>` : ''}</td>
                <td class="right" title="${esc(title)}">${decimal(value(a))}</td></tr>`;
              })
              .join('')}</tbody></table></div>
            <div class="acq-caption">${isApp ? 'Compare similar levels of traffic before choosing a listing to test.' : 'App Store search includes search ads. First downloads include both product page and other downloads.'}</div>
            </div>`;
  }
  const coverage = data.matched === data.daily && !data.detailed ? 'Shared dates' : 'Partial coverage';
  const dataNote = data.detailed
    ? 'Detailed reports fill gaps where Standard was unavailable. Privacy thresholds may suppress events.'
    : 'Standard reports only. Apple can withhold events or revise recent dates.';
  return `<div class="vstack">
        <div class="acq-grid">
        <div class="box pad">
           <div class="row between"><h2>Store funnel</h2>${chip(num(data.dates.length) + ' reported days', 'grey')}</div>
           <div class="acq-steps">${steps
             .map(
               ([name, n]) => `<div><div class="row between"><span>${name}</span><b>${show(n)}</b></div>
            <div class="acq-track"><i style="width:${((n || 0) * 100) / max}%"></i></div></div>`,
             )
             .join('')}</div>
            <p class="small">These event counts can include repeat views. People can skip a stage or reach your page from a link.</p>
        </div>
        <div class="box pad acq-summary">
            <div><h3>Page performance</h3>
                <div class="big">${decimal(ratio)}</div><small>first downloads per 100 page views</small>
                <p class="compact">${ratio == null ? 'No comparable events yet.' : `${num(total.pairedFirst)} first downloads from ${num(total.pairedViews)} views on shared dates.`}</p>
            </div>
            <div class="rule"><div class="row between"><span>All first downloads</span><b>${show(total.first)}</b></div>
                <div class="row between"><span>Directly from a list</span><b>${show(total.direct)}</b></div>
            </div>
        </div></div>
        ${table(channels, false)}
        ${data.selected ? '' : table(order(data.apps), true)}
        <div class="box pad"><div class="row between"><h3>How to read the figures</h3>${chip(coverage, coverage === 'Shared dates' ? '' : 'yellow')}</div>
           <p class="compact">The per 100 measure uses dates with both discovery and downloads for the same app (${matched}). It only counts first downloads initiated on a product page. It can exceed 100 and differs from Apple’s unique-device conversion rate. Counts in the other columns use all available dates.</p>
           <p class="compact">${dataNote} A dash means no matching rows.</p>
        </div>
    </div>`;
}
