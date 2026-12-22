# NNL season stats page (stats.html): one row per player's character season, Alex's spreadsheet columns.
# Usage: python -I analysis/season_stats.py [tag_set_id=233] [season label=S10]  -> data/stats.json
# Source: clean Rio layer (/mnt/project-files/rio_clean, see rio.py). Characters: Bowser batting right = "Bowser R";
# within a game, the same character on one team is numbered by batting order (Char-1 bats first, Char-2 second).
# Matches Alex's sheet: ERA per 7 innings (NNL games are 7), dives = fielding action 2 (dive or slide),
# wall jumps = action 3, both from every game's play log (cut-off logs included).
# Games from Rio stat files in data/merged_games/<season>/ (e.g. merged crashed games) are added to the database games; see stat_files.py.
import sys, os, json, datetime as dt
sys.path.insert(0, '/mnt/project-files/rio_clean'); import rio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import stat_files
TS = int(sys.argv[1]) if len(sys.argv) > 1 else 233
SEASON = sys.argv[2] if len(sys.argv) > 2 else 'S10'
OUT = sys.argv[3] if len(sys.argv) > 3 else 'data/stats.json'
INN = 7  # innings per NNL game, for ERA and K per game

q, sql = rio.q, rio.con.sql
added = stat_files.add(rio, TS, stat_files.season_files(SEASON))
sql(f"""create or replace temp table g as select * from games where tag_set_id={TS} and innings_played>0""")
sql("""create or replace temp table b as select *, case when char='Bowser' and not lefty_bat then 'Bowser R' else char end ch
 from box where game_id in (select game_id from g)""")
sql("""create or replace temp table b2 as select *, ch||'-'||row_number() over (partition by game_id,team_id,ch order by roster_loc) label from b""")

# runs scored (runners reaching home), fielding plays
# a runner crossing on the play that makes the third out doesn't score
sql("""create or replace temp table rs as select r.cgs_id, count(*) r from runners r join events e on e.game_id=r.game_id and e.event_num=r.last_event
 where r.game_id in (select game_id from g) and r.result_base=4 and e.outs+coalesce(e.result_num_of_outs,0)<3 group by 1""")
sql("""create or replace temp table fp as select fld_id cgs_id, sum((fld_action=2)::int) dives, sum((fld_action=2 and result_num_of_outs>0)::int) dive_outs,
 sum((fld_action=3)::int) wall_jumps, sum((fld_jump=1)::int) jump_catches from events where game_id in (select game_id from g) and fld_id is not null group by 1""")

# pitcher wins and losses: the go-ahead-for-good event is the last one that starts with the winner not ahead.
# W = winner's pitcher on the mound most recently at that point (their starter if they had not pitched yet).
# L = loser's pitcher facing that batter. No 5-inning starter rule (7-inning games, short outings).
sql("""create or replace temp table ev as select e.game_id, e.event_num, e.half_inning, e.away_score, e.home_score, e.pit_id,
 case when g.winner=g.away then 0 else 1 end wteam,
 case when g.winner=g.away then e.away_score-e.home_score else e.home_score-e.away_score end lead
 from events e join g using(game_id) where g.winner is not null""")
sql("""create or replace temp table ga as select game_id, max(event_num) ga_ev from ev where lead<=0 group by 1""")
sql("""create or replace temp table wl as
 with x as (select ev.*, ga.ga_ev from ev join ga using(game_id)),
 lpit as (select game_id, pit_id from x where event_num=ga_ev),
 wpit as (select game_id, arg_max(pit_id, event_num) pit_id from x where half_inning=1-wteam and event_num<=ga_ev group by 1),
 wfirst as (select game_id, arg_min(pit_id, event_num) pit_id from x where half_inning=1-wteam group by 1)
 select x.game_id, coalesce(wpit.pit_id, wfirst.pit_id) w_id, lpit.pit_id l_id from (select distinct game_id from x) x
 left join wpit using(game_id) left join wfirst using(game_id) left join lpit using(game_id)""")
sql("""create or replace temp table dec as select w_id cgs_id, 1 w, 0 l from wl union all select l_id, 0, 1 from wl""")

A = q("""select b2.user owner, b2.label, b2.ch char,
 count(distinct b2.game_id) gp, sum(at_bats) ab, sum(hits) h, sum(singles) s1, sum(doubles) d2, sum(triples) d3, sum(homeruns) hr,
 sum(rbi) rbi, sum(walks_bb) bb, sum(walks_hit) hbp, sum(sac_flys) sf, sum(strikeouts) so, sum(bases_stolen) sb, sum(star_hits) star_hits, sum(big_plays) big_plays, sum(outs_at_p+outs_at_c+outs_at_1b+outs_at_2b+outs_at_3b+outs_at_ss+outs_at_lf+outs_at_cf+outs_at_rf) fld_outs,
 coalesce(sum(rs.r),0) r,
 sum((outs_pitched>0 or batters_faced>0)::int) app, sum(batters_faced) bf, sum(outs_pitched) outs, sum(earned_runs) er, sum(runs_allowed) ra,
 sum(strikeouts_pitched) k, sum(batters_walked) obb, sum(batters_hit) ohbp, sum(hits_allowed) oh, sum(homeruns_allowed) ohr,
 sum(pitches_thrown) p, sum(star_pitches_thrown) star_p,
 coalesce(sum(d.w),0) w, coalesce(sum(d.l),0) l,
 coalesce(sum(fp.dives),0) dives, coalesce(sum(fp.dive_outs),0) dive_outs, coalesce(sum(fp.wall_jumps),0) wall_jumps, coalesce(sum(fp.jump_catches),0) jump_catches
 from b2 left join rs using(cgs_id) left join fp using(cgs_id)
 left join (select cgs_id, sum(w) w, sum(l) l from dec group by 1) d using(cgs_id)
 group by all""")
A = A.fillna(0)
for c in A.columns:
    if c not in ('owner', 'label', 'char'): A[c] = A[c].astype(int)

# team games per owner (for qualifying: 2 IP per series = 1 IP per team game)
TG = q("select u, count(*) tg from (select away u from g union all select home from g) group by 1").set_index('u').tg.to_dict()
G = q("select count(*) n, min(date) d0, max(date) d1, sum(complete::int) comp from g").iloc[0]
L = A.sum(numeric_only=True)
pa = lambda x: x.ab + x.bb + x.hbp + x.sf
lgOBP = (L.h + L.bb + L.hbp) / pa(L); lgSLG = (L.s1 + 2 * L.d2 + 3 * L.d3 + 4 * L.hr) / L.ab
lgERA = INN * 3 * L.er / L.outs
league = dict(AVG=L.h / L.ab, OBP=lgOBP, SLG=lgSLG, OPS=lgOBP + lgSLG, ERA=lgERA, WHIP=3 * (L.obb + L.ohbp + L.oh) / L.outs,
              HR_per_PA=L.hr / pa(L), K_per_IP=3 * L.k / L.outs)

rows = []
for _, x in A.iterrows():
    PA = int(pa(x)); tb = int(x.s1 + 2 * x.d2 + 3 * x.d3 + 4 * x.hr); ip = x.outs / 3
    obp = (x.h + x.bb + x.hbp) / PA if PA else None; slg = tb / x.ab if x.ab else None
    avg = x.h / x.ab if x.ab else None
    era = INN * x.er / ip if ip else None
    rows.append(dict(
        char=x.label, owner=x.owner, gp=int(x.gp), tg=int(TG.get(x.owner, 0)),
        H=int(x.h), AB=int(x.ab), S=int(x.s1), D=int(x.d2), T=int(x.d3), HR=int(x.hr), XBH=int(x.d2 + x.d3 + x.hr), TB=tb, RBI=int(x.rbi),
        BB=int(x.bb), HBP=int(x.hbp), SF=int(x.sf), SO=int(x.so), PA=PA, SB=int(x.sb), R=int(x.r), StarH=int(x.star_hits),
        AVG=avg, OBP=obp, SLG=slg, OPS=(obp + slg) if obp is not None and slg is not None else None,
        OPSp=100 * (obp / lgOBP + slg / lgSLG - 1) if obp is not None and slg is not None else None,
        ISO=(slg - avg) if slg is not None else None,
        BF=int(x.bf), IP=round(ip, 4), ER=int(x.er), RA=int(x.ra), K=int(x.k), OBB=int(x.obb + x.ohbp), OH=int(x.oh), OHR=int(x.ohr),
        W=int(x.w), L=int(x.l), P=int(x.p), StarP=int(x.star_p), App=int(x.app),
        ERA=era, ERAm=100 * era / lgERA if era is not None else None,
        WHIP=(x.obb + x.ohbp + x.oh) / ip if ip else None,
        KBB=x.k / (x.obb + x.ohbp) if ip and (x.obb + x.ohbp) else None,
        PK=x.p / x.k if x.k else None, PIP=x.p / ip if ip else None, KIP=x.k / ip if ip else None,
        OAVG=x.oh / (x.bf - x.obb - x.ohbp) if ip and x.bf - x.obb - x.ohbp > 0 else None,
        BigPlays=int(x.big_plays), FldOuts=int(x.fld_outs), Dives=int(x.dives), DiveOuts=int(x.dive_outs), WallJumps=int(x.wall_jumps), JumpCatches=int(x.jump_catches)))

r6 = lambda v: None if v is None else round(float(v), 6)
for r in rows:
    for k, v in r.items():
        if isinstance(v, float): r[k] = r6(v)
out = dict(season=SEASON, tag_set=TS, games=int(G.n), complete=int(G.comp), first=str(G.d0)[:10], last=str(G.d1)[:10],
           pulled=rio.state(show=False)['pulled_at'][:10], built=dt.date.today().isoformat(), innings=INN,
           league={k: r6(v) for k, v in league.items()}, team_games=TG, rows=rows,
           merged=[{**{k: g[k] for k in ('away', 'home', 'away_score', 'home_score')}, 'date': str(g['date'])} for g in added])
json.dump(out, open(OUT, 'w'), separators=(',', ':'))
print(f"{SEASON}: {G.n} games {str(G.d0)[:10]}..{str(G.d1)[:10]}, {len(rows)} character seasons, league AVG {league['AVG']:.3f} ERA {lgERA:.2f}")
if added: print('from stat files:', ', '.join(f"{g['date']} {g['away']} {g['away_score']} at {g['home']} {g['home_score']}" for g in added))
print('wins', int(A.w.sum()), 'losses', int(A.l.sum()))
