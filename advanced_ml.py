"""Bounded chronological ML and contextual explanations."""
from datetime import timedelta
import numpy as np
from sklearn.neighbors import LocalOutlierFactor
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_curve,precision_recall_curve,roc_auc_score,average_precision_score
from ml import matrix,baseline,features,FEATURES,fit,classify,context,metric

def contiguous(rows):
    result=[]
    for t,k,*_ in sorted(rows):
        if result and t-result[-1][0]!=timedelta(hours=1):result=[]
        result.append((t,float(k)))
    return result

def sarima(values,horizon=24):
    """SARIMA(1,0,0)(0,1,0)[24], conditional least squares on seasonal differences."""
    y=np.asarray(values,dtype=float); d=y[24:]-y[:-24]
    phi=float(np.clip(np.dot(d[:-1],d[1:])/max(np.dot(d[:-1],d[:-1]),1e-9),-.98,.98))
    residual=d[1:]-phi*d[:-1]; sigma=float(np.std(residual))
    history=list(y); prev=d[-1]; out=[]
    for i in range(horizon):
        prev=phi*prev; v=max(0,float(history[-24]+prev)); history.append(v)
        spread=1.96*sigma*np.sqrt(sum(phi**(2*j) for j in range(i+1)))
        out.append((v,max(0,v-spread),v+spread))
    return out,phi

def forecast(rows):
    seq=contiguous(rows)
    if len(seq)<168:return {'available':False,'reason':'Need 168 consecutive completed hours ending at the latest reading.'}
    seq=seq[-2160:]; vals=[k for _,k in seq]; train=vals[:-24]; actual=np.array(vals[-24:])
    predicted=np.array([p[0] for p in sarima(train)[0]]); base=np.array(train[-24:])
    def errors(p):return {'mae':float(np.mean(abs(actual-p))),'rmse':float(np.sqrt(np.mean((actual-p)**2)))}
    pred,phi=sarima(vals)
    return {'available':True,'method':'SARIMA(1,0,0)(0,1,0)[24]','phi':phi,'samples':len(vals),'backtest':{'sarima':errors(predicted),'seasonal_naive':errors(base),'hours':24},'points':[{'ts':seq[-1][0]+timedelta(hours=i+1),'kwh':round(v,4),'lower':round(lo,4),'upper':round(hi,4)} for i,(v,lo,hi) in enumerate(pred)],'note':'Approximate 95% residual intervals; conditional least squares, one chronological 24-hour holdout.'}

def explain(bundle,t,k,prior):
    if not bundle:return {'available':False,'reason':'Train the room model first.'}
    x,e=features(t,k,prior,bundle['profile'],bundle['fallback']); base=[e,x[1],x[2],0,1,e]
    model=bundle['model']; actual=-float(model.decision_function([x])[0]); impacts=[]
    for i,name in enumerate(FEATURES):
        alt=x.copy();alt[i]=base[i]; score=-float(model.decision_function([alt])[0]);impacts.append({'feature':name,'value':round(float(x[i]),4),'reference':round(float(base[i]),4),'score_change':round(actual-score,6)})
    return {'available':True,'expected':e,'actual':k,'score':actual,'contributions':sorted(impacts,key=lambda a:abs(a['score_change']),reverse=True),'note':'One-feature replacement sensitivity, not SHAP or an additive attribution. Aggregate readings cannot identify a faulty appliance.'}

def benchmark(rows):
    """Chronological held-out labelled injection, unsupervised training only."""
    split=int(len(rows)*.7); train,test=rows[:split],rows[split:]; p,f,_=baseline(train)
    scaler=StandardScaler(); x=scaler.fit_transform(matrix(train,p,f)); z=scaler.transform(matrix(test,p,f,[r[1] for r in train[-5:]])); truth=np.array([bool(r[2]) for r in test])
    lof=LocalOutlierFactor(n_neighbors=20,novelty=True,contamination=.02).fit(x)
    ae=MLPRegressor(hidden_layer_sizes=(8,3,8),max_iter=250,random_state=42,early_stopping=True).fit(x,x)
    reconstruct=lambda a:np.mean((ae.predict(a)-a)**2,axis=1)
    b=fit(train); scores={'LOF':(-lof.score_samples(z),-lof.offset_),'Autoencoder':(reconstruct(z),float(np.quantile(reconstruct(x),.98))),'Contextual Isolation Forest':(-b['model'].decision_function(matrix(test,p,f,[r[1] for r in train[-5:]])),0)}
    result=[]
    for name,(score,threshold) in scores.items():
        if len(np.unique(truth))<2:continue
        fp,tp,_=roc_curve(truth,score); precision,recall,_=precision_recall_curve(truth,score)
        sample=lambda a,b:[{'x':float(a[i]),'y':float(b[i])} for i in np.unique(np.linspace(0,len(a)-1,min(150,len(a))).astype(int))]
        result.append({**metric(name,truth,score>threshold),'roc_auc':float(roc_auc_score(truth,score)),'average_precision':float(average_precision_score(truth,score)),'roc':sample(fp,tp),'pr':sample(recall,precision)})
    return {'samples':len(test),'positives':int(sum(truth)),'methods':result,'note':'Scores on held-out injected anomalies. IF benchmark uses raw anomaly score without operational ratio guard.'}

def standby(rows,threshold=.15):
    seq=contiguous(rows); run=[]
    for t,k in reversed(seq):
        if not 0<k<=threshold:break
        run.append((t,k))
    return {'suspected':len(run)>=4,'hours':len(run),'energy':round(sum(k for _,k in run),4),'threshold':threshold,'note':'Sustained low nonzero aggregate load is a standby suspicion; equipment-level confirmation required.'}

def incidents(rows):
    grouped=[]
    for a in sorted(rows,key=lambda x:(x['room_id'],x['ts'])):
        if grouped and grouped[-1]['room_id']==a['room_id'] and a['ts']-grouped[-1]['end']<=timedelta(hours=2):
            g=grouped[-1];g['end']=a['ts'];g['alerts'].append(a['id']);g['excess']+=max(0,a['kwh']-(a['expected'] or 0))
        else:grouped.append({'room_id':a['room_id'],'start':a['ts'],'end':a['ts'],'alerts':[a['id']],'excess':max(0,a['kwh']-(a['expected'] or 0))})
    for g in grouped:
        g['recurrences']=sum(o['room_id']==g['room_id'] and o['start'].date()!=g['start'].date() and context(o['start'])[1]==context(g['start'])[1] for o in grouped)
    return sorted(grouped,key=lambda x:x['end'],reverse=True)
