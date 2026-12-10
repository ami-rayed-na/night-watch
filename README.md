# Night Watch — free-tier edition

Uses Groq's OpenAI-compatible free-tier API by default (`openai/gpt-oss-20b`). No paid OpenAI API account is needed. Groq account limits and availability apply; free-tier throughput is not guaranteed. Hosting is separate and may cost money.

## Linux setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python test_sample.py
python test_extended.py
python test_batch.py
cp .env.example .env
nano .env
```

Create a free key at https://console.groq.com/keys and paste it as `LLM_API_KEY` in `.env`. Leave the other two settings unchanged. Save and run:

```bash
python test_provider.py
python -m uvicorn main:app --env-file .env --host 0.0.0.0 --port 8000 --workers 1
```

The provider test directly calls Groq; a fallback cannot conceal a failed live test. If it returns 429, check https://console.groq.com/settings/limits. Do not post your key or commit `.env`. Test a live local or deployed server using `python test_live.py http://localhost:8000` or the public HTTPS URL.

## Deployment and contest rules

Create a PRIVATE GitHub repository with the extracted files (exclude `.env`, `.venv`, `__pycache__`). Connect to a Docker-compatible host with a stable public HTTPS URL, one replica, one worker, sufficient uptime, and no sleeping. Set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in host secrets. Test the live /health and sample before submission. Hosting free tiers may sleep or expire, so verify terms and availability. Submit the base URL, GitHub repository link, and video before Dec 10 at 10 PM Bangladesh time. Make the repo public by 10:05 PM, not earlier than 10 PM. Do not commit or redeploy after the deadline; keep the service live and unchanged until Dec 14 at 10 PM Bangladesh time.

## AI disclosure

OpenAI ChatGPT was used to analyze the problem, generate code, and revise/test the implementation. The running rule compiler is configured for Groq-hosted GPT-OSS 20B. List any other coding assistants actually used by the team. Every team member should review and be able to explain the code.

## Architecture and limitations

`main.py` handles HTTP, sessions, sequencing, validation and ledger. `engine.py` implements deterministic evaluation, historical facts and natural-language compilation. `compiler_reference.txt` is a compressed reference derived from the official rule-language table; `rule_reference.txt` retains the extracted source text. The compiler batches uncached rules in one request per ruleset and caches successful translations. It does not call an LLM for each transaction. The limited local parser is used if the provider fails; unsupported rules cause compilation failure. Free-tier limits, model interpretation, output length, latency and hidden tests remain risks. Multi-rule aggregation still assumes highest severity. Session state is in memory and is lost on restart. Live provider access and public deployment were not tested by ChatGPT. No guarantee of zero-cost hosting or full hidden-test accuracy.

## Video outline

Show /health and sample test results, then explain session ordering, duplicate detection, historical facts, English-to-JSON compilation, deterministic decisions and balance/hold/freeze mechanics. Mention limitations accurately.
