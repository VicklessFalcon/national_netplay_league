# Greatest player-character seasons (hitting and pitching). Duplicates: within a game, the same character on one team
# is numbered by batting order (roster_loc): first = Char-1, second = Char-2 (NNL convention, per Alex).
import pandas as pd, numpy as np, json
I='/tmp/nnl/'
g=pd.read_parquet(I+'g.parquet'); g=g[g.innings_played>0]
c=pd.read_parquet(I+'c.parquet'); c=c[c.game_id.isin(g.game_id)].merge(g[['game_id','season']],on='game_id')
c=c.sort_values(['game_id','team_id','roster_loc'])
c['n']=c.groupby(['game_id','team_id','char_id']).cumcount()+1
dup=c.groupby(['season','player','char']).n.transform('max')>1
c['label']=np.where(dup,c.char+'-'+c.n.astype(str),c.char)
w=json.load(open(I+'runs.json'))['weights']; scale=json.load(open(I+'runs.json'))['scale']
pgames=c.groupby(['season','player']).game_id.nunique().rename('pG')
rows=[]
for s,cs in c.groupby('season'):
    L=cs.sum(numeric_only=True); den=L.at_bats+L.walks_bb+L.walks_hit+L.sac_flys
    lgOBP=(L.hits+L.walks_bb+L.walks_hit)/den; lgSLG=(L.singles+2*L.doubles+3*L.triples+4*L.homeruns)/L.at_bats
    wo=lambda x:(w['BB']*x.walks_bb+w['HBP']*x.walks_hit+w['1B']*x.singles+w['2B']*x.doubles+w['3B']*x.triples+w['HR']*x.homeruns)/(x.at_bats+x.walks_bb+x.walks_hit+x.sac_flys)
    lgwOBA=wo(L); lgERA=27*L.earned_runs/L.outs_pitched; lgRA9=27*L.runs_allowed/L.outs_pitched
    a=cs.groupby(['player','label']).agg(G=('game_id','nunique'),ab=('at_bats','sum'),h=('hits','sum'),s1=('singles','sum'),d2=('doubles','sum'),d3=('triples','sum'),hr=('homeruns','sum'),
        bb=('walks_bb','sum'),hbp=('walks_hit','sum'),sf=('sac_flys','sum'),rbi=('rbi','sum'),k=('strikeouts','sum'),sb=('bases_stolen','sum'),
        outs=('outs_pitched','sum'),er=('earned_runs','sum'),ra=('runs_allowed','sum'),ha=('hits_allowed','sum'),bbw=('batters_walked','sum'),hb=('batters_hit','sum'),
        kp=('strikeouts_pitched','sum'),bf=('batters_faced','sum'),hra=('homeruns_allowed','sum'),char=('char','first')).reset_index()
    a['season']=s; pa=a.ab+a.bb+a.hbp+a.sf; a['PA']=pa
    a['AVG']=a.h/a.ab; a['OBP']=(a.h+a.bb+a.hbp)/pa; a['SLG']=(a.s1+2*a.d2+3*a.d3+4*a.hr)/a.ab; a['OPS']=a.OBP+a.SLG
    a['OPSp']=100*(a.OBP/lgOBP+a.SLG/lgSLG-1); a['wOBA']=(w['BB']*a.bb+w['HBP']*a.hbp+w['1B']*a.s1+w['2B']*a.d2+w['3B']*a.d3+w['HR']*a.hr)/pa; a['wRAA']=(a.wOBA-lgwOBA)/scale*pa
    a['IP']=a.outs/3; a['ERA']=np.where(a.outs>0,27*a.er/a.outs.replace(0,np.nan),np.nan); a['WHIP']=(a.ha+a.bbw+a.hb)/a.IP.replace(0,np.nan)
    a['pK']=a.kp/a.bf.replace(0,np.nan); a['ERAp']=100*lgERA/a.ERA; a['RS']=(lgRA9*a.outs/27-a.ra)   # runs saved vs league average runs allowed
    a['lgOPS']=lgOBP+lgSLG; a['lgERA']=lgERA
    a=a.merge(pgames.loc[s].reset_index(),on='player'); rows.append(a)
A=pd.concat(rows)
A['bat_q']=A.PA>=2.5*A.pG; A['pit_q']=A.IP>=1.0*A.pG
H=A[A.bat_q].sort_values('wRAA',ascending=False); P=A[A.pit_q].sort_values('RS',ascending=False)
mvp=H.groupby('season').head(1); cy=P.groupby('season').head(1)
# two-way (Shohei Bootani): qualified hitter who also threw 0.5+ IP per player game, above average at both; rank by batting runs above average + pitching runs saved
T=A[A.bat_q&(A.IP>=0.5*A.pG)&(A.wRAA>0)&(A.RS>0)].copy(); T['TW']=T.wRAA+T.RS; T=T.sort_values('TW',ascending=False)
key=lambda d:set(zip(d.season,d.player,d.label))
top=key(H.head(25))|key(P.head(25))                     # all-time top-25 hitting or pitching seasons
T['k']=list(zip(T.season,T.player,T.label))
aw=key(mvp)|key(cy)                                      # that season's top hitter or pitcher
boot=T[~T.k.isin(aw)].groupby('season').head(1)
T=T[~T.k.isin(top)]
print('two-way pool',len(T), 'at 1 IP/g', int((A.bat_q&A.pit_q).sum()))
cols_h=['season','player','label','G','PA','AVG','OBP','SLG','OPS','OPSp','hr','rbi','k','wRAA']
cols_p=['season','player','label','G','IP','ERA','ERAp','WHIP','pK','kp','hra','RS']
out=dict(hit=json.loads(H[cols_h].head(25).to_json(orient='records')),pit=json.loads(P[cols_p].head(25).to_json(orient='records')),
  mvp=json.loads(mvp[cols_h].to_json(orient='records')),cy=json.loads(cy[cols_p].to_json(orient='records')),
  two=json.loads(T[['season','player','label','G','PA','OPS','OPSp','hr','rbi','wRAA','IP','ERA','ERAp','kp','RS','TW']].head(25).to_json(orient='records')),
  boot=json.loads(boot[['season','player','label','OPSp','hr','IP','ERA','wRAA','RS','TW']].to_json(orient='records')),n_two=int(len(T)),
  dup_share=float(dup.mean()),n_bat=int(A.bat_q.sum()),n_pit=int(A.pit_q.sum()))
json.dump(out,open(I+'charseasons.json','w'))
pd.set_option('display.width',250)
print(H[cols_h].head(12).round(3).to_string(index=False)); print(P[cols_p].head(12).round(2).to_string(index=False))
print(mvp[['season','player','label','OPSp','hr','wRAA']].round(1).to_string(index=False)); print(cy[['season','player','label','IP','ERA','RS']].round(1).to_string(index=False))

print(T[['season','player','label','PA','OPSp','IP','ERA','wRAA','RS','TW']].head(12).round(1).to_string(index=False)); print(boot[['season','player','label','TW']].round(1).to_string(index=False))

# Award winners: official (from the league) where known, else the data's pick (Alex, Dec 10: award S4-S6 gaps from the data)
OFF={('S5','Cy Young'):('VicklessFalcon','Koopa(R)'),('S6','Cy Young'):('Flatbread','Toadsworth'),
 ('S7','MVP'):('faceman','Pianta'),('S7','Cy Young'):('Cezarito','Paragoomba'),('S7','Bootani'):('BennyOkay','King Boo'),
 ('S8','MVP'):('hellzhero','Peach'),('S8','Cy Young'):('BalambTransfer','Boo'),('S8','Bootani'):('Cornman','Noki(G)'),
 ('S9','MVP'):('RedBonesFan','Toadsworth'),('S9','Cy Young'):('ChillinChikns','DK'),('S9','Bootani'):('hellzhero','Daisy')}
PICK={'MVP':mvp,'Cy Young':cy,'Bootani':boot}
aw=[]
for s in ['S4','S5','S6','S7','S8','S9']:
    for a in ['MVP','Cy Young','Bootani']:
        if (s,a) in OFF:
            p,ch=OFF[(s,a)]; r=A[(A.season==s)&(A.player==p)&A.label.str.startswith(ch)].sort_values('PA',ascending=False).iloc[0]; src='official'
        else:
            r=PICK[a][PICK[a].season==s].iloc[0]; src='data'
        bat=f"{r.AVG:.3f} AVG, {r.OPS:.3f} OPS, {int(r.hr)} HR, {int(r.rbi)} RBI".replace('0.','.') if r.PA>0 else ''
        pit=f"{r.ERA:.2f} ERA, {r.IP:.1f} IP, {int(r.kp)} K" if r.IP>=5 else ''
        line=pit if a=='Cy Young' else (bat+(' · '+pit if pit and (a=='Bootani' or r.IP>=20) else ''))
        aw.append(dict(season=s,award=a,player=r.player,label=r.label,src=src,line=line))
d=json.load(open(I+'charseasons.json')); d['awards']=aw; json.dump(d,open(I+'charseasons.json','w'))
for x in aw: print(x)
