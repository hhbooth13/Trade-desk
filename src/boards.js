/* ---------- Analyst big boards for the 2027 class ----------
   Only fantasy rookie rankings are used (TheBigBoard 1QB); real NFL draft boards don't predict fantasy value.
   "depth" is how many players each board lists, so an unranked prospect reads "not in top N". Refreshed by the Monday check-in. */
const BOARDS = [
  { key: 'tbb', name: 'TheBigBoard 1QB', type: 'dynasty', date: '2026-12-14', depth: 48, url: 'https://www.thebigboard.gg/dynasty/rookie-rankings-2027',
    ranks: { 'Jeremiah Smith': 1, 'Charlie Becker': 2, 'Jadan Baugh': 3, 'Nick Marsh': 4, 'Nate Frazier': 5, 'Ahmad Hardy': 6, 'KJ Duff': 7, 'Cam Coleman': 8, 'Kewan Lacy': 9, 'Mark Fletcher Jr.': 10, 'Ryan Coleman-Williams': 11, "Trey'Dez Green": 12, 'Isaac Brown': 13, 'Jamari Johnson': 14, 'Hollywood Smothers': 15, "J'Koby Williams": 16, 'Justice Haynes': 17, 'Jahiem White': 18, 'Mario Craver': 19, 'Drew Mestemaker': 20, 'DeSean Bishop': 21, 'LJ Martin': 22, 'CJ Carr': 23, 'Darian Mensah': 24, 'Arch Manning': 25, 'Dante Moore': 26, 'Raleek Brown': 27, 'Quintrevion Wisner': 28, 'CJ Baxter': 29, 'Ryan Wingo': 30, 'Ian Strong': 31, 'Duce Robinson': 33, 'Darius Taylor': 34, 'Isaiah Sategna III': 35, 'Bryant Wesco Jr.': 36, 'Nyck Harbor': 37, "A'Marion Peterson": 38, 'Eric Singleton Jr.': 39, 'Isaiah Augustave': 41, 'LaNorris Sellers': 44, 'Cayden Lee': 45 } }
];
/* Only boards published in the last 7 days count; older ones are left out everywhere. */
const BOARD_MAX_DAYS = 7;
function boardFresh(b) { return Date.now() - new Date(b.date + 'T12:00:00').getTime() <= BOARD_MAX_DAYS * 864e5; }
function boardRanks(name) {
  const live = BOARDS.filter(boardFresh);
  const out = live.map(b => ({ b, rank: b.ranks[name] || null }));
  const avg = type => { const r = out.filter(x => x.b.type === type && x.rank).map(x => x.rank); return r.length ? { avg: r.reduce((a, c) => a + c, 0) / r.length, n: r.length, of: live.filter(b => b.type === type).length } : null; };
  return { rows: out, dyn: avg('dynasty'), nfl: avg('nfl') };
}
