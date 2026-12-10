# Standings and box-score lines by player, per season and all-time.
import pandas as pd, numpy as np, json
I='/tmp/nnl/'
g=pd.read_parquet(I+'g.parquet'); g=g[g.innings_played>0]
c=pd.read_parquet(I+'c.parquet'); c=c[c.game_id.isin(g.game_id)]
ORDER=['S4','S5','S6','S7','S8','S9','S10']
rows=[]
for side,opp,rf,ra in [('away','home','away_score','home_score'),('home','away','home_score','away_score')]:
    t=g[['game_id','season','po','date_time_start',side,opp,rf,ra,'innings_played']].copy(); t.columns=['game_id','season','po','ts','player','opp','rf','ra','inn']; rows.append(t)
pg=pd.concat(rows); pg['win']=(pg.rf>pg.ra).astype(int); pg.to_parquet(I+'pg.parquet')
def lgbase(cc):
    B=cc.sum(numeric_only=True)
    return (B.hits+B.walks_bb+B.walks_hit)/(B.at_bats+B.walks_bb+B.walks_hit+B.sac_flys),(B.singles+2*B.doubles+3*B.triples+4*B.homeruns)/B.at_bats
def line(d,s,lo,ls):
    pa=s.at_bats+s.walks_bb+s.walks_hit+s.sac_flys; obp=(s.hits+s.walks_bb+s.walks_hit)/pa; slg=(s.singles+2*s.doubles+3*s.triples+4*s.homeruns)/s.at_bats
    ip=s.outs_pitched/3
    return dict(G=len(d),W=int(d.win.sum()),L=int(len(d)-d.win.sum()),Wpct=d.win.mean(),RG=d.rf.mean(),RAG=d.ra.mean(),
      AVG=s.hits/s.at_bats,OBP=obp,SLG=slg,OPS=obp+slg,OPSp=100*(obp/lo+slg/ls-1),HR=int(s.homeruns),HRG=s.homeruns/len(d),Kpct=s.strikeouts/pa,BBpct=(s.walks_bb+s.walks_hit)/pa,
      SB=int(s.bases_stolen),ERA=27*s.earned_runs/s.outs_pitched,RA9=27*s.runs_allowed/s.outs_pitched,WHIP=(s.hits_allowed+s.batters_walked+s.batters_hit)/ip,pKpct=s.strikeouts_pitched/s.batters_faced,
      star_sw=int(s.offensive_star_swings),star_hits=int(s.star_hits),star_hit_rate=s.star_hits/s.offensive_star_swings if s.offensive_star_swings else None,star_swg=s.offensive_star_swings/len(d),
      star_pitches=int(s.star_pitches_thrown),PA=int(pa))
out=[]
for scope,gd in [('All',g)]+[(s,g[g.season==s]) for s in ORDER]:
    cc=c[c.game_id.isin(gd.game_id)]; lo,ls=lgbase(cc); pp=pg[pg.game_id.isin(gd.game_id)]
    for p,d in pp.groupby('player'):
        s=cc[cc.player==p].sum(numeric_only=True)
        r=dict(scope=scope,name=p,**line(d,s,lo,ls),seasons=int(d.season.nunique()))
        r['PO_G']=int(d.po.sum()); r['PO_W']=int(d[d.po].win.sum())
        out.append(r)
    t=pp.drop_duplicates('game_id')
    out.append(dict(scope=scope,name='_league',G=len(gd),RG=(gd.away_score.sum()+gd.home_score.sum())/len(gd)/2,OBP=lo,SLG=ls,OPS=lo+ls,
       AVG=cc.hits.sum()/cc.at_bats.sum(),HR=int(cc.homeruns.sum()),HRG=cc.homeruns.sum()/len(gd)/2,ERA=27*cc.earned_runs.sum()/cc.outs_pitched.sum(),
       star_hit_rate=cc.star_hits.sum()/cc.offensive_star_swings.sum(),star_swg=cc.offensive_star_swings.sum()/len(gd)/2,
       Kpct=cc.strikeouts.sum()/(cc.at_bats+cc.walks_bb+cc.walks_hit+cc.sac_flys).sum(),
       mercy=float((gd.innings_played<gd.innings_selected).mean()),d0=str(pd.to_datetime(gd.date_time_start.min(),unit='s').date()),d1=str(pd.to_datetime(gd.date_time_start.max(),unit='s').date())))
T=pd.DataFrame(out); T.to_parquet(I+'core.parquet')
pd.set_option('display.width',250); pd.set_option('display.max_columns',30)
print(T[T.scope=='All'].sort_values('G',ascending=False)[['name','G','W','L','Wpct','RG','RAG','OPS','OPSp','HR','ERA','WHIP','star_hit_rate','seasons']].round(3).to_string(index=False))
print(T[T.name=='_league'][['scope','G','RG','AVG','OPS','HRG','ERA','star_hit_rate','star_swg','Kpct','mercy','d0','d1']].round(3).to_string(index=False))
