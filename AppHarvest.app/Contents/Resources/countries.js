'use strict';
function countriesView(data) {
  const { markets, compare, currency, days, previous_days: prev, length, pick } = data;
  if (!markets.length) {
    return `<div class="box empty">${tile('graph', 'blue', 23)}
            <h2>${days ? 'No matching storefront activity' : 'Daily sales needed'}</h2>
            <p>${days ? 'Try a wider date range or choose all apps.' : 'Run Quick sync to download daily Sales and Trends reports. Rebuild exports if they are already saved.'}</p>
        </div>`;
  }
  const labels =
    typeof Intl.DisplayNames === 'function'
      ? new Intl.DisplayNames(['en-GB'], { type: 'region' })
      : null;
  function label(code) {
    if (code === '??') return 'Unspecified';
    if (!labels || !/^[A-Z]{2}$/.test(code)) return esc(code);
    return esc(labels.of(code) || code);
  }
  const fmtCash = (amount) =>
    amount === null
      ? '–'
      : esc(
          /^[A-Z]{3}$/.test(currency) && currency !== 'UNK'
            ? new Intl.NumberFormat('en-GB', { style: 'currency', currency }).format(amount)
            : num(amount),
        );
  const downloads = markets.reduce((s, m) => s + m.downloads, 0);
  const pct = (n) => (downloads ? ((n / downloads) * 100).toFixed(1) + '%' : '–');
  const share = markets
    .filter((m) => m.downloads > 0)
    .slice(0, 4)
    .map((m) => [label(m.code), m.downloads]);
  const remainder = downloads - share.reduce((s, t) => s + t[1], 0);
  if (remainder > 0) share.push(['Others', remainder]);
  const leader = markets.find((m) => m.downloads > 0 && m.code !== '??');
  const rising =
    compare &&
    markets
      .filter((m) => m.downloads > m.previous && m.previous > 0 && m.code !== '??')
      .sort((a, b) => b.downloads - b.previous - (a.downloads - a.previous))[0];
  let title = 'Check the sales mix',
    action = 'Review subscription renewals and refunds before changing your store listing.';
  if (pick) {
    title = 'Check pricing in ' + label(pick.code);
    action = `<b>${esc(pick.name)}</b> had ${num(pick.downloads)} downloads and no paid units here. It recorded ${num(pick.elsewhere)} paid units elsewhere. Check local prices and offer availability before testing a change.`;
  } else if (rising) {
    title = 'Investigate growth in ' + label(rising.code);
    action = `Downloads rose from ${num(rising.previous)} to ${num(rising.downloads)}, the largest gain among existing markets. Check acquisition sources${rising.leader ? ' for <b>' + esc(rising.leader) + '</b>' : ''} before investing in localisation.`;
  } else if (leader) {
    title = 'Review ' + label(leader.code);
    action = `This storefront accounts for ${pct(leader.downloads)} of recorded downloads. Check the listing language and screenshots${leader.leader ? ' for <b>' + esc(leader.leader) + '</b>' : ''} against local search terms before choosing a test.`;
  }
  const tones = ['#028978', '#5d86d7', '#9976ce', '#efa562', '#cfdbde'];
  const shares = share.length
    ? `<div class="geoSlices">${share.map((s, i) => `<span style="flex:${s[1]};background:${tones[i]}"></span>`).join('')}</div>
        <div class="geoKey">${share.map(([name, n], i) => `<div class="row"><i class="dot" style="background:${tones[i]}"></i><span>${name}</span><b>${pct(n)}</b></div>`).join('')}</div>`
    : '<p class="minor">No new app units were reported. Paid units may include purchases by existing customers.</p>';
  const table = markets
    .map((m) => {
      const diff = compare ? m.downloads - m.previous : 0;
      const change = !compare
        ? '–'
        : `<span class="geoChange ${diff > 0 ? 'up' : diff < 0 ? 'down' : ''}" title="${num(m.previous)} downloads in the preceding period">${diff > 0 ? '+' : ''}${num(diff)}</span>`;
      return `<tr>
            <td><div class="row"><span class="geoCode">${esc(m.code)}</span><div><b>${label(m.code)}</b>
            ${!data.single && m.leader ? `<small title="Top app by downloads">${esc(m.leader)}</small>` : ''}</div></div></td>
            <td class="right strong">${num(m.downloads)}</td>
            <td><div class="geoShare"><div><i style="width:${downloads ? (100 * m.downloads) / downloads : 0}%"></i></div><span>${pct(m.downloads)}</span></div></td>
            <td class="right">${change}</td>
            <td class="right">${m.paid == null ? '–' : num(m.paid)}</td>
            <td class="right strong">${fmtCash(m.amount)}</td></tr>`;
    })
    .join('');
  const status = compare
    ? `Change shows the difference in downloads from the preceding ${length} days.`
    : data.invalid_units
      ? 'Some rows lack valid units, so changes are hidden.'
      : `Change needs both periods in full. The previous period has ${prev} of ${length} daily reports.`;
  return `<div class="geoPage vstack">
        <div class="geoTop">
            <section class="box pad"><div class="row between"><h2>Download share</h2>${chip(num(downloads) + ' downloads', 'grey')}</div>${shares}</section>
            <section class="box pad geoAction"><div class="row">${tile('graph', '', 16)}<b>Next check</b></div><h2>${title}</h2><p>${action}</p></section>
        </div>
        <section class="box">
            <div class="head"><div class="row between"><h2>Storefronts</h2>${chip(days + ' / ' + length + ' days', days < length ? 'yellow' : '')}</div>
            <p class="compact">${data.single ? '' : 'The app under each market leads its downloads. '}${esc(status)}</p></div>
            <table><thead><tr><th>Market</th><th class="right">Downloads</th><th class="right">Share</th><th class="right">Change</th><th class="right">Paid units</th><th class="right">${currency ? esc(currency) + ' ' : ''}proceeds</th></tr></thead>
            <tbody>${table}</tbody></table>
        </section>
        <small>Countries reflect App Store storefronts. Downloads exclude updates and redownloads. Paid units include paid app sales, purchases and renewals across currencies. Estimated proceeds include refunds in the selected currency only. A dash means the relevant data is unavailable. ${data.missing ? 'Incomplete price rows are excluded from paid and proceeds comparisons. ' : ''}${pick ? 'Pricing checks require full current coverage, at least 10 downloads in a market and paid units elsewhere.' : ''}</small>
    </div>`;
}
