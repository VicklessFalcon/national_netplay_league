# Add games from Rio stat files (.json) to the NNL season stats, for games the Rio database doesn't have
# or only has part of, such as a crashed game whose files were merged into one.
#
# Put each file in data/merged_games/<season>/ (e.g. data/merged_games/S10/). season_stats.py picks them up.
# Check a file first:  python -I analysis/stat_files.py 233 path/to/file.json
#
# Three keys can be added at the top of a file by hand:
#   "Replaces": [database game ids]   drop these database games (e.g. the crashed part, if it was uploaded)
#   "DifferentFrom": [database game ids]   these are other games with the same matchup around the same day
#   "CountAs": {"Away": {"Magikoopa(G)": "Magikoopa(B)"}}   the player picked the wrong colour; count it as the other one
import sys, json, glob, os, datetime as dt
import pandas as pd

BOX_DEF = {'batters_faced': 'Batters Faced', 'runs_allowed': 'Runs Allowed', 'earned_runs': 'Earned Runs', 'batters_walked': 'Batters Walked',
           'batters_hit': 'Batters Hit', 'hits_allowed': 'Hits Allowed', 'homeruns_allowed': 'HRs Allowed', 'pitches_thrown': 'Pitches Thrown',
           'strikeouts_pitched': 'Strikeouts', 'star_pitches_thrown': 'Star Pitches Thrown', 'big_plays': 'Big Plays', 'outs_pitched': 'Outs Pitched'}
BOX_OFF = {'at_bats': 'At Bats', 'hits': 'Hits', 'singles': 'Singles', 'doubles': 'Doubles', 'triples': 'Triples', 'homeruns': 'Homeruns',
           'sac_flys': 'Sac Flys', 'strikeouts': 'Strikeouts', 'walks_bb': 'Walks (4 Balls)', 'walks_hit': 'Walks (Hit)', 'rbi': 'RBI',
           'bases_stolen': 'Bases Stolen', 'star_hits': 'Star Hits'}
POS = ['P', 'C', '1B', '2B', '3B', 'SS', 'LF', 'CF', 'RF']


def num(v):
    return int(str(v).replace(',', ''))


def action(s):
    """Fielder Action (code or text) to database code: 0 none, 2 slide or dive, 3 wall jump."""
    if type(s) is int: return s
    t = str(s).lower()
    if t == 'none': return 0
    if 'slid' in t or 'div' in t: return 2
    if 'wall' in t: return 3
    raise ValueError(f'unknown Fielder Action {s!r}')


def when(v):
    """Start date of a game: epoch seconds in a coded file, text in a decoded one."""
    v = str(v)
    if v.isdigit(): return dt.datetime.fromtimestamp(int(v), dt.timezone.utc).date()
    return dt.datetime.strptime(' '.join(v.split()), '%a %b %d %H:%M:%S %Y').date()


def read(path, n, users, chars):
    """Read stat file number n, coded or decoded. chars maps character ids and names to names. Returns (game row, box rows, event rows, runner rows, problems)."""
    d = json.load(open(path, encoding='utf-8')); bad = []
    gid = -n                                    # negative ids can't clash with database ids
    who = []
    for side in ('Away', 'Home'):
        name = str(d[f'{side} Player'])
        if name.lower() not in users: bad.append(f'{side} player {name!r} is not a Rio username')
        who.append(users.get(name.lower(), name))
    score = [num(d['Away Score']), num(d['Home Score'])]
    ident = {(t, r): gid * 100 - (t * 9 + r) for t in (0, 1) for r in range(9)}

    count_as = [d.get('CountAs', {}).get(side, {}) for side in ('Away', 'Home')]; used = set()
    box = []
    for c in d['Character Game Stats'].values():
        t, r = num(c['Team']), num(c['RosterID']); D, O = c['Defensive Stats'], c['Offensive Stats']
        name = chars.get(c['CharID']); swap = count_as[t]
        if name in swap: used.add((t, name)); name = chars.get(swap[name])
        if name is None: bad.append(f"unknown character {c['CharID']!r}")
        outs = dict.fromkeys(POS, 0)
        for part in D['Outs Per Position']:
            for p, v in part.items(): outs[p] += num(v)
        box.append(dict(cgs_id=ident[t, r], game_id=gid, team_id=t, roster_loc=r, char=name, user=who[t], lefty_bat=c['Batting Hand'] in (1, 'Left'),
                        **{k: num(D[v]) for k, v in BOX_DEF.items()}, **{k: num(O[v]) for k, v in BOX_OFF.items()},
                        **{f'outs_at_{p.lower()}': v for p, v in outs.items()}))
    bad += [f'CountAs names {x!r}, who is not on that team' for t in (0, 1) for x in count_as[t] if (t, x) not in used]
    if sorted((b['team_id'], b['roster_loc']) for b in box) != sorted(ident): bad.append('the box score does not have 9 characters on each team')

    ev, run, prev = [], [], None
    for i, e in enumerate(d['Events']):         # numbered in file order, since merged parts can both start at 0
        half, aw, hm, outs = num(e['Half Inning']), num(e['Away Score']), num(e['Home Score']), num(e['Outs'])
        now = (num(e['Inning']), half, aw, hm)
        if prev and (now[:2] < prev[:2] or aw < prev[2] or hm < prev[3]):
            bad.append(f'play log goes backwards at event {i}: inning {prev[0]}, score {prev[2]}-{prev[3]} then inning {now[0]}, score {aw}-{hm}')
        prev = now
        f = e.get('Pitch', {}).get('Contact', {}).get('First Fielder')
        ev.append(dict(game_id=gid, event_num=i, half_inning=half, away_score=aw, home_score=hm, outs=outs,
                       pit_id=ident[1 - half, num(e['Pitcher Roster Loc'])], result_num_of_outs=num(e['Num Outs During Play']),
                       fld_id=ident[1 - half, num(f['Fielder Roster Location'])] if f else None,
                       fld_action=action(f['Fielder Action']) if f else None, fld_jump=num(f['Fielder Jump']) if f else None))
        for k in ('Runner Batter', 'Runner 1B', 'Runner 2B', 'Runner 3B'):
            if k in e and num(e[k]['Runner Result Base']) == 4:
                run.append(dict(cgs_id=ident[half, num(e[k]['Runner Roster Loc'])], game_id=gid, result_base=4, last_event=i))

    # The box score, play log and final score have to agree, or one of the merged parts was dropped or counted twice.
    # Real games are off by a run or two at times (about 1.5% of NNL games for runs allowed), so those checks allow 2.
    HIT = ('Single', 'Double', 'Triple', 'HR', 7, 8, 9, 10)
    log_hits = [sum(num(e['Half Inning']) == t and e['Result of AB'] in HIT for e in d['Events']) for t in (0, 1)]
    team_of = {x['cgs_id']: x['team_id'] for x in box}; log_runs = [0, 0]
    for r in run:
        x = ev[r['last_event']]
        if x['outs'] + x['result_num_of_outs'] < 3: log_runs[team_of[r['cgs_id']]] += 1
    all_runners = tuple(int(x) for x in str(d['Version']).split('.')[:2]) >= (2, 2)   # older clients don't log every runner who scores
    s = lambda rows, k: sum(b[k] for b in rows)
    for t, side in enumerate(('Away', 'Home')):
        mine, theirs = [b for b in box if b['team_id'] == t], [b for b in box if b['team_id'] == 1 - t]
        if abs(s(theirs, 'runs_allowed') - score[t]) > 2: bad.append(f"{side} score is {score[t]} but opposing pitchers allowed {s(theirs, 'runs_allowed')}")
        if all_runners and abs(log_runs[t] - score[t]) > 2: bad.append(f'{side} score is {score[t]} but the play log has {log_runs[t]} runs')
        if abs(s(mine, 'hits') - log_hits[t]) > 2: bad.append(f"{side} has {s(mine, 'hits')} hits in the box score but {log_hits[t]} in the play log")
        if s(mine, 'hits') != s(theirs, 'hits_allowed'): bad.append(f"{side} has {s(mine, 'hits')} hits but opposing pitchers allowed {s(theirs, 'hits_allowed')}")
        if s(mine, 'strikeouts') != s(theirs, 'strikeouts_pitched'): bad.append(f"{side} struck out {s(mine, 'strikeouts')} times but opposing pitchers have {s(theirs, 'strikeouts_pitched')}")

    game = dict(game_id=gid, date=when(d['Date - Start']), away=who[0], home=who[1], away_score=score[0], home_score=score[1],
                winner=who[0] if score[0] > score[1] else who[1] if score[1] > score[0] else None,
                innings_played=num(d['Innings Played']), complete=not bad, tag=num(d['TagSetID']), replaces=[num(x) for x in d.get('Replaces', [])],
                different=[num(x) for x in d.get('DifferentFrom', [])])
    return game, box, ev, run, bad


def add(rio, tag_set, paths):
    """Put the files' games into rio's games, box, events and runners views. Stops, changing nothing, if any file has a problem."""
    if not paths: return []
    users = {u.lower(): u for u in rio.q("select username from raw_rio_user where username is not null").username}
    chars = {k: x.name for x in rio.q("select char_id, name from raw_character").itertuples(index=False) for k in (int(x.char_id), x.name)}
    G, B, E, R, stop = [], [], [], [], []
    for n, p in enumerate(sorted(paths), 1):
        try:
            g, b, e, r, bad = read(p, n, users, chars)
        except (KeyError, ValueError, AttributeError) as x:
            stop.append(f'{os.path.basename(p)}: not a complete Rio stat file ({type(x).__name__}: {x})'); continue
        if g['tag'] != tag_set: bad.append(f"game mode is tag set {g['tag']}, not {tag_set}")
        # File and database game ids differ, so look for the same matchup (same away and home) within a day.
        near = rio.q(f"""select game_id, date, away_score, home_score from games where tag_set_id={tag_set} and away='{g['away']}' and home='{g['home']}'
          and abs(date_diff('day', date, date '{g['date']}'))<=1""")
        for x in near.itertuples():
            if x.game_id not in g['replaces'] + g['different']:
                bad.append(f'the database already has this matchup: game {x.game_id}, {str(x.date)[:10]}, {x.away_score}-{x.home_score}. '
                           f'If it is the same game, add "Replaces": [{x.game_id}] to the file to use the file instead. If not, add "DifferentFrom": [{x.game_id}]')
        for o in G:
            if (o['away'], o['home'], o['date']) == (g['away'], g['home'], g['date']): bad.append('another file has the same matchup and date')
        stop += [f'{os.path.basename(p)}: {m}' for m in bad]
        G.append(g); B += b; E += e; R += r
    if stop: raise SystemExit('Stat files not added:\n  ' + '\n  '.join(stop))

    gone = sorted({x for g in G for x in g['replaces']})
    keep = f"where game_id not in ({','.join(map(str, gone))})" if gone else ''
    frames = dict(games=pd.DataFrame([{**{k: v for k, v in g.items() if k not in ('tag', 'replaces', 'different')}, 'tag_set_id': tag_set} for g in G]),
                  box=pd.DataFrame(B), events=pd.DataFrame(E), runners=pd.DataFrame(R))
    for t, f in frames.items():
        rio.con.register(f'file_{t}', f)
        rio.con.sql(f"""create or replace view {t} as select * from read_parquet('{rio.R}{t}.parquet') {keep}
          union all by name select * from file_{t}""")
    return G


def season_files(season, root='data/merged_games'):
    return sorted(glob.glob(os.path.join(root, season, '*.json')))


if __name__ == '__main__':
    sys.path.insert(0, '/mnt/project-files/rio_clean'); import rio
    for g in add(rio, int(sys.argv[1]), sys.argv[2:]):
        print(f"OK: {g['date']} {g['away']} {g['away_score']} at {g['home']} {g['home_score']}, {g['innings_played']} innings")
