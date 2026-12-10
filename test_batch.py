import asyncio, os
from unittest.mock import patch
import engine
async def run():
    texts=['first','second']; rules=[{'when':{'fact':'event.amount','op':'gte','value':v},'then':{'decision':'HOLD','reason':'NONE','freeze':False},'stop':False} for v in (1,2)]
    engine.CACHE.clear()
    with patch.dict(os.environ,{'LLM_API_KEY':'mock-only'}),patch.object(engine,'remote_batch',return_value=rules) as provider:
        assert await engine.compile_texts(texts)==rules
        assert await engine.compile_texts(texts)==rules
        provider.assert_called_once_with(texts)
    print('PASS one batch request and cached reuse (mock provider)')
asyncio.run(run())
