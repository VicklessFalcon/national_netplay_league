# Contact-based expected runs (same method as the All-Star league site): each ball in play valued by the odds of out/1B/2B/3B/HR
# given how it was hit (5-fold out-of-game model) times NNL linear weights. BB/HBP/K keep actual value. Sac bunts dropped.
# Writes XC (batting) and XC_pit (pitching) into runvalue.parquet; run after runs.py.
import duckdb, pandas as pd, numpy as np, json
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupKFold
D='/mnt/project-files/rio_data/'; I='/tmp/nnl/'
R=json.load(open(I+'runs.json')); scale=R['scale']; wt={k:v/scale for k,v in R['weights'].items()}
pa=pd.read_parquet(I+'pa.parquet'); pa=pa[pa.result_of_ab!=13][['game_id','outs','result_of_ab','bat','pit','pitch_summary_id','grp']].reset_index(drop=True)
g=pd.read_parquet(I+'g.parquet')[['game_id','stadium_id']]; pa=pa.merge(g,on='game_id',how='left')
duckdb.register('pa',pa)
e=duckdb.sql(f"""select pa.*, p.type_of_swing sw, cs.type_of_contact toc, cs.ball_power pw, cs.ball_horiz_angle ha, cs.ball_vert_angle va, cs.ball_x_velocity vx, cs.ball_y_velocity vy, cs.ball_z_velocity vz,
 cs.ball_x_landing_pos lx, cs.ball_z_landing_pos lz, cs.ball_max_height mh, cs.ball_hang_time ht, cs.charge_power_up cu, cs.frame_of_swing_upon_contact fr, cs.contact_quality cq, cs.contact_absolute cab, cs.charge_power_down cd, cs.star_swing_five_star ss, cs.input_direction_stick ids, cs.ball_y_landing_pos ly, p.pitch_type pt, p.charge_pitch_type cpt, p.star_pitch sp
 from pa left join '{D}pitch_summary.parquet' p on p.id=pa.pitch_summary_id left join '{D}contact_summary.parquet' cs on cs.id=p.contact_summary_id""").df()
e['v']=e.grp.map(wt).fillna(0)
bip=e.result_of_ab.isin([4,5,6,7,8,9,10,11,12,14,15,16])&e.pw.notna()
X=e.loc[bip,['outs','stadium_id','sw','toc','pw','ha','va','vx','vy','vz','lx','lz','mh','ht','cu','fr','cq','cab','cd','ss','ids','ly','pt','cpt','sp']].astype(float)
y=e.loc[bip,'result_of_ab'].map({7:1,8:2,9:3,10:4}).fillna(0).astype(int)
P=np.zeros((len(X),5))
for tr,te in GroupKFold(5).split(X,y,e.loc[bip,'game_id']):
    m=HistGradientBoostingClassifier(max_iter=300,learning_rate=0.06,max_leaf_nodes=31,random_state=0).fit(X.iloc[tr],y.iloc[tr]); P[te]=m.predict_proba(X.iloc[te])
e['xv']=e.v; e.loc[bip,'xv']=P@np.array([0,wt['1B'],wt['2B'],wt['3B'],wt['HR']])
acc=float((P.argmax(1)==y.values).mean()); lgv=e.v.mean(); lgx=e.xv.mean()
print('BIP',int(bip.sum()),'accuracy',round(acc,3),'lg actual',round(lgv,4),'lg exp',round(lgx,4))
T=pd.read_parquet(I+'runvalue.parquet')
T['XC']=T.name.map(e.groupby('bat').xv.agg(lambda v:(v-lgx).sum())); T['XC_pit']=T.name.map(e.groupby('pit').xv.agg(lambda v:(lgx-v).sum()))
T['XC_gap']=T.XR_pit-T.XC_pit; T['SIT']=T.RE24-T.XR; T['SIT_pit']=T.RE24_pit-T.XR_pit
T.to_parquet(I+'runvalue.parquet')
R['xc_acc']=acc; R['xc_bip']=int(bip.sum()); json.dump(R,open(I+'runs.json','w'),indent=1,default=str)
print(T[['name','XR_pit','XC_pit','XC_gap','RE24','XR','SIT']].sort_values('XC_pit',ascending=False).round(1).to_string())
