/* ---------- Scouting > Breakouts: the next Parker Washington ----------
   Young QB/RB/WR/TE (first to fifth NFL season) scored on what came before this year's jumps:
   a late-season rise in production and usage, a path opening up (teammates whose contracts end or who are aging out),
   youth, efficiency, and a dynasty price the market hasn't moved yet. Game logs come from src/young.json (daily refresh). */
const BO_RANGE = { QB: [10, 22], RB: [5, 16], WR: [5, 16], TE: [3, 12] };      /* PPR points a game: bench → fantasy starter */
const BO_OPP = { QB: [18, 38], RB: [6, 20], WR: [3, 9], TE: [2, 7] };          /* opportunities a game (targets + carries; QB: attempts + carries) */
const BO_PPO = { QB: 0.47, RB: 0.85, WR: 1.7, TE: 1.6 };                       /* typical PPR points per opportunity */
const BO_AGE = { QB: 29, RB: 26, WR: 27, TE: 28 };                             /* youth credit runs out here */
const BO_BROKE = { QB: 17, RB: 12, WR: 12, TE: 9 };                            /* season PPG that counts as already broken out */
const BO_OPP_WORD = { QB: 'pass attempts and carries', RB: 'carries and targets', WR: 'targets', TE: 'targets' };
const boClamp = x => Math.max(0, Math.min(1, x));
const boTeam = t => (t === 'WSH' ? 'WAS' : t || '');

function breakoutData() {
  if (typeof YOUNG === 'undefined' || !YOUNG || !YOUNG.players) return null;
  const dyn = parseValues(SEED.dynasty), red = parseValues(SEED.redraft);
  const dBy = new Map(dyn.filter(x => x.espn).map(x => [x.espn, x])), rBy = new Map(red.filter(x => x.espn).map(x => [x.espn, x]));
  const season = YOUNG.season, C = (typeof CONTRACTS !== 'undefined' && CONTRACTS && CONTRACTS.c) || {};
  /* Every valued skill player by NFL team, to see who is leaving or blocking. */
  const byTeam = new Map();
  red.forEach(x => { if (!SKILL.includes(x.pos) || !x.team) return; const t = boTeam(x.team); if (!byTeam.has(t)) byTeam.set(t, []); byTeam.get(t).push(x); });
  const picks = dyn.filter(x => x.pos === 'PICK' && /^\d{4} /.test(x.name) && x.name.startsWith(String(season + 1)));
  const out = [];
  YOUNG.players.forEach(([id, name, pos, team0, exp, age0, weeks]) => {
    const espn = String(id), d = dBy.get(espn), r = rBy.get(espn);
    const team = boTeam((d && d.team) || team0), age = (d && d.age) || age0 || null;
    if (!BO_RANGE[pos] || !weeks || !weeks.length) return;
    const [lo, hi] = BO_RANGE[pos], [olo, ohi] = BO_OPP[pos];
    const opp = w => pos === 'QB' ? w[3] : w[2];
    const g = weeks.length, pts = weeks.reduce((s, w) => s + w[1], 0), opps = weeks.reduce((s, w) => s + opp(w), 0);
    const recent = weeks.slice(-4), early = g > 5 ? weeks.slice(0, -4) : weeks;
    const sppg = pts / g, rppg = recent.reduce((s, w) => s + w[1], 0) / recent.length;
    const sopp = opps / g, ropp = recent.reduce((s, w) => s + opp(w), 0) / recent.length, eopp = early.reduce((s, w) => s + opp(w), 0) / early.length;
    const eppg = early.reduce((s, w) => s + w[1], 0) / early.length;
    const value = d ? d.value : 0, trend = d ? d.trend : 0;
    /* Path: same-position teammates whose deals end this season, or who are aging out. WR and TE share targets. */
    const mates = (byTeam.get(team) || []).filter(x => x.espn !== espn && (x.pos === pos || (pos !== 'QB' && pos !== 'RB' && (x.pos === 'WR' || x.pos === 'TE'))));
    const leaving = [];
    let vac = 0, block = 0;
    mates.forEach(x => {
      const c = C[x.espn], ends = c && c[8] && c[8] <= season, old = x.age && x.age >= (x.pos === 'RB' ? 29 : x.pos === 'QB' ? 36 : 31);
      const w = x.pos === pos ? 1 : 0.4;
      if (ends || old) { vac += x.value * w * (ends ? 1 : 0.6); if (x.value * w >= 400) leaving.push({ name: x.name, pos: x.pos, why: ends ? 'contract ends' : 'age ' + x.age.toFixed(0) }); }
      else if (x.pos === pos && x.value > Math.max(value, 300) * 1.3 && (x.age || 30) < 29) block += x.value;
    });
    const sc = {
      form: boClamp(((0.65 * rppg + 0.35 * sppg) - lo) / (hi - lo)),
      usage: 0.5 * boClamp((ropp - olo) / (ohi - olo)) + 0.5 * boClamp(0.4 + (ropp - eopp) / Math.max(eopp, olo)),
      eff: opps >= 15 ? boClamp((pts / opps / BO_PPO[pos] - 0.75) / 0.6) : 0.4,
      path: boClamp(vac / 5000 - block / (pos === 'QB' ? 6000 : 14000) + (pos === 'QB' && ropp >= 25 ? 0.3 : 0)),
      youth: age ? boClamp((BO_AGE[pos] - age) / 4) : 0.5,
      price: value ? boClamp(1 - value / 4500) : 1
    };
    const hot = value && trend / Math.max(value, 300) > 0.5;
    if (hot) sc.price *= 0.8;
    const score = Math.round((pos === 'QB' ? 90 : 100) * (0.28 * sc.form + 0.17 * sc.usage + 0.08 * sc.eff + 0.2 * sc.path + 0.12 * sc.youth + 0.15 * sc.price));
    const pick = value && picks.length ? picks.reduce((a, b) => Math.abs(b.value - value) < Math.abs(a.value - value) ? b : a) : null;
    out.push({ id: 'e' + espn, espn, name, pos, team, exp, age, value, trend, weeks, g, tg: (YOUNG.tg || {})[team0] || 0, sppg, rppg, eppg, sopp, ropp, eopp,
      ppo: opps ? pts / opps : 0, leaving, block, sc, hot, score, pick,
      broke: g >= 6 && sppg >= BO_BROKE[pos] });
  });
  return out;
}

function boReasons(x) {
  const R = [], ow = BO_OPP_WORD[x.pos];
  const f1 = n => n.toFixed(1);
  if (x.rppg - x.eppg >= 2 && x.g > 5) R.push([x.sc.form + 0.2, 'Up to ' + f1(x.rppg) + ' PPG over his last 4 games, from ' + f1(x.eppg) + ' before']);
  else if (x.sc.form >= 0.4) R.push([x.sc.form, f1(x.rppg) + ' PPG over his last 4 games (' + f1(x.sppg) + ' for the season)']);
  if (x.ropp - x.eopp >= (x.pos === 'QB' ? 8 : x.pos === 'RB' ? 3 : 1.5) && x.g > 5) R.push([x.sc.usage + 0.15, f1(x.ropp) + ' ' + ow + ' a game lately, up from ' + f1(x.eopp)]);
  else if (x.sc.usage >= 0.55) R.push([x.sc.usage * 0.9, f1(x.ropp) + ' ' + ow + ' a game lately']);
  if (x.leaving.length && x.sc.path >= 0.2) R.push([x.sc.path + 0.1, 'Room to grow: ' + x.leaving.slice(0, 2).map(l => l.name + ' (' + l.why + ')').join(' and ')]);
  if (x.block && x.sc.path < 0.15) R.push([0.3, 'Blocked for now by a younger starter at ' + x.pos]);
  if (x.sc.eff >= 0.65 && x.g >= 4) R.push([x.sc.eff * 0.8, f1(x.ppo) + ' PPR per ' + (x.pos === 'QB' ? 'play' : x.pos === 'RB' ? 'touch' : 'target') + ', well above the ' + x.pos + ' norm']);
  if (x.age && x.sc.youth >= 0.6) R.push([x.sc.youth * 0.6, 'Only ' + x.age.toFixed(1) + ' years old']);
  if (x.sc.price >= 0.55) R.push([x.sc.price * 0.7, x.value ? 'Cheap: ' + fmt(x.value) + (x.pick ? ', about the price of a ' + x.pick.name.replace(/^(\d{4}) /, '$1 ') + ' pick' : '') : 'FantasyCalc doesn\u2019t value him yet']);
  if (x.hot) R.push([0.5, 'The market has started to notice: up ' + fmt(x.trend) + ' in 30 days']);
  return R.sort((a, b) => b[0] - a[0]).slice(0, 3).map(r => r[1]);
}

/* Weekly PPR as tiny bars, with missed weeks left as gaps; the last four games played are highlighted. */
function boSpark(x) {
  const maxW = Math.max(18, ...x.weeks.map(w => w[0] || 0)), top = Math.max(BO_RANGE[x.pos][1] * 1.4, ...x.weeks.map(w => w[1]));
  const by = new Map(x.weeks.map(w => [w[0], w[1]])), last = new Set(x.weeks.slice(-4).map(w => w[0]));
  const W = 4, gap = 1.5, H = 28;
  let bars = '';
  for (let k = 1; k <= maxW; k++) {
    const v = by.get(k), xx = (k - 1) * (W + gap);
    if (v == null) { bars += '<rect x="' + xx + '" y="' + (H - 1) + '" width="' + W + '" height="1" fill="var(--line)"/>'; continue; }
    const h = Math.max(1.5, (Math.max(0, v) / top) * H);
    bars += '<rect x="' + xx + '" y="' + (H - h).toFixed(1) + '" width="' + W + '" height="' + h.toFixed(1) + '" rx="1" fill="' + (last.has(k) ? 'var(--' + x.pos.toLowerCase() + ')' : 'var(--muted)') + '" opacity="' + (last.has(k) ? 1 : 0.45) + '"><title>Week ' + k + ': ' + v.toFixed(1) + ' PPR</title></rect>';
  }
  const lineY = (H - (BO_RANGE[x.pos][1] / top) * H).toFixed(1);
  return '<svg class="bo-spark" viewBox="0 0 ' + (maxW * (W + gap)) + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="Weekly PPR points">' +
    '<line x1="0" x2="' + (maxW * (W + gap)) + '" y1="' + lineY + '" y2="' + lineY + '" stroke="var(--line)" stroke-dasharray="2 2"/>' + bars + '</svg>';
}

function breakoutView(m) {
  const nav = scoutNav('breakouts');
  const all = breakoutData();
  if (!all) return nav + '<section class="card"><p class="muted">Breakout data appears after the next daily data refresh.</p></section>';
  const f = ui.boPos || '', avail = ui.boAvail || 'all';
  const ownerOf = x => { if (!m) return undefined; const p = m.players.get(x.id); return p ? p.owner : null; };
  const ownCell = x => {
    const o = ownerOf(x);
    if (o === undefined) return '';
    if (o == null) return '<span class="fair mid">Free agent</span>';
    const t = m.byId.get(o);
    return t ? (t.id === m.lg.myTeamId ? '<span class="fair good">Yours</span>' : '<span class="own-t">' + fteamAvatar(t, 'xs') + esc(t.abbrev || t.name) + '</span>') : '';
  };
  const keep = x => (!f || x.pos === f) && (avail === 'all' || !m || (avail === 'fa' ? ownerOf(x) == null : ownerOf(x) !== m.lg.myTeamId));
  /* This year's breakouts: rookies, or players who rose to starter-level production during the season, still priced like role players. */
  const broke = all.filter(x => x.broke && (x.exp === 0 || x.eppg < BO_BROKE[x.pos] * 0.9) && x.trend > -0.3 * x.value && (f === 'QB' || x.pos !== 'QB') && x.value && x.value <= 5000 && keep(x)).sort((a, b) => b.sppg / Math.max(b.value, 400) - a.sppg / Math.max(a.value, 400)).slice(0, 8);
  const cands = all.filter(x => !x.broke && x.value <= 4200 && (x.age == null || x.age < BO_AGE[x.pos] + 1) && (x.g >= 3 || x.exp === 0) && (x.sc.form >= 0.15 || x.sc.path >= 0.35) && keep(x))
    .sort((a, b) => b.score - a.score).slice(0, 30);
  const tierOf = s => s >= 62 ? ['Prime candidate', 'good'] : s >= 50 ? ['Strong candidate', 'mid'] : ['Deep stash', 'muted'];
  const plRow = x => playerLine({ id: x.id, espn: x.espn, name: x.name, pos: x.pos, team: x.team, value: x.value, trend: x.trend, age: x.age }, { dyn: true });
  const card = (x, i) => {
    const [tl, tc] = tierOf(x.score);
    return '<article class="bo-card">' +
      '<div class="bo-rank num">' + (i + 1) + '</div>' +
      '<div class="bo-main"><div class="bo-top">' + plRow(x) + '<div class="bo-right">' + ownCell(x) + '<b class="num">' + (x.value ? fmt(x.value) : '—') + '</b></div></div>' +
      '<div class="bo-meter"><div class="bo-bar"><span style="width:' + x.score + '%"></span></div><b class="num">' + x.score + '</b><span class="bo-tier ' + tc + '">' + tl + '</span></div>' +
      '<ul class="bo-why">' + boReasons(x).map(r => '<li>' + esc(r) + '</li>').join('') + '</ul>' +
      '<div class="bo-foot">' + boSpark(x) + '<span class="small muted">' + (x.exp === 0 ? 'Rookie' : 'Year ' + x.exp) + ' · ' + x.g + (x.tg ? ' of ' + x.tg : '') + ' games · ' + x.sppg.toFixed(1) + ' PPG</span></div>' +
      '</div></article>';
  };
  const chips = ['', 'QB', 'RB', 'WR', 'TE'].map(p => '<button class="chip' + (f === p ? ' on' : '') + '" data-act="boPos" data-pos="' + p + '">' + (p || 'All') + '</button>').join('');
  const availChips = m ? [['all', 'Everyone'], ['notmine', 'Not on my team'], ['fa', 'Free agents']].map(([k, l]) => '<button class="chip' + (avail === k ? ' on' : '') + '" data-act="boAvail" data-v="' + k + '">' + l + '</button>').join('') : '';
  const brokeHtml = broke.length ? '<section class="card mt"><h3>This year\u2019s Next Parkers</h3><p class="small muted" style="margin:-4px 0 8px">Already producing like starters in ' + YOUNG.season + ' and still cheap in dynasty. Buy now if you believe it; prices usually catch up by the summer.</p>' +
    broke.map(x => '<div class="gr bo-mini" data-act="gplayer" data-id="' + esc(x.id) + '" role="button" tabindex="0">' + plRow(x) + '<span class="gr-r">' + ownCell(x) + '<span class="small muted">' + x.sppg.toFixed(1) + ' PPG</span><b class="num">' + fmt(x.value) + '</b></span></div>').join('') + '</section>' : '';
  return nav + '<section class="head-row"><h2>Breakout finder</h2></section>' +
    '<p class="muted small lead">Who could become next year\u2019s Parker Washington or Pat Bryant: players in their first five seasons who haven\u2019t broken out yet, scored on late-season production and usage, ' +
    'a path to more work (teammates whose contracts end or who are aging out), efficiency, age and price. Values are 1QB dynasty from FantasyCalc. Game logs through ' + esc(YOUNG.asOf) + '. ' +
    'The bars show weekly PPR; colored bars are his last four games and the dashed line is starter level.</p>' +
    '<div class="row">' + chips + '</div>' + (availChips ? '<div class="row mt">' + availChips + '</div>' : '') +
    brokeHtml +
    '<h3 class="mt">Next year\u2019s candidates</h3>' +
    (cands.length ? '<div class="bo-list">' + cands.map(card).join('') + '</div>' : '<section class="card"><p class="muted">No candidates match these filters.</p></section>') +
    '<p class="muted small mt">A score is a lead, not a forecast: it can\u2019t see the draft, free agency or coaching changes. Check it again after the NFL Draft in April, when new competition shows up.</p>';
}
