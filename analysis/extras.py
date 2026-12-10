# Characters, head-to-head, experience curve.
import pandas as pd, numpy as np, json
I='/tmp/nnl/'
g=pd.read_parquet(I+'g.parquet'); g=g[g.innings_played>0]
c=pd.read_parquet(I+'c.parquet'); c=c[c.game_id.isin(g.game_id)].merge(g[['game_id','season','away_player_id','home_player_id','away_score','home_score']],on='game_id')
c['win']=np.where(c.team_id==0,c.away_score>c.home_score,c.home_score>c.away_score)
ORDER=['S4','S5','S6','S7','S8','S9','S10']
teams=len(g)*2
S=c.sum(numeric_only=True)
lgOBP=(S.hits+S.walks_bb+S.walks_hit)/(S.at_bats+S.walks_bb+S.walks_hit+S.sac_flys); lgSLG=(S.singles+2*S.doubles+3*S.triples+4*S.homeruns)/S.at_bats
ch=c.groupby('char').agg(apps=('game_id','size'),capt=('captain','sum'),win=('win','mean'),pa=('plate_appearances','sum'),ab=('at_bats','sum'),hits=('hits','sum'),d2=('doubles','sum'),d3=('triples','sum'),
   hr=('homeruns','sum'),s1=('singles','sum'),bb=('walks_bb','sum'),hbp=('walks_hit','sum'),sf=('sac_flys','sum'),rbi=('rbi','sum'),k=('strikeouts','sum'),
   outs=('outs_pitched','sum'),er=('earned_runs','sum'),kp=('strikeouts_pitched','sum'),bf=('batters_faced','sum')).reset_index()
den=ch.ab+ch.bb+ch.hbp+ch.sf
ch['AVG']=ch.hits/ch.ab; ch['OBP']=(ch.hits+ch.bb+ch.hbp)/den; ch['SLG']=(ch.s1+2*ch.d2+3*ch.d3+4*ch.hr)/ch.ab; ch['OPS']=ch.OBP+ch.SLG
ch['OPSp']=100*(ch.OBP/lgOBP+ch.SLG/lgSLG-1); ch['Kpct']=ch.k/den; ch['HRG']=ch.hr/ch.apps; ch['RBIG']=ch.rbi/ch.apps
ch['IP']=ch.outs/3; ch['ERA']=np.where(ch.outs>=150,27*ch.er/ch.outs.replace(0,np.nan),np.nan); ch['pKpct']=np.where(ch.outs>=150,ch.kp/ch.bf.replace(0,np.nan),np.nan)
ch=ch.sort_values('apps',ascending=False)
cap=c[c.captain==1].groupby(['player','char']).size().reset_index(name='n').sort_values('n',ascending=False)
fav_cap=cap.groupby('player').head(3).groupby('player').apply(lambda d:', '.join(f"{a} ({b})" for a,b in zip(d.char,d.n))).rename('captains').reset_index()
pg=pd.read_parquet(I+'pg.parquet'); pg=pg[pg.game_id.isin(g.game_id)].sort_values('ts')
h2h=pg.groupby(['player','opp']).agg(G=('win','size'),W=('win','sum'),RF=('rf','sum'),RA=('ra','sum')).reset_index()
pg['n']=pg.groupby('player').cumcount()+1
bins=[0,20,40,60,80,100,200]; lab=['1-20','21-40','41-60','61-80','81-100','101+']
pg['bin']=pd.cut(pg.n,bins,labels=lab)
exp=pg.groupby('bin',observed=True).win.mean()
# per-player first-half vs second-half of their NNL games
fh=pg.groupby('player').apply(lambda d:pd.Series(dict(G=len(d),first=d.win.iloc[:len(d)//2].mean(),second=d.win.iloc[len(d)//2:].mean()))).reset_index()
# season standings with rank
core=pd.read_parquet(I+'core.parquet')
json.dump(dict(chars=ch.round(4).to_dict('records'),captains=fav_cap.to_dict('records'),h2h=h2h.to_dict('records'),exp=exp.round(4).to_dict(),improve=fh.round(4).to_dict('records')),open(I+'extras.json','w'),indent=1,default=float)
print(ch.head(15)[['char','apps','capt','win','AVG','OBP','SLG','OPSp','hr','rbi','ERA']].round(3).to_string(index=False))
print(exp.round(3)); print(fav_cap.head(10).to_string())
