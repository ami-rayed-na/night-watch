import asyncio,json,re,time
from collections import Counter
from datetime import datetime,date
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from engine import *
app=FastAPI(); sessions={}
ACK=dict(decision='ACK',reason_codes=['NONE'],matched_rules=[],actions=[])
FIELDS={'SESSION_START':'config','SESSION_END':'','RULES_UPDATE':'rules','ANALYST_VERDICT':'ref_seq verdict','BENEFICIARY_ADD':'customer beneficiary','BILL_PAY':'customer account_id amount biller_category','CARD_TXN':'customer account_id amount card_id merchant entry_mode','DEVICE_CHANGE':'customer old_device_id new_device_id','LOGIN':'customer device_id geo success','MFS_CASHOUT':'customer account_id amount agent_id geo','PASSWORD_RESET':'customer device_id method','REMITTANCE_IN':'customer account_id amount source_country','SALARY_CREDIT':'customer account_id amount source','SIM_SWAP':'customer','TRANSFER':'customer account_id amount rail device_id geo counterparty'}
ENUM={'rail':'NPSB BEFTN RTGS INTERNAL','entry_mode':'ONLINE POS','verdict':'FRAUD LEGIT','segment':'STUDENT SALARIED BUSINESS ELDERLY EXPAT_FAMILY GENERAL','age_band':'18-25 26-35 36-45 46-59 60+'}
BLOCKS={'customer':'id segment age_band account_age_days last_active_days avg_monthly_out home_geo','counterparty':'account_id bank name first_seen','beneficiary':'account_id bank name','merchant':'id category country','config':'night_start night_end hold_capacity_per_hour gap_timeout_ms accounts rules'}
class Bad(Exception):pass
def require(o,fields):
    if not isinstance(o,dict):raise Bad('INVALID_FIELD')
    for k in fields.split():
        if k not in o or (o[k] is None and k!='first_seen'):raise Bad('MISSING_FIELD')
        v=o[k]
        if k in BLOCKS:require(v,BLOCKS[k])
        elif k in ('seq','amount','ref_seq','account_age_days','last_active_days','avg_monthly_out','hold_capacity_per_hour','gap_timeout_ms','balance'):
            if type(v)!=int or v<(1 if k in ('seq','amount','ref_seq') else 0):raise Bad('INVALID_FIELD')
        elif k=='success':
            if type(v)!=bool:raise Bad('INVALID_FIELD')
        elif k=='accounts':
            if not isinstance(v,list):raise Bad('INVALID_FIELD')
            for a in v:require(a,'account_id customer_id balance')
        elif k=='rules':
            if not isinstance(v,dict):raise Bad('INVALID_FIELD')
        elif k in ('ts','received_at','night_start','night_end'):
            if not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+06:00',v):raise Bad('INVALID_FIELD')
            try:datetime.fromisoformat(v)
            except ValueError:raise Bad('INVALID_FIELD')
        elif k=='first_seen':
            if v is not None:
                try:
                    if not re.fullmatch(r'\d{4}-\d\d-\d\d',v):raise ValueError()
                    date.fromisoformat(v)
                except (TypeError,ValueError):raise Bad('INVALID_FIELD')
        elif not isinstance(v,str) or (k in ENUM and v not in ENUM[k].split()):raise Bad('INVALID_FIELD')
def validate(e):
    require(e,'session_id seq type ts received_at')
    if e['type'] not in FIELDS:raise Bad('UNKNOWN_TYPE')
    require(e,FIELDS[e['type']]);
    if e['type'] in ('TRANSFER','MFS_CASHOUT') and 'memo' in e and e['memo'] is not None and not isinstance(e['memo'],str):raise Bad('INVALID_FIELD')
    if datetime.fromisoformat(e['received_at'])<ts(e):raise Bad('INVALID_FIELD')
def clean_event(e):
    allowed=('session_id seq type ts received_at '+FIELDS[e['type']]).split()
    if e['type'] in ('TRANSFER','MFS_CASHOUT'):allowed.append('memo')
    result={k:e[k] for k in allowed if k in e}
    for k in ('customer','counterparty','beneficiary','merchant','config'):
        if k in result:result[k]={x:result[k][x] for x in BLOCKS[k].split() if x in result[k]}
    return result
class Session:
    def __init__(self):
        self.next=1;self.pending={};self.cache={};self.history=[];self.bal={};self.frozen=set();self.fraud=set();self.holds={};self.verdicts=set();self.hourly=Counter();self.rules=[];self.default={'decision':'APPROVE','reason':'NONE'};self.capacity=0;self.gap=1.5;self.lock=asyncio.Lock();self.worker=None;self.wake=asyncio.Event();self.events={}
    async def apply(self,e):
        t=e['type'];q=e['seq'];response=dict(ACK);status=200
        if t in ('SESSION_START','RULES_UPDATE'):
            if t=='SESSION_START':
                c=e['config'];self.bal={a['account_id']:a['balance'] for a in c['accounts']};self.capacity=c['hold_capacity_per_hour'];self.gap=c['gap_timeout_ms']/1000;rs=c['rules'];self.default=rs['default']
            else:rs=e['rules']
            try:self.rules=await compile_set(rs);self.default=rs['default']
            except Exception:status=422;response={'error':'COMPILATION_FAILED'}
        elif t=='ANALYST_VERDICT':
            ref=e['ref_seq'];old=self.events.get(ref)
            if ref not in self.verdicts and old:
                self.verdicts.add(ref); fraud=e['verdict']=='FRAUD'
                if fraud and old['type']=='TRANSFER':self.fraud.add(old['counterparty']['account_id'])
                if ref in self.holds:
                    self.holds.pop(ref)
                    if fraud:self.bal[old['account_id']]+=old['amount']
                    elif old.get('rail')=='INTERNAL':self.bal[old['counterparty']['account_id']]+=old['amount']
        elif t in OUT+IN:
            a=e['account_id'];amount=e['amount'];decision='APPROVE';reasons=['NONE'];matched=[];actions=[];facts=None
            if t in IN:self.bal[a]+=amount
            elif a in self.frozen:decision='DECLINE';reasons=['ACCOUNT_FROZEN']
            elif self.bal[a]<amount:decision='DECLINE';reasons=['INSUFFICIENT_FUNDS']
            else:
                allkeys=dict.fromkeys(k for r in self.rules for k in keys(r['when'])); values={k:fact(k,e,self) for k in allkeys};facts={k:v for k,v in values.items() if not k.startswith('event.')}
                hits=[]
                for r in self.rules:
                    if evaluate(r['when'],values):
                        hits.append(r);matched.append(r['id'])
                        if r['stop']:break
                if hits:
                    decision=max((r['then']['decision'] for r in hits),key=['APPROVE','HOLD','DECLINE'].index)
                    reasons=list(dict.fromkeys(r['then']['reason'] for r in hits))
                else:decision=self.default['decision'];reasons=[self.default['reason']]
                hour=ts(e).strftime('%Y-%m-%dT%H')
                if decision=='HOLD' and self.hourly[hour]>=self.capacity:decision='APPROVE';reasons=['HOLD_CAPACITY_EXCEEDED']
                if decision=='DECLINE' and any(r['then']['decision']=='DECLINE' and r['then'].get('freeze',False) for r in hits):self.frozen.add(a);actions=[{'type':'FREEZE','account_id':a}]
                if decision in ('HOLD','APPROVE'):
                    self.bal[a]-=amount
                    if decision=='HOLD':self.holds[q]=True;self.hourly[hour]+=1
                    elif e.get('rail')=='INTERNAL':self.bal[e['counterparty']['account_id']]+=amount
            response=dict(decision=decision,reason_codes=reasons,matched_rules=matched,actions=actions,balance_after=self.bal[a],explanation=f'{decision}: '+', '.join(reasons))
            if facts is not None:
                response['facts']=facts
                if matched:response['explanation']=f'{decision} by '+', '.join(matched)+' ('+', '.join(reasons)+'); facts: '+', '.join(k+'='+json.dumps(v,ensure_ascii=False) for k,v in facts.items())+'.'
        self.history.append(e);self.events[q]=e
        return status,response
    async def drain(self):
        while True:
            async with self.lock:
                if not self.pending:self.worker=None;return
                if self.next in self.pending:
                    q=self.next;payload,e,fut,_=self.pending[q];delay=None
                else:
                    q=min(self.pending);delay=max(0,self.gap-(time.monotonic()-self.pending[q][3])) if len(self.pending[q])>3 else self.gap
                    self.wake.clear()
            if delay is not None:
                try:await asyncio.wait_for(self.wake.wait(),delay);continue
                except asyncio.TimeoutError:
                    async with self.lock:
                        if self.next not in self.pending:self.next=min(self.pending)
                    continue
            try:result=await self.apply(e)
            except Exception:result=(400,{'error':'INVALID_FIELD'})
            async with self.lock:
                self.pending.pop(q,None);self.cache[q]=(payload,result);self.next=q+1
                if not fut.done():fut.set_result(result)
    async def submit(self,e,raw=None):
        q=e['seq'];payload=json.dumps(e if raw is None else raw,sort_keys=True,ensure_ascii=False,separators=(',',':'))
        async with self.lock:
            if q in self.cache:
                p,r=self.cache[q];return r if p==payload else (409,{'error':'PAYLOAD_MISMATCH'})
            if q<self.next:return 409,{'error':'STALE_SEQ'}
            if q in self.pending:
                p,_,fut,_=self.pending[q]
                if p!=payload:return 409,{'error':'PAYLOAD_MISMATCH'}
            else:
                fut=asyncio.get_running_loop().create_future();self.pending[q]=(payload,e,fut,time.monotonic());self.wake.set()
                if self.worker is None:self.worker=asyncio.create_task(self.drain())
        return await asyncio.shield(fut)
@app.get('/health')
async def health():return {'status':'ok'}
@app.post('/decide')
async def decide(request:Request):
    try:e=json.loads(await request.body(),parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except Exception:return JSONResponse({'error':'MALFORMED_JSON'},400)
    if not isinstance(e,dict):return JSONResponse({'error':'MALFORMED_JSON'},400)
    try:
        validate(e);sid=e['session_id'];t=e['type']
        if sid not in sessions:
            if t!='SESSION_START':raise Bad('UNKNOWN_SESSION')
            sessions[sid]=Session()
        s=sessions[sid]
        if t in OUT+IN and (e['account_id'] not in s.bal or (e.get('rail')=='INTERNAL' and e['counterparty']['account_id'] not in s.bal)):raise Bad('UNKNOWN_ACCOUNT')
        status,body=await s.submit(clean_event(e),e);return JSONResponse(body,status)
    except Bad as ex:return JSONResponse({'error':str(ex)},400)
