# Pitch-level measures (complete-log games): plate approach, contact, star swings, pitching, fielding (OAA), baserunning.
import pandas as pd, numpy as np, json
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import cross_val_predict
from sklearn.metrics import roc_auc_score
I='/tmp/nnl/'
g=pd.read_parquet(I+'g.parquet'); g=g[g.innings_played>0]
ev=pd.read_parquet(I+'ev.parquet'); ev=ev[ev.game_id.isin(g.game_id)]
p=ev[ev.complete&ev.pitch_summary_id.notna()&ev.type_of_swing.notna()].copy()
p['contact']=p.contact_summary_id.notna(); p['bunt']=(p.type_of_swing==0)&p.contact
p['swing']=p.type_of_swing>0; p['zone']=p.in_strikezone.fillna(False).astype(bool)
p['whiff']=p.swing&~p.contact; p['tk']=p.type_of_swing==0
p['called']=p.tk&p.zone; p['fp']=(p.balls==0)&(p.strikes==0)
p['star']=p.type_of_swing==3; p['slap']=p.type_of_swing==1; p['charge']=p.type_of_swing==2
p['fair']=p.contact&(p.pr==2)|(p.contact&(p.pr==0)); p['hit']=p.sr.isin([7,8,9,10]); p['foul']=p.pr==1
p['caught']=p.contact&(p.pr==0)
p['perfect']=p.type_of_contact==2; p['nice']=p.type_of_contact.isin([1,3]); p['sour']=p.type_of_contact.isin([0,4])
p['pa_end']=p.result_of_ab!=0; p['K']=p.result_of_ab==1
p['ptype']=np.select([p.star_pitch==1,p.pitch_type==2,(p.pitch_type==1)&(p.charge_pitch_type==3),p.pitch_type==1],['Star','Changeup','Perfect charge','Charge'],'Curve')
games=p.groupby('bat').game_id.nunique()
def rate(d,num,den): n=d[den].sum(); return d[num].sum()/n if n else np.nan
B=[]
for u,d in p.groupby('bat'):
    oz=d[~d.zone]; z=d[d.zone]; sw=d[d.swing]; ct=d[d.contact&~d.bunt]; st=d[d.star]; two=d[d.strikes==2]; pre=d[d.strikes<2]
    B.append(dict(name=u,cg=int(d.game_id.nunique()),pitches=len(d),swing=d.swing.mean(),chase=oz.swing.mean(),zswing=z.swing.mean(),
      whiff=sw.whiff.mean(),zcontact=(z.swing&z.contact).sum()/max(z.swing.sum(),1),take_strike=z.tk.mean(),fp_swing=d[d.fp].swing.mean(),
      slap_share=sw.slap.mean(),charge_share=sw.charge.mean(),star_share=sw.star.mean(),
      perfect=ct.perfect.mean(),nice=ct.nice.mean(),sour=ct.sour.mean(),hit_on_contact=ct[ct.fair].hit.mean(),power=ct.ball_power.mean(),
      star_swg=len(st)/d.game_id.nunique(),star_hit=st.hit.mean(),star_whiff=st.whiff.mean(),star_caught=(st.caught|st.foul).mean(),star_perfect=st[st.contact].perfect.mean(),
      star_burned=st.whiff.sum()/d.game_id.nunique(),
      twoK_take_ball=1-two[~two.zone].swing.mean(),preK_take_ball=1-pre[~pre.zone].swing.mean(),twoK_whiff=two[two.swing].whiff.mean(),
      bunts=int(d.bunt.sum())))
B=pd.DataFrame(B)
P=[]
for u,d in p.groupby('pit'):
    oz=d[~d.zone]; sw=d[d.swing]; ct=d[d.contact&d.fair&~d.bunt]
    mix=d.ptype.value_counts(normalize=True)
    P.append(dict(name=u,p_pitches=len(d),CSW=(d.called|d.whiff).mean(),p_whiff=sw.whiff.mean(),p_called=d.called.mean(),p_chase=oz.swing.mean(),
      fp_strike=(d[d.fp].zone|d[d.fp].swing).mean(),p_hit_allowed=ct.hit.mean(),p_sour_induced=d[d.contact&~d.bunt].sour.mean(),
      **{('mix_'+k.replace(' ','_')):float(mix.get(k,0)) for k in ['Curve','Charge','Perfect charge','Changeup','Star']}))
P=pd.DataFrame(P)
# OAA: out probability on balls in play from ball flight, 5-fold out-of-sample; credited to the fielding player
bip=p[p.contact&~p.foul&p.lx.notna()].copy()
bip['out']=(~bip.hit&~bip.sr.isin([11,12,13,14,15])).astype(int)   # hits and errors are not outs
F=['lx','lz','hang','hmax','ball_power','hang_h','vang','outs']
X=bip[F].astype(float).values
m=HistGradientBoostingClassifier(max_iter=300,learning_rate=0.06,random_state=1)
bip['xout']=cross_val_predict(m,X,bip.out.values,cv=5,method='predict_proba')[:,1]
auc=roc_auc_score(bip.out,bip.xout)
bip['oae']=bip.out-bip.xout
Fd=bip.groupby('pit').agg(bip_n=('out','size'),oaa=('oae','sum')).reset_index().rename(columns={'pit':'name'})
Fd['oaa100']=100*Fd.oaa/Fd.bip_n
jumps=p[p.caught&(p.jump==1)].groupby('pit').size().rename('jump_catches')
dp=ev[ev.result_of_ab==15].groupby('pit').size().rename('dp')
cg=p.groupby('pit').game_id.nunique().rename('fg')
Fd=Fd.merge(pd.concat([jumps,dp,cg],axis=1).reset_index().rename(columns={'index':'name','pit':'name'}),on='name',how='left')
Fd['jump_pg']=Fd.jump_catches.fillna(0)/Fd.fg; Fd['dp_pg']=Fd.dp.fillna(0)/Fd.fg
# baserunning: steals (runner rows deduped), GIDP, from all games' logs
rr=pd.read_parquet(I+'rr.parquet').drop_duplicates('id'); rr=rr[rr.game_id.isin(g.game_id)]
s=rr[rr.steal!=0]; s=s.assign(ok=(s.result_base>s.initial_base)&(s.out_type==0)|(s.result_base>s.initial_base)&(s.result_base!=255))
St=s.groupby('runner').agg(steal_att=('ok','size'),steals=('ok','sum')).reset_index().rename(columns={'runner':'name'})
gidp=ev[ev.result_of_ab==15].groupby('bat').size().rename('gidp').reset_index().rename(columns={'bat':'name'})
pgames=pd.read_parquet(I+'pg.parquet').groupby('player').size().rename('G').reset_index().rename(columns={'player':'name'})
St=pgames.merge(St,on='name',how='left').merge(gidp,on='name',how='left').fillna(0)
St['steal_pg']=St.steal_att/St.G; St['gidp_pg']=St.gidp/St.G; St['steal_pct']=np.where(St.steal_att>0,St.steals/St.steal_att,np.nan)
A=B.merge(P,on='name',how='outer').merge(Fd,on='name',how='left').merge(St.drop(columns='G'),on='name',how='left')
A.to_parquet(I+'approach.parquet')
# league-level and count tables
lg=dict(chase=float(p[~p.zone].swing.mean()),whiff=float(p[p.swing].whiff.mean()),zcontact=float((p[p.zone].swing&p[p.zone].contact).sum()/p[p.zone].swing.sum()),
  star_hit=float(p[p.star].hit.mean()),star_whiff=float(p[p.star].whiff.mean()),perfect=float(p[p.contact&~p.bunt].perfect.mean()),sour=float(p[p.contact&~p.bunt].sour.mean()),
  oaa_auc=float(auc),bip=int(len(bip)),pitches=int(len(p)),
  mix=p.ptype.value_counts(normalize=True).round(4).to_dict(),
  swing_mix=p[p.swing].type_of_swing.map({1:'Slap',2:'Charge',3:'Star'}).value_counts(normalize=True).round(4).to_dict(),
  star_by_count=p[p.star].groupby(['balls','strikes']).hit.mean().round(3).rename(lambda x:x).to_dict() if False else None)
cnt=p.groupby(['balls','strikes']).agg(n=('swing','size'),swing=('swing','mean'),whiff=('whiff','mean'),star=('star','mean')).reset_index()
pa_end=p[p.pa_end]; avg_by=pa_end.assign(h=pa_end.result_of_ab.isin([7,8,9,10]),ab=~pa_end.result_of_ab.isin([2,3,13,14])).groupby(['balls','strikes']).apply(lambda d:d.h.sum()/max(d.ab.sum(),1)).rename('avg').reset_index()
cnt=cnt.merge(avg_by,on=['balls','strikes'],how='left')
season_lg=p.groupby(p.game_id.map(g.set_index('game_id').season)).apply(lambda d:pd.Series(dict(chase=d[~d.zone].swing.mean(),whiff=d[d.swing].whiff.mean(),star_rate=d[d.swing].star.mean(),star_hit=d[d.star].hit.mean(),perfect=d[d.contact].perfect.mean()))).reset_index(names='season')
json.dump(dict(lg=lg,counts=cnt.round(4).to_dict('records'),season=season_lg.round(4).to_dict('records')),open(I+'approach.json','w'),indent=1,default=float)
pd.set_option('display.width',250); pd.set_option('display.max_columns',60)
print(lg); print('OAA AUC',round(auc,3))
print(A[A.cg>=30][['name','cg','chase','whiff','zcontact','perfect','sour','star_swg','star_hit','CSW','p_chase','oaa100','jump_pg','steal_pg']].round(3).sort_values('star_hit',ascending=False).to_string(index=False))
print(season_lg.round(3))
