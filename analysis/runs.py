# RE24, wOBA/wRC+, win probability (WPA), late & close, walk-offs, comebacks, excitement. Complete-log games only for play-by-play.
import pandas as pd, numpy as np, json
I='/tmp/nnl/'
g=pd.read_parquet(I+'g.parquet'); g=g[g.innings_played>0]; game=g.set_index('game_id')
c=pd.read_parquet(I+'c.parquet'); c=c[c.game_id.isin(g.game_id)]
ev=pd.read_parquet(I+'ev.parquet'); ev=ev[ev.complete&ev.game_id.isin(g.game_id)].sort_values(['game_id','event_num']).reset_index(drop=True)
ev['occ']=ev[['runner_on_1','runner_on_2','runner_on_3']].notna().astype(int).values@np.array([1,2,4])
ev['bat_score']=np.where(ev.half_inning==0,ev.away_score,ev.home_score); ev['fld_score']=np.where(ev.half_inning==0,ev.home_score,ev.away_score)
ev['half_idx']=(ev.inning-1)*2+ev.half_inning
ev['nxt_game']=ev.game_id.shift(-1); ev['nxt_away']=ev.away_score.shift(-1); ev['nxt_home']=ev.home_score.shift(-1)
last=ev.game_id!=ev.nxt_game
ev.loc[last,'nxt_away']=ev.game_id.map(game.away_score)[last]; ev.loc[last,'nxt_home']=ev.game_id.map(game.home_score)[last]
ev['bat_next']=np.where(ev.half_inning==0,ev.nxt_away,ev.nxt_home)
end_bat=ev.groupby(['game_id','half_idx']).bat_next.transform('last'); ev['runs_rest']=end_bat-ev.bat_score
pa=ev[ev.result_of_ab!=0].copy()
RE=pa.groupby(['outs','occ']).runs_rest.mean()
nxt=ev.shift(-1)
pa['n_same']=((nxt.loc[pa.index,'game_id']==pa.game_id)&(nxt.loc[pa.index,'half_idx']==pa.half_idx)).values
pa['re_before']=[RE.get((o,b),0) for o,b in zip(pa.outs,pa.occ)]
pa['re_after']=[RE.get((o,b),0) if s else 0 for o,b,s in zip(nxt.loc[pa.index,'outs'],nxt.loc[pa.index,'occ'],pa.n_same)]
pa['runs_play']=pa.bat_next-pa.bat_score; pa['re24']=pa.re_after-pa.re_before+pa.runs_play
G={1:'K',2:'BB',3:'HBP',7:'1B',8:'2B',9:'3B',10:'HR',11:'ROE',12:'ROE'}
pa['grp']=pa.result_of_ab.map(G).fillna('Out')
LW=pa.groupby('grp').re24.mean(); wt={k:LW[k]-LW['Out'] for k in ['BB','HBP','1B','2B','3B','HR']}
S=c.sum(numeric_only=True); den=S.at_bats+S.walks_bb+S.walks_hit+S.sac_flys; lgOBP=(S.hits+S.walks_bb+S.walks_hit)/den
raw=lambda s:(wt['BB']*s.walks_bb+wt['HBP']*s.walks_hit+wt['1B']*s.singles+wt['2B']*s.doubles+wt['3B']*s.triples+wt['HR']*s.homeruns)/(s.at_bats+s.walks_bb+s.walks_hit+s.sac_flys)
scale=lgOBP/raw(S); lgRPA=(g.away_score.sum()+g.home_score.sum())/den
weights={k:round(v*scale,3) for k,v in wt.items()}
# win expectancy: logistic on run-expectancy-adjusted lead over remaining time (same model as the All-Star league recap)
w=ev.copy(); w['sel']=w.game_id.map(game.innings_selected); R0=RE.get((0,0),0)
fa_=np.maximum(w.sel-w.inning,0); fh_=fa_+(w.half_inning==0)
w['re']=[RE.get((o,b),0) for o,b in zip(w.outs,w.occ)]
w['adj']=(w.home_score-w.away_score)+np.where(w.half_inning==1,w.re,0)+fh_*R0-np.where(w.half_inning==0,w.re,0)-fa_*R0
w['x']=w.adj/np.sqrt(fa_+fh_+(3-w.outs)/3+0.5)
y=(w.game_id.map(game.home_score)>w.game_id.map(game.away_score)).astype(float).values
Xm=np.c_[np.ones(len(w)),w.x.values]; beta=np.zeros(2)
for _ in range(25):
    p=1/(1+np.exp(-Xm@beta)); W_=p*(1-p); beta+=np.linalg.solve(Xm.T@(Xm*W_[:,None]),Xm.T@(y-p))
ev['we']=1/(1+np.exp(-(beta[0]+beta[1]*w.x.values)))   # home win prob before each event
fin=(ev.game_id.map(game.home_score)>ev.game_id.map(game.away_score)).astype(float)
ev['we_next']=np.where(ev.game_id==ev.nxt_game,ev.we.shift(-1),fin)
pa=pa.join(ev[['we','we_next']])
pa['wpa']=np.where(pa.half_inning==1,pa.we_next-pa.we,pa.we-pa.we_next)
sel=pa.game_id.map(game.innings_selected)
pa['late_close']=(pa.inning>=sel)&((pa.bat_score-pa.fld_score).abs()<=1)
pa.to_parquet(I+'pa.parquet')
# walk-offs: home team takes the lead on the final PA in the bottom of the last inning+
lastpa=pa.groupby('game_id').tail(1)
wo=lastpa[(lastpa.half_inning==1)&(lastpa.inning>=lastpa.game_id.map(game.innings_selected))&(lastpa.bat_score<=lastpa.fld_score)&(lastpa.game_id.map(game.home_score)>lastpa.game_id.map(game.away_score))]
# comebacks: biggest deficit the winner overcame
ev['lead_home']=ev.home_score-ev.away_score
mm=ev.groupby('game_id').lead_home.agg(['min','max'])
cb=[]
for gid,r in game.iterrows():
    if gid not in mm.index: continue
    homewin=r.home_score>r.away_score
    deficit=-mm.loc[gid,'min'] if homewin else mm.loc[gid,'max']
    win,lose=(r.home,r.away) if homewin else (r.away,r.home)
    cb.append(dict(game_id=gid,winner=win,loser=lose,deficit=int(deficit),score=f"{max(r.home_score,r.away_score)}-{min(r.home_score,r.away_score)}",season=r.season,date=str(pd.to_datetime(r.date_time_start,unit='s').date())))
cb=pd.DataFrame(cb)
# excitement: sum of |WP swing| per game, lead changes, ties
ev['sw']=(ev.we_next-ev.we).abs()
ex=[]
for gid,d in ev.groupby('game_id'):
    r=game.loc[gid]; lh=np.sign(d.lead_home.values); nz=lh[lh!=0]
    homewin=r.home_score>r.away_score; win,lose=(r.home,r.away) if homewin else (r.away,r.home)
    ex.append(dict(game_id=gid,winner=win,loser=lose,score=f"{max(r.home_score,r.away_score)}-{min(r.home_score,r.away_score)}",inn=int(r.innings_played),
      lead_changes=int((np.diff(nz)!=0).sum()),ties=int(((lh[1:]==0)&(lh[:-1]!=0)).sum()),excite=float(d.sw.sum()),season=r.season,po=bool(r.po),date=str(pd.to_datetime(r.date_time_start,unit='s').date())))
ex=pd.DataFrame(ex).sort_values('excite',ascending=False)
# top plays
RES={1:'strikeout',2:'walk',3:'hit by pitch',7:'single',8:'double',9:'triple',10:'home run',11:'error',12:'error',13:'sac fly',14:'sac',4:'out',5:'out',6:'out'}
tp=pa.reindex(pa.wpa.abs().sort_values(ascending=False).index).head(12)
plays=[dict(batter=r.bat,pitcher=r.pit,play=RES.get(int(r.result_of_ab),'play'),wpa_pct=round(100*r.wpa,1),
   situation=f"{'bottom' if r.half_inning else 'top'} {int(r.inning)}, {int(r.outs)} out, down {int(r.fld_score-r.bat_score)}" if r.fld_score>r.bat_score else f"{'bottom' if r.half_inning else 'top'} {int(r.inning)}, {int(r.outs)} out, {'tied' if r.fld_score==r.bat_score else 'up '+str(int(r.bat_score-r.fld_score))}",
   season=game.loc[r.game_id,'season'],date=str(pd.to_datetime(game.loc[r.game_id,'date_time_start'],unit='s').date())) for _,r in tp.iterrows()]
out=[]
for p_,d in pa.groupby('bat'):
    s=c[c.player==p_].sum(numeric_only=True); dn=s.at_bats+s.walks_bb+s.walks_hit+s.sac_flys
    woba=raw(s)*scale; wrcp=(((woba-lgOBP)/scale+lgRPA)/lgRPA)*100
    pd_=pa[pa.pit==p_]
    def ops(x):
        h=x.grp.isin(['1B','2B','3B','HR']); tb=x.grp.map({'1B':1,'2B':2,'3B':3,'HR':4}).fillna(0)
        ab=~x.grp.isin(['BB','HBP'])&~x.result_of_ab.isin([13,14]); on=h|x.grp.isin(['BB','HBP'])
        dd=ab.sum()+x.grp.isin(['BB','HBP']).sum()+(x.result_of_ab==13).sum()
        return (on.sum()/dd if dd else np.nan)+(tb.sum()/ab.sum() if ab.sum() else np.nan)
    lc=d[d.late_close]
    out.append(dict(name=p_,wOBA=woba,wRCp=wrcp,RE24=d.re24.sum(),RE24_pit=-pd_.re24.sum(),WPA_bat=d.wpa.sum(),WPA_pit=-pd_.wpa.sum(),
       LC_PA=len(lc),LC_OPS=ops(lc),OPS_pbp=ops(d),walkoffs=int((wo.bat==p_).sum()),comebacks=int(((cb.winner==p_)&(cb.deficit>=3)).sum())))
T=pd.DataFrame(out); T['WPA']=T.WPA_bat+T.WPA_pit
# xRuns: context-neutral linear weights (every HR worth the same whatever the bases/outs); runs above average, sac bunts (13) dropped
xp=pa[pa.result_of_ab!=13].copy(); xp['v']=xp.grp.map(wt).fillna(0); lgv=xp.v.mean()
T['XR']=T.name.map(xp.groupby('bat').v.agg(lambda v:(v-lgv).sum())); T['XR_pit']=T.name.map(xp.groupby('pit').v.agg(lambda v:(lgv-v).sum()))
T.to_parquet(I+"runvalue.parquet")
json.dump(dict(weights=weights,scale=scale,lgRPA=lgRPA,beta=beta.tolist(),walkoffs=len(wo),complete_games=int(ev.game_id.nunique()),
  RE={f"{o}-{b}":v for (o,b),v in RE.items()},plays=plays,comebacks=cb.sort_values(['deficit','date'],ascending=[False,False]).head(10).to_dict('records'),
  exciting=ex.head(10).to_dict('records'),avg_excite=float(ex.excite.mean())),open(I+'runs.json','w'),indent=1,default=str)
pd.set_option('display.width',250)
print(weights, 'scale',round(scale,3),'beta',beta,'walkoffs',len(wo))
print(T.sort_values('WPA',ascending=False).round(2).to_string(index=False))
print(pd.DataFrame(plays).head(6).to_string()); print(cb.sort_values('deficit',ascending=False).head(5).to_string()); print(ex.head(5).to_string())
