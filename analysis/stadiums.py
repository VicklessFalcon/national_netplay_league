# The stadiums of NNL: scoring environment by stadium, home picks, best characters by stadium.
import pandas as pd, numpy as np, json
I='/tmp/nnl/'
ST={0:'Mario Stadium',1:'Bowser Castle',2:'Wario Palace',3:'Yoshi Park',4:'Peach Garden',5:'DK Jungle',6:'Toy Field'}
g=pd.read_parquet(I+'g.parquet'); g=g[g.innings_played>0].copy(); g['stadium']=g.stadium_id.map(ST)
c=pd.read_parquet(I+'c.parquet'); c=c.merge(g[['game_id','stadium','season']],on='game_id')
ev=pd.read_parquet(I+'ev.parquet'); ev=ev[ev.complete&ev.game_id.isin(g.game_id)].merge(g[['game_id','stadium']],on='game_id')
def line(cs):
    S=cs.sum(numeric_only=True); den=S.at_bats+S.walks_bb+S.walks_hit+S.sac_flys
    obp=(S.hits+S.walks_bb+S.walks_hit)/den; slg=(S.singles+2*S.doubles+3*S.triples+4*S.homeruns)/S.at_bats
    return dict(AVG=S.hits/S.at_bats,OBP=obp,SLG=slg,OPS=obp+slg,Kpct=S.strikeouts/den,BBpct=(S.walks_bb+S.walks_hit)/den,ERA=27*S.earned_runs/S.outs_pitched,
        WHIP=(S.hits_allowed+S.batters_walked+S.batters_hit)/(S.outs_pitched/3),HR=int(S.homeruns),PA=int(den),d2=int(S.doubles),d3=int(S.triples))
L=line(c); lgRG=(g.away_score.sum()+g.home_score.sum())/len(g)/2; lgHRG=c.homeruns.sum()/len(g)/2
rows=[]
for s,gs in g.groupby('stadium'):
    cs=c[c.stadium==s]; l=line(cs); e=ev[ev.stadium==s]
    fair=e[e.contact_summary_id.notna()&(e.pr!=1)]; st=e[e.type_of_swing==3]
    rg=(gs.away_score.sum()+gs.home_score.sum())/len(gs)/2
    rows.append(dict(stadium=s,G=len(gs),RG=rg,HRG=l['HR']/len(gs)/2,run_factor=100*rg/lgRG,hr_factor=100*(l['HR']/len(gs)/2)/lgHRG,
       home_wpct=float((gs.home_score>gs.away_score).mean()),mercy=float((gs.innings_played<gs.innings_selected).mean()),extras=float((gs.innings_played>gs.innings_selected).mean()),
       hit_on_contact=float(fair.sr.isin([7,8,9,10]).mean()),hr_on_contact=float((fair.sr==10).mean()),star_hit=float(st.sr.isin([7,8,9,10]).mean()),
       d3G=l['d3']/len(gs)/2,**l))
S=pd.DataFrame(rows).sort_values('RG',ascending=False)
# home picks: which stadium each player hosted at (share of home games)
hp=g.groupby(['home','stadium']).size().unstack(fill_value=0)
fav=hp.apply(lambda r:pd.Series(dict(home_G=int(r.sum()),fav=r.idxmax(),fav_share=r.max()/r.sum())),axis=1).reset_index().rename(columns={'home':'name'})
hp_share=(hp.T/hp.sum(axis=1)).T.round(3)
# home record at own stadium choice
gh=g.assign(hw=(g.home_score>g.away_score).astype(int))
home_rec=gh.groupby('home').hw.agg(['size','mean']).rename(columns={'size':'HG','mean':'home_wpct'}).reset_index().rename(columns={'home':'name'})
fav=fav.merge(home_rec,on='name')
# best characters at each stadium (OPS, min 60 PA) and best pitchers (ERA, min 30 IP)
best=[]
for s,cs in c.groupby('stadium'):
    a=cs.groupby('char').agg(ab=('at_bats','sum'),h=('hits','sum'),s1=('singles','sum'),d2=('doubles','sum'),d3=('triples','sum'),hr=('homeruns','sum'),bb=('walks_bb','sum'),hbp=('walks_hit','sum'),sf=('sac_flys','sum'),outs=('outs_pitched','sum'),er=('earned_runs','sum'))
    pa=a.ab+a.bb+a.hbp+a.sf; a['OPS']=(a.h+a.bb+a.hbp)/pa+(a.s1+2*a.d2+3*a.d3+4*a.hr)/a.ab; a['PA']=pa; a['ERA']=27*a.er/a.outs.replace(0,np.nan); a['IP']=a.outs/3
    b=a[a.PA>=60].sort_values('OPS',ascending=False).head(3); p=a[a.IP>=30].sort_values('ERA').head(3)
    best.append(dict(stadium=s,bat=', '.join(f"{k} ({v:.3f})".replace('(0.','(.') for k,v in b.OPS.items()),pit=', '.join(f"{k} ({v:.2f})" for k,v in p.ERA.items()),
       hr_leader=a.hr.idxmax()+f" ({int(a.hr.max())})"))
B=pd.DataFrame(best)
S=S.merge(B,on='stadium')
by_season=g.groupby(['season','stadium']).size().unstack(fill_value=0)
by_season=(by_season.T/by_season.sum(axis=1)).T.round(3)
json.dump(dict(stadiums=json.loads(S.to_json(orient='records')),league=dict(RG=lgRG,HRG=lgHRG,**L),fav=json.loads(fav.to_json(orient='records')),
  share=json.loads(hp_share.reset_index().rename(columns={'home':'name'}).to_json(orient='records')),by_season=json.loads(by_season.reset_index().to_json(orient='records'))),open(I+'stadiums.json','w'))
pd.set_option('display.width',260); pd.set_option('display.max_columns',30)
print(S[['stadium','G','RG','run_factor','HRG','hr_factor','AVG','OPS','Kpct','ERA','home_wpct','mercy','hit_on_contact','hr_on_contact','star_hit']].round(3).to_string(index=False))
print(S[['stadium','bat','pit','hr_leader']].to_string(index=False)); print(by_season); print(fav.sort_values('home_G',ascending=False).head(12).round(2).to_string(index=False))
