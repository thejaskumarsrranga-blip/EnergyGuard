import os,pytest
pytestmark=pytest.mark.skipif(os.getenv('RUN_DB_TESTS')!='1',reason='Requires disposable PostgreSQL')
def test_final_routes():
    from app import app
    from db import initialize,connect
    initialize()
    with app.test_client() as c:
        with c.session_transaction() as s:s['admin']=True;s['csrf']='final-csrf'
        h={'X-CSRF-Token':'final-csrf'}
        assert c.get('/api/advanced?room=204').status_code==200
        assert c.get('/api/campus').status_code==200
        assert c.post('/api/ask',headers=h,json={'question':'bill'}).status_code==200
        r=c.post('/api/users',headers=h,json={'username':'test_warden','password':'test-long-password','role':'warden'});assert r.status_code==200,r.json
        uid=r.json['id']
        assert c.get('/api/audit').status_code==200
        assert c.post('/api/tariffs',headers=h,json={'slabs':[{'upto':None,'rate':5}],'tou':[1]*24}).status_code==200
        assert c.post('/api/schedules',headers=h,json={'name':'CI report','scope':'simulation','cadence':'daily','channel':'email'}).status_code==200
        assert c.get('/api/schedules').json['schedules']
        assert c.post('/api/jobs/run').status_code==401
        assert c.get('/api/notifications').status_code==200
        with c.session_transaction() as s:s['uid']=uid
        assert c.post('/api/tariffs',headers=h,json={}).status_code==403
        assert c.get('/api/campus').status_code==200
        assert c.get('/api/audit').status_code==403
        with c.session_transaction() as s:s.pop('uid',None)
        with connect() as db:
            assert db.execute('SELECT count(*) n FROM eg_events').fetchone()['n']>0

def test_delivery_queue_and_schedule(monkeypatch):
    from db import connect
    from operations import jobs
    import operations
    monkeypatch.setattr(operations,'configured',lambda ch:True)
    sent=[];monkeypatch.setattr(operations,'deliver',lambda c,ch,msg:sent.append((ch,msg)))
    with connect() as c:
        row=c.execute("SELECT id FROM eg_readings WHERE source='device' AND NOT flagged LIMIT 1").fetchone()
        assert row
        a=c.execute("INSERT INTO eg_alerts(reading_id,severity,message) VALUES(%s,'high','Test outbox') ON CONFLICT DO NOTHING RETURNING id",(row['id'],)).fetchone()
        if a:assert c.execute("SELECT count(*) n FROM eg_outbox WHERE event_key=%s",('alert:'+str(a['id']),)).fetchone()['n']==4
        jobs(c,20)
        count=c.execute('SELECT count(*) n FROM eg_report_runs').fetchone()['n']
        jobs(c,20)
        assert c.execute('SELECT count(*) n FROM eg_report_runs').fetchone()['n']==count
    assert sent
