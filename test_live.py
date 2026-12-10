import asyncio,json,sys,uuid,httpx
async def main():
    base=sys.argv[1].rstrip('/');sid='practice-'+uuid.uuid4().hex;d=json.load(open('sample.json'))['deliveries']
    async with httpx.AsyncClient(base_url=base,timeout=8) as c:
        r=await c.get('/health');assert r.status_code==200 and r.json()=={'status':'ok'}
        async def check(i):
            x=d[i];e=dict(x['event'],session_id=sid);r=await c.post('/decide',json=e);assert r.status_code==x['status'],r.text
            actual=r.json();expected=dict(x['body']);actual.pop('explanation',None);expected.pop('explanation',None);assert actual==expected,(actual,expected);print('PASS',e['seq'])
        await check(0);await check(1);task=asyncio.create_task(check(3));await asyncio.sleep(.03);await check(2);await task
        for i in range(4,len(d)):await check(i)
        await check(5)
asyncio.run(main())
