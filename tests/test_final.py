from datetime import datetime,timedelta,timezone
import numpy as np
from advanced_ml import forecast,incidents,standby,sarima,benchmark
from operations import tariff_config,bill,subscription_valid
from ml import IST,dataset,ROOMS
import pytest
T=datetime(2026,1,1,tzinfo=IST)
def test_sarima():
    rows=[(T+timedelta(hours=i),1+(i%24)/24) for i in range(240)]
    f=forecast(rows)
    assert f['available'] and len(f['points'])==24 and f['backtest']['sarima']['mae']<.001
    assert not forecast(rows[:100])['available']
    assert not forecast(rows[:-2]+rows[-1:])['available']
def test_bill_boundaries():
    cfg=tariff_config({'slabs':[{'upto':10,'rate':5},{'upto':None,'rate':10}],'tou':[2]+[1]*23})
    assert bill([(T,6),(T+timedelta(hours=1),6)],cfg)['cost']==100
    with pytest.raises(ValueError):tariff_config({'slabs':[{'upto':10,'rate':1}],'tou':[1]*24})
def test_incidents_and_standby():
    rows=[{'room_id':'R','ts':T+timedelta(hours=i),'id':i,'kwh':2,'expected':1} for i in (0,1,24)]
    assert len(incidents(rows))==2 and incidents(rows)[0]['recurrences']==1
    assert standby([(T+timedelta(hours=i),.1) for i in range(4)])['suspected']
def test_benchmark():
    r=benchmark(dataset(T,ROOMS[3],42))
    assert len(r['methods'])==3 and all(0<=m['roc_auc']<=1 and m['roc'] and m['pr'] for m in r['methods'])
def test_push_allowlist():
    keys={'p256dh':'A'*80,'auth':'A'*22}
    assert subscription_valid({'endpoint':'https://fcm.googleapis.com/fcm/send/abc','keys':keys})
    assert not subscription_valid({'endpoint':'https://127.0.0.1/push','keys':keys})
