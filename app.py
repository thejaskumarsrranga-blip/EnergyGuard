import os,csv,io,math,secrets,hmac,re
from datetime import datetime,timedelta,timezone
from functools import wraps
from flask import Flask,render_template,request,session,redirect,url_for,jsonify,Response,send_from_directory,send_file
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.exceptions import HTTPException
import psycopg
from db import connect,initialize,insert,load_model,store_model
from ml import IST,normal,fit,evaluate
import numpy as np
from reference import summary as uci_summary, CSV as UCI_CSV

app=Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32),SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE','1')=='1',SESSION_COOKIE_SAMESITE='Lax',MAX_CONTENT_LENGTH=2*1024*1024)
app.wsgi_app=ProxyFix(app.wsgi_app,x_proto=1,x_host=1)
VERSION='1.1.0'

def fail(message,status=400): return jsonify(error=message),status

def api_auth(fn):
    @wraps(fn)
    def inner(*a,**kw):
        if not session.get('admin'): return fail('Please sign in.',401)
        if request.method not in ('GET','HEAD','OPTIONS') and not hmac.compare_digest(str(request.headers.get('X-CSRF-Token','')),str(session.get('csrf','missing'))): return fail('Invalid session token. Reload and sign in.',403)
        return fn(*a,**kw)
    return inner

def payload():
    d=request.get_json(silent=True)
    if not isinstance(d,dict): raise ValueError('Expected a JSON object.')
    return d

def number(v,lo,hi):
    if isinstance(v,bool): raise ValueError('Expected a number.')
    try: v=float(v)
    except (TypeError,ValueError): raise ValueError('Expected a number.')
    if not math.isfinite(v) or not lo<=v<=hi: raise ValueError(f'Value must be between {lo} and {hi}.')
    return v

def timestamp(v):
    try: t=datetime.fromisoformat(str(v).replace('Z','+00:00'))
    except ValueError: raise ValueError('Use an ISO 8601 timestamp with offset.')
    if t.tzinfo is None or (t.minute!=0 and t.astimezone(IST).minute!=0) or t.second!=0 or t.microsecond!=0: raise ValueError('Timestamp must be offset-aware and aligned to the start of an hour in its source timezone.')
    return t.astimezone(timezone.utc)

def serialize(v):
    if isinstance(v,datetime): return v.isoformat()
    if isinstance(v,dict): return {k:serialize(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)): return [serialize(x) for x in v]
    return v

def reply(v): return jsonify(serialize(v))

@app.after_request
def headers(r):
    r.headers['X-Content-Type-Options']='nosniff';r.headers['X-Frame-Options']='DENY';r.headers['Referrer-Policy']='same-origin'
    if not request.path.startswith('/static/'): r.headers['Cache-Control']='no-store'
    return r

@app.errorhandler(ValueError)
def value_error(e): return fail(str(e))
@app.errorhandler(psycopg.Error)
def database_error(e):
    app.logger.exception('Database operation failed');return fail('Database operation failed. Check Render logs and Neon connectivity.',503)
@app.errorhandler(HTTPException)
def http_error(e): return fail(e.description,e.code) if request.path.startswith('/api/') else e

@app.route('/login',methods=['GET','POST'])
def login():
    if session.get('admin'): return redirect('/')
    err=None
    if request.method=='POST':
        password=os.environ.get('ADMIN_PASSWORD',''); token=session.get('login_csrf','')
        if not token or not hmac.compare_digest(str(request.form.get('csrf','')),token): err='Session expired. Try again.'
        elif not password: err='Administrator password is not configured on Render.'
        elif hmac.compare_digest(request.form.get('password','').encode(),password.encode()):
            session.clear(); session['admin']=True;session['csrf']=secrets.token_hex(32); return redirect('/')
        else: err='Incorrect password.'
    session['login_csrf']=secrets.token_hex(32)
    return render_template('login.html',error=err,csrf=session['login_csrf'],version=VERSION)

@app.get('/')
def index():
    if not session.get('admin'): return redirect(url_for('login'))
    return render_template('index.html',csrf=session['csrf'],version=VERSION)

@app.get('/manifest.webmanifest')
def manifest():
    return send_from_directory(app.static_folder,'manifest.webmanifest',mimetype='application/manifest+json')

@app.get('/sw.js')
def service_worker():
    response=send_from_directory(app.static_folder,'sw.js',mimetype='application/javascript')
    response.headers['Service-Worker-Allowed']='/'
    return response

@app.get('/api/reference/uci')
@api_auth
def uci_reference():
    return jsonify(uci_summary())

@app.get('/api/reference/uci.csv')
@api_auth
def uci_download():
    return send_file(UCI_CSV,mimetype='text/csv',as_attachment=True,download_name='energyguard-uci-hourly.csv')

@app.post('/api/logout')
@api_auth
def logout(): session.clear();return jsonify(ok=True)

@app.get('/health')
def health():
    try:
        with connect() as c:
            if not c.execute('SELECT 1 FROM eg_settings WHERE id=1').fetchone(): return jsonify(status='unavailable'),503
        return jsonify(status='ok',version=VERSION)
    except Exception: return jsonify(status='unavailable'),503

def settings(c,lock=False): return c.execute('SELECT * FROM eg_settings WHERE id=1'+(' FOR UPDATE' if lock else '')).fetchone()
def prior(c,room): return [r['kwh'] for r in reversed(c.execute('SELECT kwh FROM eg_readings WHERE room_id=%s ORDER BY ts DESC LIMIT 5',(room,)).fetchall())]
def latest(c,room):
    r=c.execute('SELECT max(ts) AS ts FROM eg_readings WHERE room_id=%s',(room,)).fetchone(); return r['ts']

def alert_rows(c,scope,limit=100):
    return c.execute('SELECT a.*,r.room_id,r.ts,r.kwh,r.expected,r.ratio,r.score,r.source,rooms.name FROM eg_alerts a JOIN eg_readings r ON r.id=a.reading_id JOIN eg_rooms rooms ON rooms.id=r.room_id WHERE r.source=%s ORDER BY r.ts DESC,a.id DESC LIMIT %s',(scope,limit)).fetchall()

@app.get('/api/state')
@api_auth
def state():
    room=request.args.get('room','204'); hours=int(number(request.args.get('hours',24),24,720)); scope=request.args.get('scope','simulation')
    if scope not in ('simulation','device'): return fail('Invalid scope')
    with connect() as c:
        # All panels read a single PostgreSQL snapshot: no mixed old/new readings.
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        s=settings(c); rooms=c.execute('''SELECT m.*,l.id AS reading_id,l.ts,l.kwh,l.expected,l.flagged,l.ratio,l.score, (SELECT severity FROM eg_alerts WHERE reading_id=l.id) severity, EXISTS(SELECT 1 FROM eg_models WHERE room_id=m.id) trained FROM eg_rooms m LEFT JOIN LATERAL (SELECT * FROM eg_readings WHERE room_id=m.id ORDER BY ts DESC LIMIT 1) l ON true ORDER BY m.id''').fetchall()
        active=[r for r in rooms if r['source']==scope]; selected=next((r for r in active if r['id']==room),active[0] if active else None); room=selected['id'] if selected else ''
        anchor=s['clock'] if scope=='simulation' else datetime.now(timezone.utc)
        window=anchor-timedelta(hours=24)
        totals=c.execute('''SELECT m.id,m.name,COALESCE(sum(r.kwh),0)::float AS energy,COALESCE(sum(CASE WHEN r.flagged THEN greatest(r.kwh-r.expected,0) ELSE 0 END),0)::float AS excess,count(r.id) FILTER (WHERE r.flagged) AS anomalies,count(r.id) AS samples FROM eg_rooms m LEFT JOIN eg_readings r ON r.room_id=m.id AND r.ts>%s AND r.ts<=%s WHERE m.source=%s GROUP BY m.id,m.name ORDER BY energy DESC''',(window,anchor,scope)).fetchall()
        alerts=alert_rows(c,scope,500)
        open_count=c.execute("SELECT count(*) n FROM eg_alerts a JOIN eg_readings r ON r.id=a.reading_id WHERE a.status='new' AND r.source=%s",(scope,)).fetchone()['n']
        series=[]; heat=[]; history=[]; forecast=[]
        if selected and selected['ts']:
            end=selected['ts']; series=c.execute('SELECT id,ts,kwh,expected,flagged,ratio,score FROM eg_readings WHERE room_id=%s AND ts>%s AND ts<=%s ORDER BY ts',(room,end-timedelta(hours=hours),end)).fetchall()
            heat=c.execute("SELECT extract(isodow from ts AT TIME ZONE 'Asia/Kolkata')::int AS day,extract(hour from ts AT TIME ZONE 'Asia/Kolkata')::int AS hour,avg(kwh)::float AS value FROM eg_readings WHERE room_id=%s AND ts>%s GROUP BY 1,2 ORDER BY 1,2",(room,end-timedelta(days=60))).fetchall()
            history=c.execute("SELECT (ts AT TIME ZONE 'Asia/Kolkata')::date::text AS day,sum(kwh)::float AS energy FROM eg_readings WHERE room_id=%s AND ts>%s GROUP BY 1 ORDER BY 1",(room,end-timedelta(days=30))).fetchall()
            b=load_model(c,room)
            if b:
                from ml import context
                forecast=[{'ts':end+timedelta(hours=i),'kwh':b['profile'].get(context(end+timedelta(hours=i)),b['fallback'])} for i in range(1,25)]
        model_rows=c.execute('SELECT room_id,trained_at,samples FROM eg_models ORDER BY room_id').fetchall()
        ev=c.execute('SELECT payload FROM eg_evaluation WHERE id=1').fetchone()['payload']
        energy=sum(t['energy'] for t in totals); excess=sum(t['excess'] for t in totals)
        return reply(dict(version=VERSION,scope=scope,clock=anchor,snapshot_at=datetime.now(timezone.utc),uci=uci_summary(),rooms=rooms,selected=room,series=series,heat=heat,history=history,forecast=forecast,totals=totals,alerts=alerts,settings=s,models=model_rows,metrics=ev,summary=dict(energy=energy,excess=excess,anomalies=sum(t['anomalies'] for t in totals),open=open_count,cost=energy*s['tariff'],carbon=energy*s['carbon'],excess_cost=excess*s['tariff'],top=totals[0]['name'] if totals else '—')))

@app.post('/api/simulate/next')
@api_auth
def simulate():
    d=payload(); spike=d.get('room'); multiplier=number(d.get('multiplier',8),2,12)
    with connect() as c:
        s=settings(c,True); rooms=c.execute("SELECT * FROM eg_rooms WHERE source='simulation' ORDER BY id").fetchall()
        if spike is not None and spike not in [r['id'] for r in rooms]: return fail('Unknown simulated room.')
        ts=s['clock']+timedelta(hours=1); output=[]; rng=np.random.default_rng()
        for r in rooms:
            b=load_model(c,r['id']); k=normal(ts,r['kind'],r['scale'],rng)
            if r['id']==spike: k=round(k*multiplier,4)
            output.append(insert(c,r['id'],ts,k,'simulation',r['id']==spike,b,prior(c,r['id']),s['guard']))
        c.execute('UPDATE eg_settings SET clock=%s WHERE id=1',(ts,))
    return reply(dict(clock=ts,readings=output))

@app.patch('/api/anomalies/<int:alert_id>')
@api_auth
def review(alert_id):
    d=payload();status=d.get('status');note=d.get('note','')
    if status not in ('new','reviewed','resolved','false_alarm') or not isinstance(note,str) or len(note)>500: return fail('Invalid status or note.')
    with connect() as c:
        r=c.execute('UPDATE eg_alerts SET status=%s,note=%s,reviewed_at=CASE WHEN %s=\'new\' THEN NULL ELSE now() END WHERE id=%s RETURNING id',(status,note,status,alert_id)).fetchone()
        if not r: return fail('Alert not found.',404)
    return jsonify(ok=True)

@app.put('/api/settings')
@api_auth
def update_settings():
    d=payload(); vals=[number(d.get(k),lo,hi) for k,lo,hi in [('tariff',0,100),('carbon',0,5),('guard',1,12),('contamination',.005,.2),('budget',0,10000000)]]
    with connect() as c: c.execute('UPDATE eg_settings SET tariff=%s,carbon=%s,guard=%s,contamination=%s,budget=%s WHERE id=1',vals)
    return jsonify(ok=True)

@app.post('/api/retrain')
@api_auth
def retrain():
    d=payload(); room=d.get('room')
    with connect() as c:
        s=settings(c,True); rooms=c.execute('SELECT * FROM eg_rooms ORDER BY id').fetchall(); trained=[]; skipped=[]
        for r in rooms:
            if room and room!=r['id']: continue
            # Demo: use only initial chronological 70% (no future or label-based filtering). Device: recent readings, exclude previously flagged records; gaps may remain.
            if r['source']=='simulation': rows=c.execute('SELECT ts,kwh FROM eg_readings WHERE room_id=%s ORDER BY ts LIMIT 1008',(r['id'],)).fetchall()
            else: rows=list(reversed(c.execute('SELECT ts,kwh FROM eg_readings WHERE room_id=%s AND NOT flagged ORDER BY ts DESC LIMIT 2160',(r['id'],)).fetchall()))
            if len(rows)<168: skipped.append(r['id']);continue
            b=fit([(x['ts'],x['kwh']) for x in rows],s['contamination']);store_model(c,r['id'],b);trained.append(r['id'])
        if room and not trained and not skipped: return fail('Unknown room.',404)
    return jsonify(trained=trained,skipped=skipped,note='Model changes apply to future readings. Historical alerts and evaluation remain unchanged.')

@app.post('/api/devices')
@api_auth
def device_create():
    d=payload(); rid=str(d.get('id','')).upper(); name=str(d.get('name','')).strip(); building=str(d.get('building','')).strip()
    if not re.fullmatch(r'[A-Z0-9_-]{1,24}',rid) or not 1<=len(name)<=60 or not 1<=len(building)<=60: return fail('Enter a unique ID, name and building.')
    floor=int(number(d.get('floor',1),0,50))
    with connect() as c:
        r=c.execute("INSERT INTO eg_rooms(id,name,building,floor,kind,scale,source) VALUES(%s,%s,%s,%s,'device',1,'device') ON CONFLICT DO NOTHING RETURNING id",(rid,name,building,floor)).fetchone()
        if not r: return fail('Location ID already exists.',409)
    return jsonify(ok=True)

@app.post('/api/readings')
def ingest():
    key=os.environ.get('DEVICE_API_KEY','')
    if not key or not hmac.compare_digest(request.headers.get('X-Device-Key','').encode(),key.encode()): return fail('Device ingestion disabled or invalid key.',401)
    d=payload(); room=str(d.get('room_id','')); k=number(d.get('kwh'),0,100000);ts=timestamp(d.get('ts'))
    if ts>datetime.now(timezone.utc)+timedelta(minutes=5): return fail('Future timestamps are not accepted.')
    with connect() as c:
        s=settings(c,True); r=c.execute("SELECT id FROM eg_rooms WHERE id=%s AND source='device'",(room,)).fetchone()
        if not r: return fail('Register a device location first.',404)
        last=latest(c,room)
        if last and ts<=last: return fail('Duplicate or out-of-order reading.',409)
        b=load_model(c,room); result=insert(c,room,ts,k,'device',None,b,prior(c,room),s['guard'])
    return reply(result),201

@app.post('/api/import')
@api_auth
def import_csv():
    f=request.files.get('file'); room=request.form.get('room_id','')
    if not f: return fail('Select a CSV file.')
    try: reader=csv.DictReader(io.StringIO(f.read().decode('utf-8-sig'))); rows=[]
    except UnicodeError: return fail('CSV must be UTF-8.')
    if not reader.fieldnames or not {'ts','kwh'}.issubset(reader.fieldnames): return fail('CSV headers must include ts,kwh.')
    for i,row in enumerate(reader):
        if i>=2000: return fail('Maximum 2,000 rows per import.')
        rows.append((timestamp(row['ts']),number(row['kwh'],0,100000)))
    if not rows: return fail('CSV has no data.')
    rows.sort(); now=datetime.now(timezone.utc)
    if len({t for t,k in rows})!=len(rows) or rows[-1][0]>now+timedelta(minutes=5): return fail('Duplicate or future timestamps.')
    with connect() as c:
        s=settings(c,True)
        if not c.execute("SELECT id FROM eg_rooms WHERE id=%s AND source='device'",(room,)).fetchone(): return fail('Select a registered device location.')
        last=latest(c,room)
        if last and rows[0][0]<=last: return fail('CSV must follow the last existing reading.',409)
        b=load_model(c,room); p=prior(c,room); count=0
        for t,k in rows:
            result=insert(c,room,t,k,'device',None,b,p,s['guard']);p=(p+[k])[-5:];count+=int(result['flagged'])
    return jsonify(imported=len(rows),flagged=count,note='Imported as device/CSV data. Train the location model after at least 168 readings.')

@app.get('/api/export/<kind>')
@api_auth
def export(kind):
    scope=request.args.get('scope','simulation'); room=request.args.get('room','')
    if scope not in ('simulation','device'): return fail('Invalid scope.')
    with connect() as c:
        if kind=='alerts':
            alert_filter=request.args.get('filter','all')
            if alert_filter not in ('all','high','medium','low','new','reviewed','resolved','false_alarm'): return fail('Invalid alert filter.')
            rows=c.execute('SELECT r.room_id,r.ts,r.kwh,r.expected,r.ratio,a.severity,a.status,a.message,a.note FROM eg_alerts a JOIN eg_readings r ON r.id=a.reading_id WHERE r.source=%s AND (%s=\'all\' OR a.severity=%s OR a.status=%s) ORDER BY r.ts DESC LIMIT 50000',(scope,alert_filter,alert_filter,alert_filter)).fetchall()
            fields=['room_id','ts','kwh','expected','ratio','severity','status','message','note']
        elif kind=='readings': rows=c.execute('SELECT room_id,ts,kwh,expected,ratio,score,flagged,source FROM eg_readings WHERE source=%s AND (%s=\'\' OR room_id=%s) ORDER BY ts DESC LIMIT 50000',(scope,room,room)).fetchall();fields=['room_id','ts','kwh','expected','ratio','score','flagged','source']
        else: return fail('Unknown export.',404)
    out=io.StringIO(); writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
    for row in rows:
        writer.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in serialize(row).items()})
    return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename="energyguard-{kind}.csv"'})

if __name__=='__main__':
    initialize();app.run(port=int(os.getenv('PORT','8000')))
