"""Operations calculations, durable notification outbox and scheduled reports."""
import os,json,smtplib,ssl
from datetime import datetime,timedelta,timezone
from email.message import EmailMessage
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from psycopg.types.json import Jsonb
from ml import IST

CHANNELS=('telegram','email','whatsapp','push')
DEFAULT={'slabs':[{'upto':100,'rate':7},{'upto':None,'rate':7}],'tou':[1]*24,'currency':'INR'}

def tariff_config(d):
    slabs=d.get('slabs');tou=d.get('tou')
    if not isinstance(slabs,list) or not 1<=len(slabs)<=10 or not isinstance(tou,list) or len(tou)!=24:raise ValueError('Enter 1–10 slabs and 24 hourly multipliers.')
    prev=0;result=[]
    def num(x,lo,hi):
        import math
        if isinstance(x,bool):raise ValueError('Invalid numeric tariff.')
        try:x=float(x)
        except (ValueError,TypeError,OverflowError):raise ValueError('Invalid numeric tariff.')
        if not math.isfinite(x) or not lo<=x<=hi:raise ValueError('Invalid tariff range.')
        return x
    for i,s in enumerate(slabs):
        if not isinstance(s,dict):raise ValueError('Invalid slab.')
        end=s.get('upto');rate=num(s.get('rate'),0,1000)
        if end is None:
            if i!=len(slabs)-1:raise ValueError('Unlimited slab must be last.')
        else:
            end=num(end,0,1e9)
            if end<=prev or i==len(slabs)-1:raise ValueError('Slab limits must increase and end with an unlimited slab.')
            prev=end
        result.append({'upto':end,'rate':rate})
    return {'slabs':result,'tou':[num(x,0,10) for x in tou],'currency':'INR'}

def bill(rows,config):
    used=cost=0.
    for ts,k in sorted(rows):
        remaining=float(k);mult=config['tou'][ts.astimezone(IST).hour]
        for slab in config['slabs']:
            limit=slab['upto'];take=remaining if limit is None else min(remaining,max(0,limit-used))
            used+=take;remaining-=take;cost+=take*slab['rate']*mult
            if remaining<=1e-10:break
    return {'kwh':round(used,4),'cost':round(cost,2),'currency':'INR'}

def audit(c,actor,action,detail):
    c.execute('INSERT INTO eg_ops_audit(actor,action,detail) VALUES(%s,%s,%s)',(actor,action,Jsonb(detail)))

def active_tariff(c):
    r=c.execute('SELECT id,config FROM eg_tariff_versions ORDER BY id DESC LIMIT 1').fetchone()
    if r:return r
    rate=c.execute('SELECT tariff FROM eg_settings WHERE id=1').fetchone()['tariff']
    return {'id':None,'config':{'slabs':[{'upto':None,'rate':rate}],'tou':[1]*24,'currency':'INR'}}

def campus(c,scope,anchor=None):
    anchor=anchor or (c.execute('SELECT clock FROM eg_settings WHERE id=1').fetchone()['clock'] if scope=='simulation' else datetime.now(timezone.utc))
    start=anchor.astimezone(IST).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    tariff=active_tariff(c);rows=c.execute('SELECT r.room_id,r.ts,r.kwh,r.expected,m.name FROM eg_readings r JOIN eg_rooms m ON m.id=r.room_id WHERE r.source=%s AND r.ts>=%s AND r.ts<=%s ORDER BY r.ts',(scope,start,anchor)).fetchall()
    groups={}
    for r in rows:groups.setdefault(r['room_id'],[]).append(r)
    leaderboard=[]
    for room,rs in groups.items():
        paired=[r for r in rs if r['expected'] is not None];actual=sum(r['kwh'] for r in paired);expected=sum(r['expected'] for r in paired)
        savings=max(0,expected-actual) if paired else None
        leaderboard.append({'room_id':room,'name':rs[0]['name'],**bill([(r['ts'],r['kwh']) for r in rs],tariff['config']),'coverage_hours':len(rs),'compared_hours':len(paired),'ratio':round(actual/expected,4) if expected else None,'savings_kwh':round(savings,4) if savings is not None else None})
    leaderboard.sort(key=lambda r:(r['ratio'] is None,r['ratio'] or 0))
    mt=c.execute("SELECT avg(extract(epoch FROM (a.resolved_at-a.opened_at))/3600)::float AS mttr,count(*) FILTER (WHERE a.resolved_at IS NOT NULL) AS resolved FROM eg_assignments a JOIN eg_alerts b ON b.id=a.alert_id JOIN eg_readings r ON r.id=b.reading_id WHERE r.source=%s AND a.tracked",(scope,)).fetchone()
    return {'period':start.strftime('%Y-%m'),'tariff':tariff,'leaderboard':leaderboard,'estimated_cost':round(sum(r['cost'] for r in leaderboard),2),'savings_kwh':round(sum(r['savings_kwh'] or 0 for r in leaderboard),4),'mttr':mt['mttr'],'resolved':mt['resolved'],'note':'Monthly recorded energy only; slabs per meter, IST multipliers, current tariff version applied to period. Savings compare measured readings with model expectation; no weather/occupancy adjustment.'}

def subscription_valid(d):
    if not isinstance(d,dict):return False
    try:u=urlsplit(d['endpoint']);keys=d['keys']
    except (KeyError,TypeError,ValueError):return False
    host=u.hostname or ''
    allowed=host in ('fcm.googleapis.com','updates.push.services.mozilla.com','web.push.apple.com') or host.endswith('.notify.windows.com') or host.endswith('.push.apple.com')
    return u.scheme=='https' and allowed and not u.username and not u.password and u.port in (None,443) and all(isinstance(keys.get(k),str) and 20<len(keys[k])<300 for k in ('auth','p256dh'))

def configured(channel):
    env={'telegram':['EG_TELEGRAM_TOKEN','EG_TELEGRAM_CHAT'],'whatsapp':['EG_WHATSAPP_TOKEN','EG_WHATSAPP_PHONE_ID','EG_WHATSAPP_TO','EG_WHATSAPP_TEMPLATE'],'email':['EG_SMTP_HOST','EG_SMTP_USER','EG_SMTP_PASSWORD','EG_EMAIL_TO'],'push':['EG_VAPID_PRIVATE','EG_VAPID_PUBLIC','EG_VAPID_SUBJECT']}
    return all(os.environ.get(k) for k in env[channel])

def post(url,data,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    with urlopen(Request(url,data=json.dumps(data).encode(),headers=headers,method='POST'),timeout=15) as r:
        if not 200<=r.status<300:raise RuntimeError('Provider rejected notification.')

def deliver(c,channel,message):
    e=os.environ
    if channel=='telegram':post('https://api.telegram.org/bot'+e['EG_TELEGRAM_TOKEN']+'/sendMessage',{'chat_id':e['EG_TELEGRAM_CHAT'],'text':message[:4000]})
    elif channel=='whatsapp':
        post('https://graph.facebook.com/'+e.get('EG_WHATSAPP_VERSION','v23.0')+'/'+e['EG_WHATSAPP_PHONE_ID']+'/messages',{'messaging_product':'whatsapp','to':e['EG_WHATSAPP_TO'],'type':'template','template':{'name':e['EG_WHATSAPP_TEMPLATE'],'language':{'code':e.get('EG_WHATSAPP_LANGUAGE','en_US')},'components':[{'type':'body','parameters':[{'type':'text','text':message[:900].replace('\n',' ')}]}]}},e['EG_WHATSAPP_TOKEN'])
    elif channel=='email':
        msg=EmailMessage();msg['Subject']='EnergyGuard campus update';msg['From']=e.get('EG_EMAIL_FROM',e['EG_SMTP_USER']);msg['To']=e['EG_EMAIL_TO'];msg.set_content(message)
        with smtplib.SMTP_SSL(e['EG_SMTP_HOST'],int(e.get('EG_SMTP_PORT','465')),timeout=15,context=ssl.create_default_context()) as s:s.login(e['EG_SMTP_USER'],e['EG_SMTP_PASSWORD']);s.send_message(msg)
    elif channel=='push':
        from pywebpush import webpush
        subs=c.execute('SELECT subscription FROM eg_push_subscriptions').fetchall()
        if not subs:raise RuntimeError('No opted-in browser subscriptions.')
        for r in subs:
            webpush(subscription_info=r['subscription'],data=json.dumps({'title':'EnergyGuard','body':message[:180]}),vapid_private_key=e['EG_VAPID_PRIVATE'],vapid_claims={'sub':e['EG_VAPID_SUBJECT']},timeout=15)

def queue(c,key,channel,message):
    c.execute('INSERT INTO eg_outbox(event_key,channel,message) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',(key,channel,message))

def enqueue_alert(c,alert_id,room,text):
    for ch in CHANNELS:queue(c,'alert:'+str(alert_id),ch,f'EnergyGuard · {room}: {text}')

def jobs(c,limit=10):
    now=datetime.now(IST)
    for s in c.execute('SELECT * FROM eg_report_schedules WHERE enabled').fetchall():
        key=now.strftime('%Y-%m-%d') if s['cadence']=='daily' else now.strftime('%G-W%V')
        if c.execute('SELECT 1 FROM eg_report_runs WHERE schedule_id=%s AND period_key=%s',(s['id'],key)).fetchone():continue
        report=campus(c,s['scope']);r=c.execute('INSERT INTO eg_report_runs(schedule_id,period_key,report) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id',(s['id'],key,Jsonb(report))).fetchone()
        if r:queue(c,'report:'+str(r['id']),s['channel'],f"{s['name']} ({s['scope']}): {report['period']} estimated cost INR {report['estimated_cost']}, estimated savings {report['savings_kwh']} kWh, {report['resolved']} resolved alerts. Open EnergyGuard for details.")
    count=0
    enabled=[ch for ch in CHANNELS if configured(ch)]
    if not enabled:return {'delivered':0}
    marks=','.join(['%s']*len(enabled))
    for r in c.execute("SELECT * FROM eg_outbox WHERE status IN ('pending','retry') AND next_at<=now() AND channel IN ("+marks+") ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED",(*enabled,limit)).fetchall():
        try:deliver(c,r['channel'],r['message']);status='sent';error=None;count+=1
        except Exception as exc:status='failed' if r['attempts']>=4 else 'retry';error=type(exc).__name__
        c.execute("UPDATE eg_outbox SET status=%s,error=%s,attempts=attempts+1,next_at=now()+interval '5 minutes' WHERE id=%s",(status,error,r['id']))
    return {'delivered':count}
