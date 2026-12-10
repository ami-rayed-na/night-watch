import asyncio,json,httpx
from main import app,sessions
async def run():
    sessions.clear();sample=json.load(open('sample.json'));d=sample['deliveries']
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
        async def check(i):
            x=d[i];r=await c.post('/decide',json=x['event']);assert r.status_code==x['status'],(i,r.text);assert r.json()==x['body'],(i,r.json(),x['body']);print('PASS seq',x['event']['seq'])
        await check(0);await check(1);task=asyncio.create_task(check(3));await asyncio.sleep(.03);await check(2);await task
        for i in range(4,len(d)):await check(i)
        await check(5)
        e=dict(d[5]['event'],amount=42);r=await c.post('/decide',json=e);assert r.status_code==409
if __name__=='__main__':asyncio.run(run())
