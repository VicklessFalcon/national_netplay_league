# NNL recap: build cached base tables from the Rio Parquet copy.
import duckdb, pandas as pd, numpy as np, sys
D='/mnt/project-files/rio_data/'; OUT='/tmp/nnl/'
SEASON={31:'S4',59:'S5',93:'S6',119:'S7',127:'S7',151:'S8',192:'S9',233:'S10'}
PLAYOFF={127}
con=duckdb.connect(); con.sql("SET memory_limit='6GB'")
con.register('sm',pd.DataFrame({'tsid':list(SEASON),'season':list(SEASON.values()),'po':[k in PLAYOFF for k in SEASON]}))
con.sql(f"""create table g as select g.*, gh.tag_set_id, sm.season, sm.po, ua.username away, uh.username home
 from '{D}game.parquet' g join '{D}game_history.parquet' gh using(game_id) join sm on sm.tsid=gh.tag_set_id
 join '{D}rio_user.parquet' ua on ua.id=g.away_player_id join '{D}rio_user.parquet' uh on uh.id=g.home_player_id""")
con.sql(f"create table c as select c.*, u.username player, case when ch.name='Bowser' and not c.batting_hand then 'Bowser R' else ch.name end char from '{D}character_game_summary.parquet' c join g using(game_id) join '{D}rio_user.parquet' u on u.id=c.user_id join '{D}character.parquet' ch on ch.char_id=c.char_id")
con.sql(f"""create table e as select e.*, p.type_of_swing, p.in_strikezone, p.pitch_type, p.charge_pitch_type, p.star_pitch, p.ball_position_strikezone bps, p.contact_summary_id,
 cs.type_of_contact, cs.primary_result pr, cs.secondary_result sr, cs.ball_power, cs.frame_of_swing_upon_contact frame, cs.charge_power_up, cs.charge_power_down,
 cs.ball_x_landing_pos lx, cs.ball_z_landing_pos lz, cs.ball_hang_time hang, cs.ball_max_height hmax, cs.ball_horiz_angle hang_h, cs.ball_vert_angle vang,
 cs.fielding_summary_id, fs.manual_select, fs.action, fs.jump, fs.position fpos, fs.fielder_character_game_summary_id fcid
 from '{D}event.parquet' e join g using(game_id)
 left join '{D}pitch_summary.parquet' p on p.id=e.pitch_summary_id
 left join '{D}contact_summary.parquet' cs on cs.id=p.contact_summary_id
 left join '{D}fielding_summary.parquet' fs on fs.id=cs.fielding_summary_id""")
con.sql(f"create table r as select r.* from '{D}runner.parquet' r join g using(game_id)")
con.sql("""create table comp as with f as (select * from e qualify row_number() over (partition by game_id order by event_num)=1),
 l as (select * from e qualify row_number() over (partition by game_id order by event_num desc)=1),
 rs as (select l.game_id, (select count(*) from r where r.result_base=4 and r.id in (l.runner_on_0,l.runner_on_1,l.runner_on_2,l.runner_on_3)) n from l)
 select l.game_id from l join f using(game_id) join rs using(game_id) join g using(game_id)
 where f.inning=1 and f.half_inning=0 and f.away_score=0 and f.home_score=0
  and l.away_score + case when l.half_inning=0 then rs.n else 0 end = g.away_score
  and l.home_score + case when l.half_inning=1 then rs.n else 0 end = g.home_score""")
# 1.9.x-safe remap of batter/pitcher/catcher/fielder to the right team (same roster slot); identity on 2.x
con.sql("""create table ev as select e.*, cb.player bat, cp.player pit, cb.char bchar, cp.char pchar, cb.batting_hand bhand, cb.id bcid, cp.id pcid,
  ff.player fld, ff.char fchar, (e.game_id in (select game_id from comp)) complete
 from e join c cb0 on cb0.id=e.batter_id join c cb on cb.game_id=e.game_id and cb.roster_loc=cb0.roster_loc and cb.team_id=e.half_inning
 join c cp0 on cp0.id=e.pitcher_id join c cp on cp.game_id=e.game_id and cp.roster_loc=cp0.roster_loc and cp.team_id=1-e.half_inning
 left join c ff0 on ff0.id=e.fcid left join c ff on ff.game_id=e.game_id and ff.roster_loc=ff0.roster_loc and ff.team_id=1-e.half_inning""")
# runner remap: runner team = batting team
con.sql("""create table rr as select r.*, cr.player runner, cr.char rchar from r join c c0 on c0.id=r.runner_character_game_summary_id
 join e on e.game_id=r.game_id and r.id in (e.runner_on_1,e.runner_on_2,e.runner_on_3) 
 join c cr on cr.game_id=r.game_id and cr.roster_loc=c0.roster_loc and cr.team_id=e.half_inning""")
for t in ['g','c','ev','r','rr','comp']:
    con.sql(f"copy {t} to '{OUT}{t}.parquet' (format parquet)")
print(con.sql("select season, count(*) games, sum((game_id in (select game_id from comp))::int) complete from g group by 1 order by 1").df())
print(con.sql("select count(*) from e").fetchall(), con.sql("select count(*) from ev").fetchall())
