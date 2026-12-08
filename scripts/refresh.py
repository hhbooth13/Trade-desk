#!/usr/bin/env python3
"""Daily data refresh for Trade Desk.

Pulls fresh FantasyCalc values (the app's starting values before a league sync),
KeepTradeCut dynasty values (blended with FantasyCalc's in dynasty leagues)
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


KTC_PICK = re.compile(r'^(\d{4}) (Early|Mid|Late) (1st|2nd|3rd|4th)$')


def refresh_ktc():
    """KeepTradeCut dynasty values (1QB and superflex) for players and rookie picks.
    The app blends these with FantasyCalc's dynasty values. Picks are renamed to FantasyCalc's style
    ("2027 1st (Early)"), and the Mid value also stands in for the generic "2027 1st"."""
    url = 'https://keeptradecut.com/dynasty-rankings?page=0&filters=QB|WR|RB|TE|RDP&format=1'
    hdr = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
           'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': 'en-US,en;q=0.9'}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=45) as r:
            html = r.read().decode('utf-8', 'replace')
        if os.environ.get('KTC_DEBUG'):
            t = re.search(r'<title>(.*?)</title>', html, re.S)
            print('KTC debug: %d chars; title=%r' % (len(html), t.group(1).strip() if t else None))
            print('KTC debug vars:', sorted(set(re.findall(r'(?:var|let|const)\s+(\w+)\s*=', html)))[:80])
            print('KTC debug urls:', sorted(set(re.findall(r'["\'](/[\w/.-]*(?:api|json|values|rankings)[\w/.?=&-]*)["\']', html, re.I)))[:40])
            i = html.find('playersArray'); print('KTC debug around:', html[max(0, i - 300):i + 500].replace('\n', ' ') if i >= 0 else 'none')
            for var in ('oneQBPlayers', 'superflexPlayers'):
                mm = re.search(var + r'\s*=\s*', html)
                if mm:
                    a, _ = json.JSONDecoder().raw_decode(html, mm.end())
                    pos = {}
                    for e in a: pos[e.get('position')] = pos.get(e.get('position'), 0) + 1
                    print('KTC debug', var, len(a), pos, 'top:', [(e.get('playerName'), (e.get('oneQBValues') or {}).get('value'), (e.get('superflexValues') or {}).get('value')) for e in sorted(a, key=lambda e: -((e.get('oneQBValues') or {}).get('value') or 0))[:5]])
                    print('KTC debug picks:', [e.get('playerName') for e in a if e.get('position') == 'RDP'][:20])
            print('KTC debug scripts:', re.findall(r'<script[^>]+src=["\']([^"\']+)', html)[:40])
            j = html.find('function ktcFetchPlayerPool'); print('KTC debug pool fn:', html[j:j + 1500].replace('\n', ' ') if j >= 0 else 'external')
            for k in ('oneQBValues', 'superflexValues', 'playerName'):
                j = html.find(k); print('KTC debug', k, j, html[max(0, j - 200):j + 300].replace('\n', ' ') if j >= 0 else '')
        m = re.search(r'playersArray\s*=\s*', html)
        arr, _ = json.JSONDecoder().raw_decode(html, m.end())
    except Exception as e:  # noqa: BLE001
        print('KeepTradeCut unavailable; keeping previous file', e)
        return
    print('KeepTradeCut page: %d entries' % len(arr) + ('; first entry keys: ' + ', '.join(sorted(arr[0].keys())) if arr and isinstance(arr[0], dict) else ''))
    if arr and isinstance(arr[0], dict):
        print('  sample:', json.dumps({k: v for k, v in arr[0].items() if k in ('playerName', 'position', 'team', 'age', 'oneQBValues', 'superflexValues')})[:600])
    rows, picks = [], {}
    for x in arr:
        name, pos = (x.get('playerName') or '').strip(), x.get('position') or ''
        one = ((x.get('oneQBValues') or {}).get('value')) or 0
        sf = ((x.get('superflexValues') or {}).get('value')) or 0
        if not name or not (one or sf):
            continue
        if pos == 'RDP':
            pm = KTC_PICK.match(name)
            if pm:
                yr, tier, rnd = pm.groups()
                picks['%s %s (%s)' % (yr, rnd, tier)] = (one, sf)
                if tier == 'Mid':
                    picks.setdefault('%s %s' % (yr, rnd), (one, sf))
            continue
        if pos in ('QB', 'RB', 'WR', 'TE'):
            rows.append([name, pos, x.get('team') or '', one, sf, x.get('age') or ''])
    rows += [[k, 'PICK', '', v[0], v[1], ''] for k, v in picks.items()]
    if len(rows) < 150:
        print('KeepTradeCut list looks incomplete (%d); keeping previous file' % len(rows))
        return
    json.dump({'asOf': date.today().isoformat(), 'players': rows}, open(os.path.join(SRC, 'ktc.json'), 'w'), separators=(',', ':'), ensure_ascii=False)
    print('KeepTradeCut:', len(rows), 'players and picks')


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


def refresh_rookie_ppg(fetch=get_json, path=None):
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


if __name__ == '__main__':
    refresh_values()
    refresh_ktc()
    refresh_players()
    refresh_jerseys()
    refresh_prospects()
    refresh_rookie_ppg()
