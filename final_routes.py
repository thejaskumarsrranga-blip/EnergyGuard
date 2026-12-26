"""Final release endpoints, registered against the existing Flask app."""
import os,hmac,pickle,json,time,re
from datetime import datetime,timedelta,timezone
from flask import request,session,Response,stream_with_context
from werkzeug.security import generate_password_hash,check_password_hash
from psycopg.types.json import Jsonb
from db import connect,load_model,store_model
from ml import fit,classify,metric,dataset,ROOMS
import advanced_ml as ai
import operations as ops

def identity():
    if not session.get('admin'):return None
    uid=session.get('uid')
    if uid is None:return {'id':None,'username':'administrator','role':'admin'}
    with connect() as c:return c.execute('SELECT id,username,role FROM eg_users WHERE id=%s AND enabled',(uid,)).fetchone()

def authenticate_user(username,password):
    with connect() as c:r=c.execute('SELECT * FROM eg_users WHERE username=%s AND enabled',(username,)).fetchone()
    return r if r and check_password_hash(r['password_hash'],password) else None

def register(app,auth,reply,fail,payload):
    def scope():
        s=request.args.get('scope','simulation')
        if s not in ('device','simulation'):raise ValueError('Invalid scope.')
        return s
    def actor():return identity()['username']
    def room_rows(c,rid):
        return list(reversed(c.execute('SELECT ts,kwh FROM eg_readings WHERE room_id=%s ORDER BY ts DESC LIMIT 2160',(rid,)).fetchall()))
    def pairs(rows):return [(x['ts'],x['kwh']) for x in rows]
    @app.get('/api/identity')
    @auth
    def who():return reply(identity())

    @app.get('/api/advanced')
    @auth
    def advanced():
        rid=request.args.get('room','204'); source=scope()
        with connect() as c:
            rows=room_rows(c,rid)
            alerts=c.execute('SELECT a.id,r.room_id,r.ts,r.kwh,r.expected FROM eg_alerts a JOIN eg_readings r ON r.id=a.reading_id WHERE r.source=%s ORDER BY r.ts DESC LIMIT 1000',(source,)).fetchall()
            versions=c.execute('SELECT id,created_at,metrics,promoted,train_start,train_end FROM eg_model_versions WHERE room_id=%s ORDER BY id DESC LIMIT 12',(rid,)).fetchall()
        return reply({'forecast':ai.forecast(pairs(rows)),'standby':ai.standby(pairs(rows)),'incidents':ai.incidents(alerts)[:100],'versions':versions})

    @app.get('/api/explain/<int:aid>')
    @auth
    def explain(aid):
        with connect() as c:
            r=c.execute('SELECT r.* FROM eg_alerts a JOIN eg_readings r ON r.id=a.reading_id WHERE a.id=%s',(aid,)).fetchone()
            if not r:return fail('Alert not found.',404)
            b=load_model(c,r['room_id']);prior=list(reversed(c.execute('SELECT kwh FROM eg_readings WHERE room_id=%s AND ts<%s ORDER BY ts DESC LIMIT 5',(r['room_id'],r['ts'])).fetchall()))
        result=ai.explain(b,r['ts'],r['kwh'],[x['kwh'] for x in prior]);result['stored_expected']=r['expected'];result['note']=result.get('note','')+' Explanation uses current model; historical prediction remains unchanged.'
        return reply(result)

    @app.get('/api/benchmarks')
    @auth
    def benchmark():
        # Reproducible synthetic room plus measured UCI background with deterministic injected labels.
        from reference import reference_data
        from ml import IST
        _,rows=reference_data(); seq=[]
        for i,r in enumerate(rows):
            t=datetime.fromisoformat(r['source_local_hour']).replace(tzinfo=IST);k=float(r['kwh']);gt=i>=int(len(rows)*.7) and i%31==0
            seq.append((t,k*5 if gt else k,gt))
        syn=dataset(datetime(2026,1,1,tzinfo=timezone.utc),ROOMS[3],42)
        return reply({'synthetic':ai.benchmark(syn),'uci':ai.benchmark(seq),'note':'UCI original wall-clock treated as a fixed local time for hour/weekend features. Synthetic test injections differ from the older evaluation.'})

    @app.post('/api/feedback/retrain')
    @auth
    def feedback():
        rid=payload().get('room');who=actor()
        with connect() as c:
            c.execute('SELECT id FROM eg_settings WHERE id=1 FOR UPDATE')
            rows=list(reversed(c.execute("""SELECT r.ts,r.kwh,r.gt,r.flagged,a.status FROM eg_readings r LEFT JOIN eg_alerts a ON a.reading_id=r.id WHERE r.room_id=%s ORDER BY r.ts DESC LIMIT 2160""",(rid,)).fetchall()))
            split=int(len(rows)*.7);tr=rows[:split];test=rows[split:]
            # false alarms become normal training examples, resolved/reviewed alerts excluded.
            normal=[(r['ts'],r['kwh']) for r in tr if r['status']=='false_alarm' or (not r['flagged'] and r['gt'] is not True)]
            labels=[False if r['status']=='false_alarm' else True if r['status']=='resolved' else r['gt'] for r in test]
            if len(normal)<168:return fail('Need 168 eligible historical training hours.',409)
            old=load_model(c,rid);guard=c.execute('SELECT guard,contamination FROM eg_settings WHERE id=1').fetchone();candidate=fit(normal,guard['contamination'])
            def evaluate_model(b):
                y=[];p=[];hist=[r['kwh'] for r in tr[-5:]]
                for r,label in zip(test,labels):
                    if label is not None:y.append(label);p.append(classify(b,r['ts'],r['kwh'],hist,guard['guard'])['flagged'])
                    hist=(hist+[r['kwh']])[-5:]
                return metric('holdout',y,p) if y else None
            a=evaluate_model(old);b=evaluate_model(candidate);promote=bool(b and sum(x is True for x in labels)>=3 and sum(x is False for x in labels)>=3 and (not a or b['f1']>=a['f1']))
            metrics={'previous':a,'candidate':b,'labelled':sum(x is not None for x in labels),'note':'Resolved is treated as confirmed; false_alarm as negative; unlabeled hardware excluded from validation. Promotion requires both classes, at least three each, and nondecreasing F1.'}
            r=c.execute('INSERT INTO eg_model_versions(room_id,payload,metrics,promoted,train_start,train_end) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id',(rid,pickle.dumps(candidate),Jsonb(metrics),promote,normal[0][0],normal[-1][0])).fetchone()
            if promote:store_model(c,rid,candidate)
            ops.audit(c,who,'feedback_retrain',{'room':rid,'promoted':promote,'version':r['id']})
        return reply({'version':r['id'],'promoted':promote,'metrics':metrics})

    @app.get('/api/campus')
    @auth
    def campus():
        with connect() as c:return reply(ops.campus(c,scope()))

    @app.post('/api/tariffs')
    @auth
    def tariff():
        config=ops.tariff_config(payload());who=actor()
        with connect() as c:
            r=c.execute('INSERT INTO eg_tariff_versions(config) VALUES(%s) RETURNING id',(Jsonb(config),)).fetchone()
            ops.audit(c,who,'tariff_version',{'id':r['id']})
        return reply(r)

    @app.get('/api/users')
    @auth
    def users():
        with connect() as c:return reply(c.execute('SELECT id,username,role,enabled FROM eg_users ORDER BY username').fetchall())

    @app.post('/api/users')
    @auth
    def user_create():
        d=payload();name=str(d.get('username','')).lower();password=d.get('password','');role=d.get('role');who=actor()
        if not re.fullmatch(r'[a-z0-9_-]{3,30}',name) or name=='administrator' or not isinstance(password,str) or not 10<=len(password)<=128 or role not in ('admin','warden','viewer'):return fail('Invalid username, role or password (10–128 characters).')
        with connect() as c:
            r=c.execute('INSERT INTO eg_users(username,password_hash,role) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id',(name,generate_password_hash(password),role)).fetchone()
            if not r:return fail('Username already exists.',409)
            ops.audit(c,who,'user_created',{'id':r['id'],'role':role})
        return reply(r)
    @app.patch('/api/users/<int:uid>')
    @auth
    def user_update(uid):
        d=payload();who=actor()
        if not isinstance(d.get('enabled'),bool):return fail('enabled must be boolean.')
        if identity()['id']==uid:return fail('Cannot disable your current account.')
        with connect() as c:
            r=c.execute('UPDATE eg_users SET enabled=%s WHERE id=%s RETURNING id',(d['enabled'],uid)).fetchone()
            if not r:return fail('Account not found.',404)
            ops.audit(c,who,'user_enabled',{'id':uid,'enabled':d['enabled']})
        return reply(r)

    @app.get('/api/assignments')
    @auth
    def assignments():
        with connect() as c:return reply(c.execute('SELECT a.*,b.status,b.severity,r.room_id,u.username FROM eg_assignments a JOIN eg_alerts b ON b.id=a.alert_id JOIN eg_readings r ON r.id=b.reading_id LEFT JOIN eg_users u ON u.id=a.assignee WHERE r.source=%s ORDER BY a.alert_id DESC LIMIT 100',(scope(),)).fetchall())

    @app.post('/api/assignments/<int:aid>')
    @auth
    def assign(aid):
        uid=payload().get('assignee');who=actor()
        if uid is not None and (isinstance(uid,bool) or not isinstance(uid,int)):return fail('Invalid assignee.')
        with connect() as c:
            if uid is not None and not c.execute("SELECT id FROM eg_users WHERE id=%s AND enabled AND role IN ('admin','warden')",(uid,)).fetchone():return fail('Choose an enabled administrator or warden.')
            r=c.execute('UPDATE eg_assignments SET assignee=%s WHERE alert_id=%s RETURNING alert_id',(uid,aid)).fetchone()
            if not r:return fail('Alert not found.',404)
            ops.audit(c,who,'alert_assigned',{'alert_id':aid,'assignee':uid})
        return reply(r)

    @app.get('/api/audit')
    @auth
    def audit():
        with connect() as c:return reply(c.execute('SELECT * FROM eg_ops_audit ORDER BY id DESC LIMIT 100').fetchall())

    @app.get('/api/notifications')
    @auth
    def notifications():
        with connect() as c:rows=c.execute('SELECT id,event_key,channel,status,attempts,error FROM eg_outbox ORDER BY id DESC LIMIT 100').fetchall()
        return reply({'channels':{k:ops.configured(k) for k in ops.CHANNELS},'outbox':rows,'vapid_public':os.getenv('EG_VAPID_PUBLIC','')})

    @app.post('/api/push')
    @auth
    def push():
        d=payload();who=actor()
        if not ops.subscription_valid(d):return fail('Unsupported push subscription.')
        with connect() as c:c.execute('INSERT INTO eg_push_subscriptions(actor,endpoint,subscription) VALUES(%s,%s,%s) ON CONFLICT(endpoint) DO UPDATE SET actor=excluded.actor,subscription=excluded.subscription',(who,d['endpoint'],Jsonb(d)))
        return reply({'ok':True})

    @app.delete('/api/push')
    @auth
    def unsubscribe():
        with connect() as c:c.execute('DELETE FROM eg_push_subscriptions WHERE actor=%s AND endpoint=%s',(actor(),payload().get('endpoint')))
        return reply({'ok':True})

    @app.get('/api/schedules')
    @auth
    def schedules():
        with connect() as c:return reply({'schedules':c.execute('SELECT * FROM eg_report_schedules ORDER BY id DESC').fetchall(),'runs':c.execute('SELECT * FROM eg_report_runs ORDER BY id DESC LIMIT 20').fetchall()})

    @app.post('/api/schedules')
    @auth
    def schedule():
        d=payload();name=str(d.get('name','')).strip();who=actor()
        if not 1<=len(name)<=80 or d.get('scope') not in ('simulation','device') or d.get('cadence') not in ('daily','weekly') or d.get('channel') not in ops.CHANNELS:return fail('Invalid report schedule.')
        with connect() as c:
            r=c.execute('INSERT INTO eg_report_schedules(name,scope,cadence,channel) VALUES(%s,%s,%s,%s) RETURNING id',(name,d['scope'],d['cadence'],d['channel'])).fetchone();ops.audit(c,who,'schedule_created',r)
        return reply(r)

    @app.patch('/api/schedules/<int:sid>')
    @auth
    def schedule_toggle(sid):
        d=payload();who=actor()
        if not isinstance(d.get('enabled'),bool):return fail('Invalid enabled flag.')
        with connect() as c:
            c.execute('UPDATE eg_report_schedules SET enabled=%s WHERE id=%s',(d['enabled'],sid));ops.audit(c,who,'schedule_updated',{'id':sid,'enabled':d['enabled']})
        return reply({'ok':True})

    @app.post('/api/jobs/run')
    def run_jobs():
        key=os.environ.get('EG_JOB_KEY','')
        if not key or not hmac.compare_digest(request.headers.get('X-Job-Key','').encode(),key.encode()):return fail('Unauthorized.',401)
        with connect() as c:result=ops.jobs(c,limit=3)
        return reply(result)

    @app.get('/api/events')
    @auth
    def events():
        try:cursor=max(0,int(request.headers.get('Last-Event-ID',request.args.get('after','0'))))
        except ValueError:return fail('Invalid event cursor.')
        def stream():
            nonlocal cursor
            for _ in range(5):
                with connect() as c:
                    rows=c.execute('SELECT id,kind,object_id FROM eg_events WHERE id>%s ORDER BY id LIMIT 200',(cursor,)).fetchall()
                for r in rows:
                    cursor=r['id'];yield f"id: {cursor}\nevent: change\ndata: {json.dumps(r)}\n\n"
                yield ': heartbeat\n\n'
                time.sleep(2)
        return Response(stream_with_context(stream()),mimetype='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

    @app.post('/api/ask')
    @auth
    def ask():
        d=payload();q=str(d.get('question','')).lower()[:500];s=d.get('scope','simulation')
        if s not in ('simulation','device'):return fail('Invalid scope.')
        with connect() as c:
            report=ops.campus(c,s)
            if any(x in q for x in ('cost','bill','tariff','saving','green','energy','usage','consumption')):
                response=f"{report['period']} recorded energy: {sum(r['kwh'] for r in report['leaderboard']):.2f} kWh. Estimated cost ₹{report['estimated_cost']:.2f}; estimated comparative savings {report['savings_kwh']:.2f} kWh."
            elif any(x in q for x in ('alert','anomal','incident','fault','mttr')):
                n=c.execute("SELECT count(*) n FROM eg_alerts a JOIN eg_readings r ON r.id=a.reading_id WHERE r.source=%s AND a.status='new'",(s,)).fetchone()['n'];response=f"{n} new alerts, {report['resolved']} resolved. MTTR: {report['mttr'] if report['mttr'] is not None else 'unavailable'} hours."
            else:response='I can answer questions about recorded energy, estimated bills, savings, alerts and MTTR. Try one of these topics.'
        return reply({'answer':response,'source':s,'evidence':['/api/campus?scope='+s,'/api/state?scope='+s],'note':'Rule-based read-only assistant; no external LLM or unsupported diagnosis.'})
