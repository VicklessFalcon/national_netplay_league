# Merge all outputs into one payload (data.json) for the page, with player-report ranks.
import pandas as pd, numpy as np, json
I='/tmp/nnl/'; O='/mnt/project-files/nnl/'
core=pd.read_parquet(I+'core.parquet'); rv=pd.read_parquet(I+'runvalue.parquet'); ap=pd.read_parquet(I+'approach.parquet')
runs=json.load(open(I+'runs.json')); apj=json.load(open(I+'approach.json')); ex=json.load(open(I+'extras.json'))
QG=30
allt=core[(core.scope=='All')&(core.name!='_league')].drop(columns=['star_swg','star_hit_rate']).merge(rv,on='name',how='left').merge(ap,on='name',how='left')
allt['qual']=allt.G>=QG
# player report metrics: (key, label, better: 1 higher / -1 lower, fmt, category)
M=[('Wpct','Win %',1,'avg','Record'),('RG','Runs per game',1,'d2','Record'),('RAG','Allowed per game',-1,'d2','Record'),
 ('wRCp','wRC+',1,'int','Batting'),('OPSp','OPS+',1,'int','Batting'),('AVG','AVG',1,'avg','Batting'),('OBP','OBP',1,'avg','Batting'),('SLG','SLG',1,'avg','Batting'),('HRG','HR per game',1,'d2','Batting'),('Kpct','K %',-1,'pct','Batting'),
 ('star_swg','Star swings per game',0,'d1','Star swings'),('star_hit','Star swing hit rate',1,'pct','Star swings'),('star_whiff','Star swings missed',-1,'pct','Star swings'),('star_caught','Star swings fouled or caught',-1,'pct','Star swings'),('star_perfect','Perfect on star contact',1,'pct','Star swings'),
 ('chase','Chase rate',-1,'pct','Plate approach'),('whiff','Whiff rate',-1,'pct','Plate approach'),('zcontact','Contact on strikes',1,'pct','Plate approach'),('take_strike','Strikes taken',-1,'pct','Plate approach'),('preK_take_ball','Balls taken before 2 strikes',1,'pct','Plate approach'),('twoK_take_ball','Balls taken with 2 strikes',1,'pct','Plate approach'),('fp_swing','First-pitch swing rate',0,'pct','Plate approach'),
 ('perfect','Perfect contact',1,'pct','Contact'),('nice','Nice contact',1,'pct','Contact'),('sour','Sour contact',-1,'pct','Contact'),('hit_on_contact','Hit rate on fair contact',1,'pct','Contact'),('power','Average ball power',1,'int','Contact'),
 ('ERA','ERA',-1,'d2','Pitching'),('WHIP','WHIP',-1,'d2','Pitching'),('pKpct','K % (pitching)',1,'pct','Pitching'),('CSW','Called strikes + whiffs',1,'pct','Pitching'),('p_chase','Chases induced',1,'pct','Pitching'),('p_whiff','Whiffs induced',1,'pct','Pitching'),('fp_strike','First-pitch strikes',1,'pct','Pitching'),('p_hit_allowed','Hit rate allowed on contact',-1,'pct','Pitching'),
 ('oaa100','Outs above expected per 100 balls in play',1,'d2','Fielding'),('jump_pg','Jumping catches per game',1,'d2','Fielding'),('dp_pg','Double plays turned per game',1,'d2','Fielding'),
 ('WPA','Win probability added',1,'d1','Clutch & value'),('XR','Runs added batting (xRuns)',1,'d1','Clutch & value'),('XR_pit','Runs saved pitching (xRuns)',1,'d1','Clutch & value'),('LC_OPS','Late & close OPS',1,'avg','Clutch & value'),('walkoffs','Walk-offs',1,'int','Clutch & value'),('comebacks','Wins after trailing by 3+',1,'int','Clutch & value'),
 ('gidp_pg','Double plays hit into per game',-1,'d2','Batting')]
q=allt[allt.qual].copy()
ranks={}
for k,lab,b,f,cat in M:
    if b==0: continue
    s=q[k]; r=(s.rank(ascending=(b==-1),method='min'))
    if k=='steal_pct': r=q[q.steal_att>=10][k].rank(ascending=False,method='min')
    ranks[k]=r
R={}
for _,row in allt.iterrows():
    out=[]
    for k,lab,b,f,cat in M:
        v=row.get(k); v=None if v is None or (isinstance(v,float) and np.isnan(v)) else float(v)
        rk=None; of=int(q[k].notna().sum())
        if row.qual and b!=0 and k in ranks and row.name in ranks[k].index and not np.isnan(ranks[k].get(row.name,np.nan)): rk=int(ranks[k][row.name])
        if k=='steal_pct': of=int((q.steal_att>=10).sum())
        out.append(dict(k=k,label=lab,cat=cat,fmt=f,better=b,v=v,rank=rk,of=of))
    R[row['name']]=out
def clean(df):
    return json.loads(df.replace({np.nan:None}).to_json(orient='records',double_precision=4))
seasons=core[core.name!='_league'].copy()
payload=dict(qg=QG,core=clean(allt.drop(columns=['scope'])),seasons=clean(seasons),league=clean(core[core.name=='_league']),
  runs=runs,ap=apj,ex=ex,tr=json.load(open(I+'training.json')),cs=json.load(open(I+'charseasons.json')),stad=json.load(open(I+'stadiums.json')),report=R,cats=list(dict.fromkeys(m[4] for m in M)))
def nn(x):
    if isinstance(x,dict): return {k:nn(v) for k,v in x.items()}
    if isinstance(x,list): return [nn(v) for v in x]
    if isinstance(x,float) and (x!=x or x in (float('inf'),float('-inf'))): return None
    return x
payload=nn(json.loads(json.dumps(payload,default=float)))
json.dump(payload,open(O+'data.json','w'),allow_nan=False)
json.dump(payload,open(O+'site/data.json','w'),allow_nan=False)
print('players',len(allt),'qualified',int(allt.qual.sum()),'bytes',len(json.dumps(payload,default=float)))
