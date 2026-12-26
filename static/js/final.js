'use strict';
Object.assign(pages,{
 intelligence:['Advanced intelligence','Advanced intelligence','Forecast, investigate and validate detection models.'],
 campus:['Campus operations','Campus operations','Estimated billing, normalized usage and response performance.'],
 operations:['Administration','Administration','Accounts, assignments, notification delivery and scheduled reports.']
});
let finalIdentity={role:'admin'}, finalEpoch=0;
const finalTable=(heads,rows)=>'<div class="table-wrap"><table><thead><tr>'+heads.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const fbutton=(name,id)=>'<button class="ghost" type="button" data-final="'+id+'">'+name+'</button>';
const fpanel=(title,sub,body)=>panel(title,sub,body,'','spaced');
const formData=f=>Object.fromEntries(new FormData(f));
const fs=()=>'?scope='+encodeURIComponent(scope);
function finalLoad(which){const epoch=++finalEpoch;setTimeout(async()=>{try{
 let content=await (which==='intelligence'?intelligenceContent():which==='campus'?campusContent():operationsContent());
 if(page===which&&epoch===finalEpoch&&$('#final-content')){const target=$('#final-content');target.className='';target.innerHTML=content;}
}catch(e){if(page===which&&epoch===finalEpoch&&$('#final-content'))$('#final-content').textContent=e.message}},0);
return '<div id="final-content" class="panel loading">Loading '+esc(which)+'…</div>'}
drawing.intelligence=()=>finalLoad('intelligence');drawing.campus=()=>finalLoad('campus');drawing.operations=()=>finalLoad('operations');
async function intelligenceContent(){
 const a=await api('/api/advanced'+fs()+'&room='+encodeURIComponent(room)),f=a.forecast;
 let forecast=f.available?chart(f.points,{expected:false})+finalTable(['Model','MAE','RMSE'],[['SARIMA',fmt(f.backtest.sarima.mae,3),fmt(f.backtest.sarima.rmse,3)],['Seasonal naïve',fmt(f.backtest.seasonal_naive.mae,3),fmt(f.backtest.seasonal_naive.rmse,3)]])+finalTable(['Hour IST','Predicted kWh','Approx. lower','Approx. upper'],f.points.map(p=>[esc(dt(p.ts)),fmt(p.kwh,3),fmt(p.lower,3),fmt(p.upper,3)]))+'<p class="form-note">'+esc(f.note)+'</p>':empty(f.reason);
 return fpanel('24-hour forecast',f.method||'Insufficient continuous data',forecast)+fpanel('Standby load suspicion','Sustained low nonzero load', '<div class="metric"><strong>'+esc(a.standby.suspected?'Investigate standby':'No sustained standby pattern')+'</strong><span>'+a.standby.hours+' hours · '+fmt(a.standby.energy,3)+' kWh</span></div><p>'+esc(a.standby.note)+'</p>')+
 fpanel('Grouped incidents','Same location, ≤2 hour separation · recurrence at same local hour',finalTable(['Location','Start','End','Alerts','Excess kWh','Recurrences'],a.incidents.map(i=>[esc(i.room_id),esc(dt(i.start)),esc(dt(i.end)),i.alerts.map(id=>'<button class="ghost" data-final="explain:'+id+'">#'+id+'</button>').join(' '),fmt(i.excess),i.recurrences])))+
 fpanel('Feedback-driven model promotion','Reviewed labels and chronological validation',fbutton('Train candidate and evaluate','feedback')+finalTable(['Version','Date','Promoted','Validation'],a.versions.map(v=>[v.id,esc(dt(v.created_at)),v.promoted?'Yes':'No',esc(JSON.stringify(v.metrics))])))+
 fpanel('Extra model benchmarks','LOF, compact autoencoder and IF · synthetic and UCI injection',fbutton('Run benchmark','bench')+'<div id="bench-result"></div>')+
 fpanel('Ask EnergyGuard','Read-only answers grounded in the selected data source','<form id="ask-form"><input name="question" required maxlength="500" placeholder="How much energy did we use?"><button class="primary">Ask</button></form><div id="ask-result" aria-live="polite"></div>');
}
function curveSvg(points,type){let p=points.map(v=>(25+v.x*250)+','+(145-v.y*125)).join(' ');return '<svg viewBox="0 0 300 170" role="img" aria-label="'+type+' curve" class="curve"><path d="M25 20V145H275" stroke="#a6b4cc" fill="none"/><polyline points="'+p+'" stroke="#57e5ff" fill="none" stroke-width="2"/><text x="25" y="160" fill="#a6b4cc">0</text><text x="270" y="160" fill="#a6b4cc">1</text><text x="5" y="25" fill="#a6b4cc">1</text></svg>'}
function benchmarkHtml(data){return ['synthetic','uci'].map(k=>'<h3>'+esc(k)+' · '+data[k].samples+' holdout hours</h3>'+finalTable(['Method','F1','ROC AUC','Average precision'],data[k].methods.map(m=>[esc(m.name),fmt(m.f1,3),fmt(m.roc_auc,3),fmt(m.average_precision,3)]))+data[k].methods.map(m=>'<div class="grid-2"><div>'+esc(m.name)+' · ROC (FPR / TPR)'+curveSvg(m.roc,'ROC')+'</div><div>'+esc(m.name)+' · PR (recall / precision)'+curveSvg(m.pr,'PR')+'</div></div>').join('')).join('')+'<p>'+esc(data.note)+'</p>'}
async function campusContent(){
 const a=await api('/api/campus'+fs()),t=a.tariff.config;
 return '<div class="kpis">'+kpi('Estimated monthly bill',rupee(a.estimated_cost),'','Recorded hours only','violet')+kpi('Comparative savings',fmt(a.savings_kwh),'kWh','Against model expected usage','mint')+kpi('MTTR',a.mttr==null?'—':fmt(a.mttr,2),'h',a.resolved+' resolved alerts','cyan')+'</div>'+
 fpanel('Green leaderboard',a.period+' · lowest actual/expected ratio first',finalTable(['Room','Hours','Measured kWh','Expected comparison','Savings kWh','Est. INR'],a.leaderboard.map(r=>[esc(r.name),r.coverage_hours,fmt(r.kwh),r.ratio==null?'—':fmt(r.ratio*100,1)+'%',r.savings_kwh==null?'—':fmt(r.savings_kwh),rupee(r.cost)]))+'<p>'+esc(a.note)+'</p>')+
 fpanel('Slab and time-of-use billing','Current tariff version '+(a.tariff.id??'flat rate'),'<form id="tariff-form"><label>Slabs (JSON, final limit null)</label><textarea required name="slabs" rows="5">'+esc(JSON.stringify(t.slabs,null,2))+'</textarea><label>24 IST hourly multipliers, comma separated</label><textarea required name="tou" rows="2">'+esc(t.tou.join(','))+'</textarea><button class="primary">Save new tariff version</button></form>');
}
async function operationsContent(){
 const [u,assign,sched]=await Promise.all([api('/api/users'),api('/api/assignments'+fs()),api('/api/schedules')]);let admin=finalIdentity.role==='admin',n=admin?await api('/api/notifications'):null,audit=admin?await api('/api/audit'):[];
 const opts='<option value="">Unassigned</option>'+u.filter(x=>x.enabled&&x.role!=='viewer').map(x=>'<option value="'+x.id+'">'+esc(x.username)+'</option>').join('');
 return fpanel('Active account',esc(finalIdentity.username||'Administrator')+' · '+esc(finalIdentity.role),admin?'<form id="user-form" class="form-grid"><label>Username<input required name="username"></label><label>Password<input required type="password" minlength="10" name="password"></label><label>Role<select name="role"><option>warden</option><option>viewer</option><option>admin</option></select></label><button class="primary">Create account</button></form>'+finalTable(['User','Role','Enabled','Action'],u.map(x=>[esc(x.username),esc(x.role),x.enabled?'Yes':'No',fbutton(x.enabled?'Disable':'Enable','user:'+x.id+':'+!x.enabled)])):empty('Account management requires admin access.'))+
 fpanel('Alert assignments','Open and resolved timestamps are tracked persistently',finalTable(['Alert','Room','Status','Assignee','Assign'],assign.map(x=>['#'+x.alert_id,esc(x.room_id),esc(x.status),esc(x.username||'Unassigned'),finalIdentity.role==='viewer'?'—':'<select id="assign-'+x.alert_id+'">'+opts+'</select>'+fbutton('Save','assign:'+x.alert_id)])))+
 (admin?fpanel('Notification delivery','Provider credentials are configured in Render',Object.entries(n.channels).map(([k,v])=>pill(k+': '+(v?'configured':'not configured'))).join(' ')+fbutton('Enable browser push','push')+fbutton('Disable browser push','unpush')+finalTable(['Event','Channel','Status','Attempts','Error'],n.outbox.map(x=>[esc(x.event_key),esc(x.channel),esc(x.status),x.attempts,esc(x.error||'—')]))):'')+
 fpanel('Scheduled reports','Daily or weekly report snapshots and delivery jobs',admin?'<form id="schedule-form" class="form-grid"><label>Name<input name="name" required maxlength="80"></label><label>Source<select name="scope"><option>simulation</option><option>device</option></select></label><label>Cadence<select name="cadence"><option>daily</option><option>weekly</option></select></label><label>Channel<select name="channel"><option>email</option><option>telegram</option><option>whatsapp</option><option>push</option></select></label><button class="primary">Create schedule</button></form>':'')+
 fpanel('Report history','Persistent report snapshots',finalTable(['Name','Cadence','Channel','Enabled','Action'],sched.schedules.map(x=>[esc(x.name),esc(x.cadence),esc(x.channel),x.enabled?'Yes':'No',admin?fbutton(x.enabled?'Pause':'Resume','schedule:'+x.id+':'+!x.enabled):'—']))+finalTable(['Period','Report','Cost INR','Savings kWh'],sched.runs.map(x=>[esc(x.period_key),esc(x.report.period),rupee(x.report.estimated_cost),fmt(x.report.savings_kwh)])))+
 (admin?fpanel('Audit trail','Account, assignment, tariff and review changes',finalTable(['Actor','Action','Time','Details'],audit.map(x=>[esc(x.actor),esc(x.action),esc(dt(x.created_at)),esc(JSON.stringify(x.detail))]))):'');
}
async function finalExplain(id){
 const r=await api('/api/explain/'+id);const html=r.available?finalTable(['Feature','Observed','Reference','Score change'],r.contributions.map(x=>[esc(x.feature),fmt(x.value,3),fmt(x.reference,3),fmt(x.score_change,5)]))+'<p>'+esc(r.note)+'</p>':empty(r.reason);
 meterDialog('Anomaly explanation #'+id,html);
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-final]');if(!b)return;const [op,id,value]=b.dataset.final.split(':');action(async()=>{
 if(op==='bench'){const target=$('#bench-result');target.textContent='Running models…';target.innerHTML=benchmarkHtml(await api('/api/benchmarks'));return}
 if(op==='feedback'){const r=await api('/api/feedback/retrain','POST',{room});toast(r.promoted?'Candidate promoted':'Candidate saved; validation gate not met');draw();return}
 if(op==='explain'){await finalExplain(id);return}
 if(op==='assign'){let v=$('#assign-'+id).value;await api('/api/assignments/'+id,'POST',{assignee:v?Number(v):null})}
 if(op==='user')await api('/api/users/'+id,'PATCH',{enabled:value==='true'});
 if(op==='schedule')await api('/api/schedules/'+id,'PATCH',{enabled:value==='true'});
 if(op==='push'||op==='unpush'){
  if(!('serviceWorker'in navigator)||!('PushManager'in window))throw Error('Push is unavailable in this browser.');
  const reg=await navigator.serviceWorker.ready;let sub=await reg.pushManager.getSubscription();
  if(op==='unpush'){if(sub){await api('/api/push','DELETE',{endpoint:sub.endpoint});await sub.unsubscribe()}toast('Push disabled.');return}
  const n=await api('/api/notifications');if(!n.vapid_public)throw Error('Configure VAPID keys on Render first.');
  if(Notification.permission!=='granted'&&await Notification.requestPermission()!=='granted')throw Error('Notification permission denied.');
  const key=Uint8Array.from(atob(n.vapid_public.replace(/-/g,'+').replace(/_/g,'/').padEnd(Math.ceil(n.vapid_public.length/4)*4,'=')),c=>c.charCodeAt(0));
  sub=sub||await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});await api('/api/push','POST',sub.toJSON());toast('Browser push enabled.');return
 }
 toast('Saved.');draw();
 });
});
document.addEventListener('submit',e=>{
 const f=e.target;if(!['ask-form','tariff-form','user-form','schedule-form'].includes(f.id))return;e.preventDefault();const d=formData(f);
 action(async()=>{if(f.id==='ask-form'){const a=await api('/api/ask','POST',{question:d.question,scope});$('#ask-result').innerHTML='<p>'+esc(a.answer)+'</p><small>'+esc(a.note)+' · '+esc(a.evidence.join(', '))+'</small>';return}
 if(f.id==='tariff-form')await api('/api/tariffs','POST',{slabs:JSON.parse(d.slabs),tou:d.tou.split(',').map(Number)});
 if(f.id==='user-form')await api('/api/users','POST',d);
 if(f.id==='schedule-form')await api('/api/schedules','POST',d);
 toast('Saved.');draw();});
});
api('/api/identity').then(r=>{finalIdentity=r;document.querySelector('.avatar').textContent=r.role[0].toUpperCase()}).catch(()=>{});
const previousTwin=twin;
let floorChoice='all';
drawing.overview=()=>overview();
twin=function(){
 const original=previousTwin(); const rs=scoped();if(scope==='device'&&!rs.length)return original;
 const floors=[...new Set(rs.map(r=>r.floor))].sort((a,b)=>a-b);
 const floorCards=floors.filter(f=>floorChoice==='all'||String(f)===floorChoice).map(f=>'<div class="floor-slab"><h3>Floor '+esc(f)+'</h3><div class="floor-rooms">'+rs.filter(r=>r.floor===f).map(r=>'<button class="floor-room '+(r.flagged?'pulsing':'')+'" data-quick="'+esc(r.id)+'"><strong>'+esc(r.name)+'</strong><small>'+fmt(r.kwh)+' kWh</small></button>').join('')+'</div></div>').join('');
 return '<div class="stack">'+original+fpanel('Multi-floor twin','Illustrative floor layout · click a room for details','<label>Floor <select id="floor-choice"><option value="all">All floors</option>'+floors.map(f=>'<option '+(String(f)===floorChoice?'selected':'')+'>'+esc(f)+'</option>').join('')+'</select></label><div class="floor-stack">'+floorCards+'</div>'+bars(state.totals))+"</div>";
};
document.addEventListener('change',e=>{if(e.target.id==='floor-choice'){floorChoice=e.target.value;draw()}});
document.addEventListener('click',e=>{const b=e.target.closest('[data-quick],.twin-room');if(!b)return;const r=state.rooms.find(x=>x.id===(b.dataset.quick||b.dataset.room));if(!r)return;meterDialog(r.name,'<div class="metric"><span>Latest reading</span><strong>'+fmt(r.kwh)+' kWh</strong></div><div class="metric"><span>Expected</span><strong>'+fmt(r.expected)+' kWh</strong></div><p>'+esc(r.building)+' · Floor '+esc(r.floor)+' · '+esc(dt(r.ts))+'</p>'+roomStatus(r)+'<p>'+esc(r.flagged?'Anomaly detected. Review the anomaly center.':'Latest status from shared snapshot.')+'</p>')});
const oldAlert=showAlert;showAlert=function(id){oldAlert(id);let d=document.querySelector('dialog[open]');if(d){const b=document.createElement('button');b.className='ghost';b.type='button';b.textContent='Explain model score';b.dataset.final='explain:'+id;d.append(b)}}
if('EventSource'in window){
 let source=null, timer=null;
 const connectEvents=()=>{if(source)return;source=new EventSource('/api/events?after='+encodeURIComponent(state?.event_cursor||0));source.addEventListener('change',()=>{clearTimeout(timer);timer=setTimeout(()=>{if(monitoredPages.has(page)&&!busy&&!refreshing&&!twinDragging&&!$('dialog[open]'))refresh(true,true)},350)});};
 const check=setInterval(()=>{if(state){clearInterval(check);connectEvents()}},500);
 window.addEventListener('pagehide',()=>{source?.close();clearTimeout(timer)});
}

if(['intelligence','campus','operations'].includes(window.egInitialPage))navigate(window.egInitialPage);
