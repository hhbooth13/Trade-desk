/* ---------- Analyst big boards for the 2027 class ----------
   Only fantasy rookie rankings are used (TheBigBoard 1QB); real NFL draft boards don't predict fantasy value.
   "depth" is how many players each board lists, so an unranked prospect reads "not in top N". Refreshed by the Monday check-in. */
const BOARDS = [
  { key: 'tbb', name: 'TheBigBoard 1QB', type: 'dynasty', date: '2026-12-24', depth: 48, url: 'https://www.thebigboard.gg/dynasty/rookie-rankings-2027',
    ranks: { 'Jeremiah Smith': 1, 'Charlie Becker': 2, 'Jadan Baugh': 3, 'Nick Marsh': 4, 'Nate Frazier': 5, 'Ahmad Hardy': 6, 'KJ Duff': 7, 'Kewan Lacy': 8, 'Cam Coleman': 9, 'Ryan Coleman-Williams': 10, 'Mark Fletcher Jr.': 11, "Trey'Dez Green": 12, 'Isaac Brown': 13, 'Jamari Johnson': 14, 'Hollywood Smothers': 15, "J'Koby Williams": 16, 'Justice Haynes': 17, 'Jahiem White': 18, 'Drew Mestemaker': 19, 'Mario Craver': 20, 'DeSean Bishop': 21, 'Darian Mensah': 22, 'CJ Carr': 23, 'Arch Manning': 24, 'LJ Martin': 25, 'Raleek Brown': 26, 'Quintrevion Wisner': 27, 'CJ Baxter': 28, 'Ryan Wingo': 29, 'Ian Strong': 30, 'Duce Robinson': 32, 'Isaiah Sategna III': 33, 'Bryant Wesco Jr.': 34, 'Nyck Harbor': 35, 'Eric Singleton Jr.': 36, "A'Marion Peterson": 37, 'Isaiah Augustave': 38, 'Cayden Lee': 39, 'Anthony Evans III': 43, 'Jayden Maiava': 44, 'Terrance Carter Jr.': 48 } }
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
