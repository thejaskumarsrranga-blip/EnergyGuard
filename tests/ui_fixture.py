"""Generate a test-only Flask template / model fixture for DOM smoke tests."""
import json,sys,os
from datetime import datetime,timedelta,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import app
from ml import ROOMS,dataset,fit,classify,evaluate
from reference import summary
now=datetime(2026,11,30,9,30,tzinfo=timezone.utc);series=[dataset(now,r,42+i) for i,r in enumerate(ROOMS)];metrics=evaluate(series);rooms=[];rows=[];alerts=[];totals=[]
for r,s in zip(ROOMS,series):
 b=fit(s[:1008]);t,k,g=s[-1];k=2.5 if r[0]=='204' else k;d=classify(b,t,k,[x[1] for x in s[-6:-1]]);rooms.append(dict(id=r[0],name=r[1],building=r[2],floor=r[3],kind=r[4],source='simulation',trained=True,ts=t.isoformat(),kwh=k,reading_id=len(rooms)+1,**d));totals.append(dict(id=r[0],name=r[1],energy=sum(x[1] for x in s[-24:]),excess=0,anomalies=1,samples=24))
 if r[0]=='204':
  for i,(t,k,g) in enumerate(s[-24:]):
   d=classify(b,t,k,[x[1] for x in s[-29+i:-24+i]]);rows.append(dict(id=i+1,ts=t.isoformat(),kwh=k,**d))
  alerts.append(dict(id=1,room_id=r[0],name=r[1],ts=t.isoformat(),kwh=2.5,expected=.3,ratio=8.3,score=.2,severity='high',status='new',note='',message='2.50 kWh vs 0.30 expected (8.3×); investigation recommended.'))
rooms[3].update(flagged=True,severity='high',expected=.3,ratio=8.3,kwh=2.5)
state=dict(version='1.1.0',scope='simulation',clock=now.isoformat(),snapshot_at=now.isoformat(),rooms=rooms,selected='204',series=rows,heat=[dict(day=d,hour=h,value=.2+(h%12)*.1) for d in range(1,8) for h in range(24)],history=[dict(day=(now-timedelta(days=i)).date().isoformat(),energy=10+i*.1) for i in range(30,0,-1)],forecast=[dict(ts=(now+timedelta(hours=i)).isoformat(),kwh=.3+(i%12)*.1) for i in range(1,25)],totals=totals,alerts=alerts,settings=dict(tariff=7,carbon=.71,guard=1.8,contamination=.02,budget=5000,clock=now.isoformat()),models=[dict(room_id=r[0],trained_at=now.isoformat(),samples=1008) for r in ROOMS],metrics=metrics,uci=summary(),summary=dict(energy=128.4,excess=8.6,anomalies=4,open=1,cost=898.8,carbon=91.16,excess_cost=60.2,top='Room 204'))
app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
with app.test_client() as c:
 with c.session_transaction() as sess:sess['admin']=True;sess['csrf']='test-token'
 html=c.get('/').get_data(as_text=True)
print(json.dumps({'html':html,'state':state},ensure_ascii=False))
