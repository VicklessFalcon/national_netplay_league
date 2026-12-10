# NNL training (friendly) games: records by player and season, and training volume vs official results.
import duckdb, pandas as pd, numpy as np, json
D='/mnt/project-files/rio_data/'; I='/tmp/nnl/'
TR={61:'S5',62:'S5',92:'S6',117:'S7',150:'S8',193:'S9',231:'S10'}
con=duckdb.connect(); con.register('tm',pd.DataFrame({'tsid':list(TR),'season':list(TR.values())}))
g=con.sql(f"""select g.game_id, tm.season, ua.username away, uh.username home, g.away_score, g.home_score, g.innings_played from '{D}game.parquet' g join '{D}game_history.parquet' gh using(game_id) join tm on tm.tsid=gh.tag_set_id
 join '{D}rio_user.parquet' ua on ua.id=g.away_player_id join '{D}rio_user.parquet' uh on uh.id=g.home_player_id where g.innings_played>0""").df()
rows=[]
for side,opp,rf,ra in [('away','home','away_score','home_score'),('home','away','home_score','away_score')]:
    t=g[['game_id','season',side,opp,rf,ra]].copy(); t.columns=['game_id','season','name','opp','rf','ra']; rows.append(t)
pg=pd.concat(rows); pg['win']=(pg.rf>pg.ra).astype(int)
def agg(d): return pd.Series(dict(TG=len(d),TW=int(d.win.sum()),TL=int(len(d)-d.win.sum()),TWpct=d.win.mean(),TRG=d.rf.mean(),TRAG=d.ra.mean()))
allp=pg.groupby('name').apply(agg).reset_index()
bys=pg.groupby(['season','name']).apply(agg).reset_index()
core=pd.read_parquet(I+'core.parquet')
off=core[core.name!='_league'][['scope','name','G','Wpct']]
m=bys.merge(off,left_on=['season','name'],right_on=['scope','name'],how='left')
# does training volume go with better official results that season? (players with 5+ official games)
mm=m[m.G>=5]
r=float(np.corrcoef(mm.TG,mm.Wpct)[0,1]) if len(mm)>3 else None
tot=g.groupby('season').size().to_dict()
out=dict(games=int(len(g)),by_season=tot,players=json.loads(allp.to_json(orient='records')),seasons=json.loads(m.drop(columns=['scope']).to_json(orient='records')),r_volume_wpct=r,n_pairs=int(len(mm)),
  official_wpct_overall=json.loads(core[(core.scope=='All')&(core.name!='_league')][['name','Wpct']].to_json(orient='records')))
json.dump(out,open(I+'training.json','w'))
print(len(g), tot, 'r',r, len(mm)); print(allp.sort_values('TG',ascending=False).head(12).round(3).to_string(index=False))
