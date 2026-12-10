import re, unicodedata, json, os, asyncio, urllib.request, urllib.error, logging
from datetime import datetime, date
from collections import Counter
OUT='TRANSFER MFS_CASHOUT CARD_TXN BILL_PAY'.split(); IN='SALARY_CREDIT REMITTANCE_IN'.split()
def get(o,k):
    for p in k.split('.'):
        if not isinstance(o,dict): return None
        o=o.get(p)
    return o
def ts(e): return datetime.fromisoformat(e['ts'])
def equal(a,b): return type(a)==type(b) and a==b
def evaluate(c, facts):
    if 'all' in c:return all(evaluate(x,facts) for x in c['all'])
    if 'any' in c:return any(evaluate(x,facts) for x in c['any'])
    if 'not' in c:return not evaluate(c['not'],facts)
    a=facts.get(c['fact']); b=c.get('value'); op=c['op']
    if op=='is_missing':return a is None
    if a is None:return False
    if op in ('eq','neq'):return type(a)==type(b) and (a==b if op=='eq' else a!=b)
    if op in ('in','not_in'):return type(a) in (str,int,bool) and isinstance(b,list) and (any(equal(a,x) for x in b)==(op=='in'))
    if op=='contains_any':return isinstance(a,str) and isinstance(b,list) and any(isinstance(x,str) and unicodedata.normalize('NFC',x).lower() in unicodedata.normalize('NFC',a).lower() for x in b)
    if type(a)!=int or type(b)!=int:return False
    return {'gt':a>b,'gte':a>=b,'lt':a<b,'lte':a<=b}.get(op,False)
def keys(c):
    if 'fact' in c:yield c['fact']
    for op in ('all','any'):
        for x in c.get(op,[]):yield from keys(x)
    if 'not' in c:yield from keys(c['not'])
# Feature definitions: key, event types, window, operation, field, filter, include current.
F={}; A='account_id'; C='customer.id'; D='device_id'; P='counterparty.account_id'; K='card_id'
def add(n,key,types,w,op='count',field=None,filter=None,inc=False):F['f.'+n]=(key,types.split() if isinstance(types,str) else types,w,op,field,filter,inc)
add('agents_90m',A,'MFS_CASHOUT',90,'distinct','agent_id',inc=True)
add('bills_20m',A,'BILL_PAY',20)
for n,w in [('card_30m',30),('card_cnt_5m',5),('card_count_10m',10),('card_txn_15m',15)]:add(n,K,'CARD_TXN',w)
for w in (30,120):add(f'card_max_{w}m',K,'CARD_TXN',w,'max','amount',inc=w==120)
add('cash_count_60m',C,'MFS_CASHOUT',60);add('cash_max_45m',A,'MFS_CASHOUT',45,'max','amount');add('cashouts_10m',A,'MFS_CASHOUT',10)
for n,w,inc in [('cp_senders_30m',30,True),('payers_60m',60,False),('senders_15m',15,True),('senders_to_cp_60m',60,True)]:add(n,P,'TRANSFER',w,'distinct',A,inc=inc)
add('cust_amt_60m',C,'TRANSFER LOGIN',60,'sum','amount')
add('dev_big_60m',D,'TRANSFER MFS_CASHOUT',60,filter=lambda e:e.get('amount',0)>=10000)
fail=lambda e:e.get('success') is False
add('dev_fail_30m',D,'LOGIN',30,filter=fail);add('dev_people_60m',D,'LOGIN TRANSFER',60,'distinct',C);add('devices_60m',C,'LOGIN',60,'distinct',D)
add('failed_25m',C,'LOGIN',25,filter=fail)
for w in (20,30,45,60):add(f'failed_logins_{w}m',C,'LOGIN',w,filter=fail)
for n,k,t,f in [('last_memo',A,'TRANSFER','memo'),('last_out_memo',A,'TRANSFER MFS_CASHOUT','memo'),('last_reset_method',C,'PASSWORD_RESET','method'),('new_device',C,'DEVICE_CHANGE','new_device_id')]:add(n,k,t,None,'last',f)
for n,k,t,flt in [('device_change',C,'DEVICE_CHANGE',None),('fail',C,'LOGIN',fail),('login',C,'LOGIN',lambda e:e.get('success') is True),('out',A,OUT,None),('reset',C,'PASSWORD_RESET',None),('sim_swap',C,'SIM_SWAP',None)]:add('mins_since_'+n,k,t,None,'since',filter=flt)
add('out_cnt_60m',A,OUT,60)
for w in (10,15,20,25,30):add(f'out_count_{w}m',A,OUT,w)
for w in (15,30,60,90):add(f'out_sum_{w}m',A,OUT,w,'sum','amount')
add('out_sum_30m_inc',A,OUT,30,'sum','amount',inc=True);add('out_new_sum_90m',A,'TRANSFER',90,'sum','amount',filter=lambda e:get(e,'counterparty.first_seen') is None)
add('small_card_10m',K,'CARD_TXN',10,filter=lambda e:e['amount']<=100);add('tr_max_60m',A,'TRANSFER',60,'max','amount')
EVENT_KEYS=set(re.findall(r'^\s*(event\.[\w.]+)\s{2,}',open(os.path.join(os.path.dirname(__file__),'rule_reference.txt')).read(),re.M))
def fact(n,e,s):
    if n in EVENT_KEYS:return get(e,n[6:])
    if n in F:
        k,types,w,op,field,flt,inc=F[n]; v=get(e,k)
        if v is None:return None
        h=[x for x in s.history+([e] if inc else []) if x['type'] in types and equal(get(x,k),v) and (w is None or 0<=(ts(e)-ts(x)).total_seconds()<=w*60) and (flt is None or flt(x))]
        vals=[get(x,field) for x in h if field and get(x,field) is not None]
        if op=='count':return len(h)
        if op=='distinct':return len({(type(v),v) for v in vals})
        if op=='sum':return sum(vals)
        if op=='max':return max(vals,default=None)
        if op=='last':return get(h[-1],field) if h else None
        if op=='since':return int((ts(e)-ts(h[-1])).total_seconds()//60) if h else None
    if n=='account.balance':return s.bal[e[A]]
    if n=='txn.hour':return ts(e).hour
    if n=='txn.geo_is_home':return e['geo']==get(e,'customer.home_geo') if 'geo' in e else None
    if n=='txn.amount_pct_of_monthly_avg':return e['amount']*100//max(1,get(e,'customer.avg_monthly_out'))
    if e['type']=='TRANSFER':
        cp=e['counterparty']; first=cp['first_seen']
        if n=='counterparty.is_new':return first is None
        if n=='counterparty.first_seen_days':return (ts(e).date()-date.fromisoformat(first)).days if first else None
        if n=='counterparty.confirmed_fraud':return cp['account_id'] in s.fraud
        if n=='counterparty.mins_since_beneficiary_add':
            h=[x for x in s.history if x['type']=='BENEFICIARY_ADD' and get(x,C)==get(e,C) and get(x,'beneficiary.account_id')==cp['account_id']]
            return int((ts(e)-ts(h[-1])).total_seconds()//60) if h else None
    return None
CACHE={}
def leaf(f,o,v):return dict(fact=f,op=o,value=v)
def fallback(text):
    # Limited local grammar for explicitly recognizable clauses; unknown wording fails closed.
    t=text.lower().replace('’',"'")
    def num(pattern):
        m=re.search(pattern,t);return int(m.group(1)) if m else None
    sim=num(r'(?:sim swap was|sim was swapped) (\d+) minutes ago or less')
    failn=num(r'failed to log in (\d+) or more times')
    fw=num(r'failed to log in \d+ or more times in the (\d+) minutes')
    amt=num(r'amount is (?:at least )?(\d+)')
    cnt=num(r'(?:at least )?(\d+)(?: or more)? outgoing payment')
    win=num(r'in the (\d+) minutes before this one')
    conditions=[]
    if sim is not None:conditions.append(leaf('f.mins_since_sim_swap','lte',sim))
    if failn is not None and fw is not None:conditions.append(leaf(f'f.failed_logins_{fw}m','gte',failn))
    if 'never paid before' in t:conditions.append(leaf('counterparty.is_new','eq',True))
    if amt is not None and cnt is not None and win is not None:conditions.append({'any':[leaf('event.amount','gte',amt),leaf(f'f.out_count_{win}m','gte',cnt)]})
    if not (sim is not None and ((failn is not None and fw is not None and len(conditions)==2) or (amt is not None and cnt is not None and len(conditions)==3))):raise ValueError('Unsupported local grammar')
    decision=re.search(r'\b(approve|hold|decline) it\b',t).group(1).upper()
    reason=next((r for r in ['ACCOUNT_TAKEOVER','MULE_ACTIVITY','SOCIAL_ENGINEERING_SCAM','CARD_TESTING','DORMANT_REACTIVATION'] if r.lower().replace('_',' ') in t),'NONE')
    return {'when':{'all':conditions},'then':{'decision':decision,'reason':reason,'freeze':'freeze the account' in t},'stop':"don't check any further rules" in t}
def remote_batch(texts):
    key=os.getenv('LLM_API_KEY')
    if not key:raise ValueError('LLM_API_KEY is not configured')
    url=os.getenv('LLM_BASE_URL','https://api.groq.com/openai/v1'); model=os.getenv('LLM_MODEL','openai/gpt-oss-20b')
    ref=open(os.path.join(os.path.dirname(__file__),'compiler_reference.txt'),encoding='utf-8').read()
    payload={'model':model,'messages':[{'role':'system','content':ref},{'role':'user','content':json.dumps(texts,ensure_ascii=False)}],'temperature':0,'response_format':{'type':'json_object'},'max_completion_tokens':min(2500,max(800,len(texts)*450))}
    if 'groq.com' in url and model.startswith('openai/gpt-oss'):payload['reasoning_effort']='low'
    req=urllib.request.Request(url.rstrip('/')+'/chat/completions',json.dumps(payload).encode(),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    req.add_header('User-Agent', 'NightWatch/3.0')
    try:
        with urllib.request.urlopen(req,timeout=4.8) as response:out=json.loads(json.load(response)['choices'][0]['message']['content'])
    except urllib.error.HTTPError as e:
        detail=e.read(1500).decode(errors='replace')
        raise ValueError(f'Provider HTTP {e.code}: {detail}') from e
    result=out['rules']
    if not isinstance(result,list) or len(result)!=len(texts):raise ValueError('Provider returned wrong rule count')
    return [validate_rule(r) for r in result]

def remote(text):return remote_batch([text])[0]
REASONS={'NONE','ACCOUNT_TAKEOVER','MULE_ACTIVITY','SOCIAL_ENGINEERING_SCAM','CARD_TESTING','DORMANT_REACTIVATION'}
def validate_rule(r):
    def walk(c,depth=0):
        if not isinstance(c,dict) or depth>8:raise ValueError('Invalid condition')
        if 'fact' in c:
            op=c.get('op'); v=c.get('value')
            if not isinstance(c['fact'],str) or op not in 'eq neq gt gte lt lte in not_in contains_any is_missing'.split():raise ValueError('Invalid leaf')
            if set(c)-{'fact','op','value'}:raise ValueError('Unexpected leaf keys')
            if op!='is_missing' and 'value' not in c:raise ValueError('Missing value')
            if op in ('gt','gte','lt','lte') and type(v)!=int:raise ValueError('Invalid number')
            if op in ('in','not_in','contains_any') and not isinstance(v,list):raise ValueError('Invalid list')
            if op=='contains_any' and any(type(x)!=str for x in v):raise ValueError('Invalid text list')
            if op in ('eq','neq') and type(v) not in (str,int,bool,type(None)):raise ValueError('Invalid scalar')
        elif set(c)=={'not'}:walk(c['not'],depth+1)
        elif set(c) in ({'all'},{'any'}):
            children=next(iter(c.values()))
            if not isinstance(children,list):raise ValueError('Invalid group')
            for x in children:walk(x,depth+1)
        else:raise ValueError('Invalid condition')
    if not isinstance(r,dict) or set(r)!={'when','then','stop'}:raise ValueError('Invalid rule')
    walk(r['when']); outcome=r['then']
    if outcome['decision'] not in ('APPROVE','HOLD','DECLINE') or outcome['reason'] not in REASONS or type(r['stop']) is not bool or type(outcome.get('freeze',False)) is not bool:raise ValueError('Invalid outcome')
    if outcome.get('freeze') and outcome['decision']!='DECLINE':raise ValueError('Invalid freeze')
    return r
async def compile_one(text):
    return (await compile_texts([text]))[0]

async def compile_texts(texts):
    pending=list(dict.fromkeys(t for t in texts if t not in CACHE))
    if pending and os.getenv('LLM_API_KEY'):
        try:
            compiled=await asyncio.wait_for(asyncio.to_thread(remote_batch,pending),5.2)
            CACHE.update(zip(pending,compiled))
        except Exception as e:
            logging.getLogger(__name__).warning('Rule provider failed: %s',e)
    for t in pending:
        if t not in CACHE:CACHE[t]=validate_rule(fallback(t))
    return [CACHE[t] for t in texts]

async def compile_set(rs):
    enabled=sorted((r for r in rs['rules'] if r['enabled']),key=lambda r:(r['priority'],r['id']))
    compiled=await compile_texts([r['text'] for r in enabled])
    return [dict(c,id=r['id']) for r,c in zip(enabled,compiled)]
