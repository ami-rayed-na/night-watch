"""Direct free-provider test. No local fallback can mask a failure."""
import os,time
from dotenv import load_dotenv
from engine import remote_batch,evaluate
load_dotenv()
examples=[('If the amount is at least 7000 Taka, decline it as mule activity and keep checking the rest.',{'event.amount':7000},'DECLINE'),('If the memo contains any of these, ignoring case: "bonus", "Cash", hold it as a social engineering scam and keep checking the rest.',{'event.memo':'BONUS'},'HOLD')]
if not os.getenv('LLM_API_KEY'):raise SystemExit('Set LLM_API_KEY in .env first.')
try:
    t=time.monotonic(); rules=remote_batch([x[0] for x in examples]); elapsed=time.monotonic()-t
    for r,(_,facts,decision) in zip(rules,examples):
        assert r['then']['decision']==decision and evaluate(r['when'],facts),r
        assert not evaluate(r['when'],{}),r
        print('PASS provider translation',r)
    print(f'Both rules compiled in one call: {elapsed:.2f}s')
except Exception as exc:raise SystemExit(f'FAIL provider: {exc}')
