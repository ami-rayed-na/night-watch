import asyncio, copy, json, os, time
from datetime import datetime,timedelta
import httpx
from main import app,sessions
from engine import evaluate, fact, validate_rule
S=json.load(open('sample.json'))['deliveries']; start=S[0]['event']; transfer=S[5]['event']
def event(q,kind='TRANSFER',sid='extended',**kw):
    e=copy.deepcopy(transfer) if kind=='TRANSFER' else {}
    t=(datetime.fromisoformat(start['ts'])+timedelta(seconds=q*10)).isoformat()
    e.update(session_id=sid,seq=q,type=kind,ts=t,received_at=t);e.update(kw);return e
def init(sid='extended',decision='APPROVE',capacity=1):
    e=copy.deepcopy(start);e['session_id']=sid;e['config']['hold_capacity_per_hour']=capacity;e['config']['rules']={'version':'X','default':{'decision':decision,'reason':'NONE'},'rules':[]};return e
async def run():
    sessions.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        async def post(e,status=200):
            r=await c.post('/decide',json=e);assert r.status_code==status,(e,r.text);return r.json()
        assert (await c.get('/health')).json()=={'status':'ok'}
        assert (await c.post('/decide',content='{')).json()=={'error':'MALFORMED_JSON'}
        assert (await post(event(2),400))['error']=='UNKNOWN_SESSION'
        await post(init()); bad=event(2,amount=True);assert (await post(bad,400))['error']=='INVALID_FIELD'
        assert (await post(event(2,amount=0),400))['error']=='INVALID_FIELD'
        assert (await post(event(2,account_id='missing'),400))['error']=='UNKNOWN_ACCOUNT'
        e=event(2,amount=50000);f=event(3,amount=50000)
        a,b=await asyncio.gather(post(e),post(f));assert a['balance_after']==30000 and b['reason_codes']==['INSUFFICIENT_FUNDS'];assert await post(e)==a
        assert (await post(dict(e,amount=1),409))['error']=='PAYLOAD_MISMATCH'
        print('PASS validation, concurrent debit, exact duplicate, mismatch')
        begin=time.monotonic();r=await post(event(5,amount=1));assert r['balance_after']==29999 and 1.4<=time.monotonic()-begin<8
        assert (await post(event(4),409))['error']=='STALE_SEQ'
        print('PASS gap timeout and stale event')
        await post(init('hold','HOLD'));r=await post(event(2,sid='hold',amount=10000));assert r['decision']=='HOLD' and r['balance_after']==70000
        await post(event(3,'ANALYST_VERDICT','hold',ref_seq=2,verdict='FRAUD'));assert sessions['hold'].bal['A-113']==80000
        r=await post(event(4,sid='hold',amount=10000));assert r['reason_codes']==['HOLD_CAPACITY_EXCEEDED'] and r['balance_after']==70000
        assert sessions['extended'].bal['A-113']==29999
        print('PASS hold capacity, fraud release, session isolation')
        e=init('internal');e['config']['accounts'].append({'account_id':'A-2','customer_id':'C-2','balance':10});await post(e)
        e=event(2,sid='internal',amount=100,rail='INTERNAL');e['counterparty']['account_id']='A-2';await post(e);assert sessions['internal'].bal['A-2']==110
        print('PASS internal credit')
        e=event(6,amount=1);e['memo']='abc';e['merchant']={'category':'ignore'};await post(e);assert 'merchant' not in sessions['extended'].history[-1]
        assert evaluate({'not':{'fact':'x','op':'neq','value':1}}, {'x':True})
        assert not evaluate({'fact':'x','op':'eq','value':1},{'x':True})
        assert evaluate({'fact':'x','op':'contains_any','value':['É']},{'x':'e\u0301'})
        assert evaluate({'all':[]},{}) and not evaluate({'any':[]},{})
        assert fact('f.out_count_10m',event(7),sessions['extended'])==4
        print('PASS extra fields, strict operators, Unicode, history including declines')
        r=await post(event(7,'RULES_UPDATE',rules={'version':'bad','default':{'decision':'DECLINE','reason':'NONE'},'rules':[{'id':'a','enabled':True,'priority':1,'text':'unsupported nonsense'}]}),422);assert r['error']=='COMPILATION_FAILED'
        assert (await post(event(8,amount=1)))['decision']=='APPROVE'
        print('PASS compilation failure preserves old rules')
if __name__=='__main__':
    os.environ.pop('LLM_API_KEY',None);asyncio.run(run())
