#!/usr/bin/env python3
"""Daily data refresh for Trade Desk.

Pulls fresh FantasyCalc values (the app's starting values before a league sync)
and every scouting prospect's current size, class and season stats from ESPN,
then writes them into src/. The build step turns src/ into index.html.
Each source is optional: if one is down, the last good data stays in place.
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src')
UA = {'User-Agent': 'Mozilla/5.0 (TradeDesk daily refresh)'}
SEASON = date.today().year if date.today().month >= 3 else date.today().year - 1


def get_json(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                print('  failed:', url, e, file=sys.stderr)
                return None
            time.sleep(2 * (i + 1))


_MEMO = {}
def get_cached(url):
    """get_json, remembered for the run: rosters, schedules and game logs are shared by several steps."""
    if url not in _MEMO:
        _MEMO[url] = get_json(url)
    return _MEMO[url]


def refresh_values():
    """FantasyCalc 1QB, 12-team PPR values in the app's seed format."""
    for dyn, fname in ((False, 'seed_redraft.txt'), (True, 'seed_dynasty.txt')):
        j = get_json('https://api.fantasycalc.com/values/current?isDynasty=%s&numQbs=1&numTeams=12&ppr=1' % ('true' if dyn else 'false'))
        if not isinstance(j, list) or len(j) < 100:
            print('FantasyCalc', fname, 'unavailable; keeping previous file')
            continue
        lines = []
        for x in j:
            p = x.get('player') or {}
            if not x.get('value'):
                continue
            lines.append('|'.join(str(v) for v in [p.get('name', ''), p.get('position', ''), p.get('maybeTeam') or '', p.get('espnId') or '',
                                                   x['value'], p.get('maybeAge') or '', x.get('trend30Day') or 0]))
        open(os.path.join(SRC, fname), 'w').write('\n'.join(lines) + '\n')
        print('FantasyCalc', fname, len(lines), 'players')


def num(s):
    try:
        return float(str(s).replace(',', ''))
    except ValueError:
        return 0.0


def fmt_int(v):
    return '{:,}'.format(int(round(v)))


def season_line(categories, season):
    """Pick the given season's row for each stat category, keyed by label."""
    out = {}
    for c in categories or []:
        rows = [r for r in c.get('statistics', []) if (r.get('season') or {}).get('year') == season]
        if rows:
            out[c['name']] = dict(zip(c.get('labels', []), rows[-1].get('stats', [])))
    return out


def stat_text(pos, cats):
    p, r, c = cats.get('passing'), cats.get('rushing'), cats.get('receiving')
    if pos == 'QB' and p:
        s = '%s yds · %s TD · %s INT' % (fmt_int(num(p.get('YDS'))), int(num(p.get('TD'))), int(num(p.get('INT'))))
        if r and num(r.get('YDS')) >= 300:
            s += ' · %s rush yds' % fmt_int(num(r.get('YDS')))
        if r and num(r.get('TD')) >= 3:
            s += ' · %s rush TD' % int(num(r.get('TD')))
        return s
    if pos == 'RB' and r:
        s = '%s car · %s yds · %s TD' % (int(num(r.get('CAR'))), fmt_int(num(r.get('YDS'))), int(num(r.get('TD'))))
        if c and num(c.get('REC')) >= 15:
            s += ' · %s rec' % int(num(c.get('REC')))
        return s
    if pos in ('WR', 'TE') and c:
        return '%s rec · %s yds · %s TD' % (int(num(c.get('REC'))), fmt_int(num(c.get('YDS'))), int(num(c.get('TD'))))
    return None


CLASS = {'Freshman': 'Fr', 'Sophomore': 'So', 'Junior': 'Jr', 'Senior': 'Sr', 'Graduate Student': 'Gr'}


def prospect(name, pos, school, fetch=get_json):
    s = fetch('https://site.web.api.espn.com/apis/search/v2?limit=15&type=player&query=' + urllib.parse.quote(name))
    if not s:
        return None
    hits = [x for r in s.get('results', []) for x in r.get('contents', []) if x.get('description') == 'NCAAF']
    words = [w for w in school.lower().split() if len(w) > 2]
    hit = next((x for x in hits if words and all(w in (x.get('subtitle') or '').lower() for w in words)), None)
    if not hit:
        return None
    aid = hit['uid'].split('a:')[1]
    a = fetch('https://site.web.api.espn.com/apis/common/v3/sports/football/college-football/athletes/' + aid) or {}
    at = a.get('athlete', a)
    st = fetch('https://site.web.api.espn.com/apis/common/v3/sports/football/college-football/athletes/' + aid + '/stats') or {}
    out = {'espn': aid}
    line = stat_text(pos, season_line(st.get('categories'), SEASON))
    if line:
        out['stats'] = line
    years = sorted({(r.get('season') or {}).get('year') for c in (st.get('categories') or []) for r in c.get('statistics', []) if (r.get('season') or {}).get('year')})
    career = []
    for y in years:
        t = stat_text(pos, season_line(st.get('categories'), y))
        if t:
            career.append([y, t])
    if career:
        out['career'] = career
    if at.get('displayHeight'):
        out['ht'] = at['displayHeight'].replace("' ", "'")
    w = re.match(r'(\d+)', at.get('displayWeight') or '')
    if w:
        out['wt'] = int(w.group(1))
    if CLASS.get(at.get('displayExperience')):
        out['cls'] = CLASS[at['displayExperience']]
    return out


POS_IDS = {1: 'QB', 2: 'RB', 3: 'WR', 4: 'TE', 5: 'K', 16: 'D/ST'}


def refresh_players():
    """Every active NFL player ESPN lists at QB/RB/WR/TE/K/DST, for the app's player search."""
    url = 'https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/%d/players?scoringPeriodId=0&view=players_wl' % SEASON
    req = urllib.request.Request(url, headers=dict(UA, **{'x-fantasy-filter': json.dumps({'filterActive': {'value': True}})}))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.loads(r.read().decode('utf-8'))
    except Exception as e:  # noqa: BLE001
        print('ESPN player list unavailable; keeping previous file', e)
        return
    rows = []
    for p in j:
        if p.get('defaultPositionId') not in POS_IDS:
            continue
        owned = (p.get('ownership') or {}).get('percentOwned')
        rows.append([p['id'], p.get('fullName', ''), p['defaultPositionId'], p.get('proTeamId', 0), round(owned, 1) if owned is not None else None])
    if len(rows) < 500:
        print('ESPN player list looks incomplete (%d); keeping previous file' % len(rows))
        return
    rows.sort(key=lambda r: -(r[4] or 0))
    json.dump({'asOf': date.today().isoformat(), 'players': rows}, open(os.path.join(SRC, 'players.json'), 'w'), separators=(',', ':'), ensure_ascii=False)
    print('ESPN players:', len(rows))


def refresh_jerseys():
    """Jersey numbers for every NFL roster (ESPN team rosters use the same player ids as fantasy)."""
    out = {}
    for tid in list(range(1, 31)) + [33, 34]:
        url = 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/%d/roster' % tid
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                j = json.loads(r.read().decode('utf-8'))
        except Exception as e:  # noqa: BLE001
            print('roster', tid, 'unavailable', e)
            continue
        for g in j.get('athletes') or []:
            for a in g.get('items') or []:
                pos = ((a.get('position') or {}).get('abbreviation') or '')
                if pos in ('QB', 'RB', 'WR', 'TE', 'K', 'PK', 'FB') and a.get('jersey') not in (None, ''):
                    out[str(a['id'])] = str(a['jersey'])
    if len(out) < 300:
        print('Jersey list looks incomplete (%d); keeping previous file' % len(out))
        return
    json.dump({'asOf': date.today().isoformat(), 'n': out}, open(os.path.join(SRC, 'jerseys.json'), 'w'), separators=(',', ':'))
    print('Jerseys:', len(out))


def refresh_prospects():
    js = open(os.path.join(SRC, 'rookies.js')).read()
    rows = re.findall(r"^  \['((?:[^'\\]|\\.)*)', '(QB|RB|WR|TE)', '((?:[^'\\]|\\.)*)'", js, re.M)
    path = os.path.join(SRC, 'rookie_stats.json')
    old = json.load(open(path)) if os.path.exists(path) else {}
    new = {}
    for name, pos, school in rows:
        name, school = name.replace("\\'", "'"), school.replace("\\'", "'")
        try:
            got = prospect(name, pos, school)
        except Exception as e:  # noqa: BLE001
            print('  error', name, e, file=sys.stderr)
            got = None
        new[name] = got or (old.get('players') or {}).get(name) or {}
        time.sleep(0.3)
    found = sum(1 for v in new.values() if v.get('stats'))
    if found < len(rows) * 0.5:
        print('ESPN prospect data looks incomplete (%d of %d); keeping previous file' % (found, len(rows)))
        return
    json.dump({'asOf': date.today().isoformat(), 'season': SEASON, 'players': new}, open(path, 'w'), indent=1, ensure_ascii=False)
    print('Prospects updated:', found, 'of', len(rows))


def rookie_ppr(names, stats):
    """Standard PPR for one game log row (same scoring as the app's player pages)."""
    def g(k):
        if k not in names:
            return 0.0
        try:
            return float(str(stats[names.index(k)]).replace(',', '') or 0)
        except (ValueError, IndexError):
            return 0.0
    return (g('passingYards') * 0.04 + g('passingTouchdowns') * 4 - g('interceptions') * 2
            + g('rushingYards') * 0.1 + g('rushingTouchdowns') * 6
            + g('receptions') + g('receivingYards') * 0.1 + g('receivingTouchdowns') * 6 - g('fumblesLost') * 2)


def rookie_season(gl):
    """(games, total PPR) over the regular season in an ESPN game log."""
    types = gl.get('seasonTypes') or []
    reg = next((s for s in types if 'Regular' in (s.get('displayName') or '')), None) or (types[0] if types else {})
    cats = reg.get('categories') or []
    evs = (cats[0].get('events') or []) if cats else []
    names = gl.get('names') or []
    return len(evs), sum(rookie_ppr(names, e.get('stats') or []) for e in evs)


def refresh_rookie_ppg(fetch=get_cached, path=None):
    """Season PPR points per game for this year's NFL rookies (skill positions), from ESPN rosters and game logs."""
    rookies, team_games = [], {}
    for tid in list(range(1, 31)) + [33, 34]:
        j = fetch('https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/%d/roster' % tid) or {}
        team = (j.get('team') or {}).get('abbreviation') or ''
        sched = fetch('https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/%d/schedule' % tid) or {}
        team_games[team] = sum(1 for ev in sched.get('events') or []
                               if (ev.get('seasonType') or {}).get('type', 2) == 2
                               and ((((ev.get('competitions') or [{}])[0]).get('status') or {}).get('type') or {}).get('completed'))
        for grp in j.get('athletes') or []:
            for a in grp.get('items') or []:
                pos = ((a.get('position') or {}).get('abbreviation') or '')
                if pos in ('QB', 'RB', 'WR', 'TE') and ((a.get('experience') or {}).get('years') == 0):
                    rookies.append((str(a['id']), a.get('displayName') or a.get('fullName') or '', pos, team))
    out = []
    for aid, name, pos, team in rookies:
        gl = fetch('https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/' + aid + '/gamelog') or {}
        g, total = rookie_season(gl)
        if g:
            out.append({'n': name, 'pos': pos, 'team': team, 'g': g, 'tg': team_games.get(team) or 0, 't': round(total, 1), 'ppg': round(total / g, 1)})
        time.sleep(0.3)
    out.sort(key=lambda r: -r['ppg'])
    if len(out) < 40:
        print('Rookie points look incomplete (%d); keeping previous file' % len(out))
        return
    path = path or os.path.join(SRC, 'rookie_ppg.json')
    json.dump({'asOf': date.today().isoformat(), 'season': SEASON, 'players': out}, open(path, 'w'), indent=1, ensure_ascii=False)
    print('Rookie points:', len(out))


def game_weeks(gl):
    """[[week, PPR points, opportunities], ...] for each regular-season game in an ESPN game log, oldest first.
    Opportunities: targets + carries for RB/WR/TE, pass attempts + carries for QB (the app picks by position)."""
    types = gl.get('seasonTypes') or []
    reg = next((s for s in types if 'Regular' in (s.get('displayName') or '')), None) or (types[0] if types else {})
    names = gl.get('names') or []
    meta = gl.get('events') or {}
    seen, rows = set(), []
    for cat in reg.get('categories') or []:
        for e in cat.get('events') or []:
            eid = str(e.get('eventId') or '')
            if eid in seen:
                continue
            seen.add(eid)
            st = e.get('stats') or []
            g = lambda k: num(st[names.index(k)]) if k in names and names.index(k) < len(st) else 0.0
            tg = g('receivingTargets') if 'receivingTargets' in names else round(g('receptions') * 1.35)
            opp = tg + g('rushingAttempts')
            qb = g('passingAttempts') + g('rushingAttempts')
            m = meta.get(eid) or {}
            rows.append((m.get('week') or 0, m.get('gameDate') or '', [round(rookie_ppr(names, st), 1), int(opp), int(qb)]))
    if rows and all(r[0] for r in rows):
        rows.sort(key=lambda r: r[0])
    elif rows and all(r[1] for r in rows):
        rows.sort(key=lambda r: r[1])
    else:
        rows.reverse()  # ESPN lists the newest game first
    return [[r[0]] + r[2] for r in rows]


def refresh_young(fetch=get_cached, path=None, max_exp=5):
    """Week-by-week PPR and usage for young QB/RB/WR/TE (first to fifth NFL season) for the Breakouts view.
    ESPN's experience count is 0 for rookies and then counts the current season (a second-year player shows 2), so max_exp=5 means
    up to a fifth season. Writes src/young.json: {asOf, season, tg: {team: completed games}, players: [[espn id, name, pos, team, ESPN experience, age,
    [[week, PPR, targets+carries, pass attempts+carries], ...]], ...]}."""
    cands, tg = [], {}
    for tid in list(range(1, 31)) + [33, 34]:
        j = fetch('https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/%d/roster' % tid) or {}
        team = (j.get('team') or {}).get('abbreviation') or ''
        sched = fetch('https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/%d/schedule' % tid) or {}
        tg[team] = sum(1 for ev in sched.get('events') or []
                       if (ev.get('seasonType') or {}).get('type', 2) == 2
                       and ((((ev.get('competitions') or [{}])[0]).get('status') or {}).get('type') or {}).get('completed'))
        for grp in j.get('athletes') or []:
            for a in grp.get('items') or []:
                pos = ((a.get('position') or {}).get('abbreviation') or '')
                yrs = (a.get('experience') or {}).get('years')
                if pos in ('QB', 'RB', 'WR', 'TE') and isinstance(yrs, int) and yrs <= max_exp and (a.get('age') or 0) <= 28:
                    cands.append((str(a['id']), a.get('displayName') or a.get('fullName') or '', pos, team, yrs, a.get('age') or None))
    out = []
    for aid, name, pos, team, yrs, age in cands:
        url = 'https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/' + aid + '/gamelog'
        fresh = url not in _MEMO
        gl = fetch(url) or {}
        weeks = game_weeks(gl)
        if weeks and sum(w[1] for w in weeks) > 0:
            out.append([int(aid), name, pos, team, yrs, age, weeks])
        if fresh and fetch is get_cached:
            time.sleep(0.25)
    if len(out) < 150:
        print('Young-player game logs look incomplete (%d); keeping previous file' % len(out))
        return
    path = path or os.path.join(SRC, 'young.json')
    json.dump({'asOf': date.today().isoformat(), 'season': SEASON, 'tg': tg, 'players': out}, open(path, 'w'), separators=(',', ':'), ensure_ascii=False)
    print('Young players:', len(out))


def contract_end(seasons, team, signed):
    """Last season of the current deal and the cash still owed after this season, from OverTheCap's year-by-year table.
    Void years (on the books for cap purposes but paying nothing) don't count."""
    end, left = None, 0.0
    for y in seasons:
        try:
            yr = int(y.get('year'))
        except (TypeError, ValueError):
            continue  # the 'Total' row
        if y.get('team') != team or yr < signed:
            continue
        cash, base = y.get('cash_paid'), y.get('base_salary') or 0
        if (cash if cash is not None else base) > 0:
            end = max(end or yr, yr)
            if yr > SEASON:
                left += cash if cash is not None else base
    return end, round(left, 3)


def refresh_contracts():
    """Contracts for every QB/RB/WR/TE/K from OverTheCap, via nflverse's free daily export on GitHub.
    The .rds file carries OverTheCap's year-by-year table (read with scripts/rds.py, no extra packages);
    nflverse's player table maps OverTheCap players to ESPN ids. Writes src/contracts.json:
    {espn_id: [team, year signed, years, total $M, per-year $M, guaranteed $M, OverTheCap page, current 1/0,
               last season of the deal, $M still owed after this season]}."""
    import csv, io
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import rds
    base = 'https://github.com/nflverse/nflverse-data/releases/download/'
    try:
        with urllib.request.urlopen(urllib.request.Request(base + 'contracts/historical_contracts.rds', headers=UA), timeout=180) as r:
            rows = rds.frame_rows(rds.read_rds(r.read()))
        with urllib.request.urlopen(urllib.request.Request(base + 'players/players.csv', headers=UA), timeout=120) as r:
            people = list(csv.DictReader(io.StringIO(r.read().decode('utf-8'))))
    except Exception as e:  # noqa: BLE001
        print('Contracts unavailable', e)
        return
    by_gsis = {x['gsis_id']: x['espn_id'] for x in people if x.get('espn_id')}
    by_otc = {x['otc_id']: x['espn_id'] for x in people if x.get('espn_id') and x.get('otc_id')}
    f = lambda v: round(float(v or 0), 3)
    best = {}
    for x in rows:
        if x.get('position') not in ('QB', 'RB', 'WR', 'TE', 'K', 'FB'):
            continue
        espn = (by_gsis.get(x.get('gsis_id') or '') or by_otc.get(str(x.get('otc_id') or '')) or '').split('.')[0]
        if not espn:
            continue
        cur = bool(x.get('is_active'))
        try:
            signed, years = int(x['year_signed']), int(x['years'])
        except (TypeError, ValueError):
            continue
        seasons = rds.frame_rows(x['season_history']) if getattr(x.get('season_history'), 'attr', {}).get('names') else []
        end, left = contract_end(seasons, x.get('team'), signed)
        if not end:  # OverTheCap's yearly table hasn't caught up with this deal yet
            end, left = signed + years - 1, None
        # A deal OverTheCap no longer marks current is kept only if it still runs through this season.
        if not cur and end < SEASON:
            continue
        rank = (cur, signed, f(x.get('value')))
        if espn not in best or rank > best[espn][0]:
            page = (x.get('player_page') or '').replace('https://overthecap.com/player/', '').strip('/')
            best[espn] = (rank, [x.get('team'), signed, years, f(x.get('value')), f(x.get('apy')), f(x.get('guaranteed')), page, 1 if cur else 0, end, left])
    out = {k: v[1] for k, v in best.items()}
    if len(out) < 400:
        print('Contract list looks incomplete (%d); keeping previous file' % len(out))
        return
    json.dump({'asOf': date.today().isoformat(), 'season': SEASON, 'c': out}, open(os.path.join(SRC, 'contracts.json'), 'w'), separators=(',', ':'), ensure_ascii=False)
    print('Contracts:', len(out))

if __name__ == '__main__':
    refresh_values()
    refresh_players()
    refresh_jerseys()
    refresh_prospects()
    refresh_rookie_ppg()
    refresh_young()
    refresh_contracts()
