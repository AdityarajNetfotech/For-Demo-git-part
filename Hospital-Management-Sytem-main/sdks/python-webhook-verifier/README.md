# meridian-webhook-verifier

[![PyPI](https://img.shields.io/badge/PyPI-meridian--webhook--verifier-3776AB?logo=python)](https://pypi.org/project/meridian-webhook-verifier/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Single-import HMAC verification for Meridian HMS outbound FHIR webhooks. Drop into Flask / FastAPI / generic WSGI/ASGI in under 5 minutes.

## Install

```bash
pip install meridian-webhook-verifier
```

## Quickstart — Flask

```python
from flask import Flask, request, abort
from meridian_webhook_verifier import verify_signature

app = Flask(__name__)
SECRET = os.environ["MERIDIAN_WEBHOOK_SECRET"]   # whsec_...

@app.post("/webhooks/meridian")
def receive():
    if not verify_signature(SECRET, request.get_data(), request.headers.get("X-FHIR-Signature", "")):
        abort(401)
    payload = request.get_json()
    print("Event:", payload["event"], "FHIR:", payload["resource"]["resourceType"])
    return {"ok": True}
```

## Quickstart — FastAPI

```python
from fastapi import FastAPI, Request, HTTPException
from meridian_webhook_verifier import verify_signature_async

app = FastAPI()
SECRET = os.environ["MERIDIAN_WEBHOOK_SECRET"]

@app.post("/webhooks/meridian")
async def receive(request: Request):
    raw = await request.body()
    sig = request.headers.get("x-fhir-signature", "")
    if not await verify_signature_async(SECRET, raw, sig):
        raise HTTPException(401, "bad signature")
    payload = await request.json()
    return {"event": payload["event"]}
```

## Quickstart — Decorator

```python
from meridian_webhook_verifier.flask_ext import meridian_webhook

@app.post("/webhooks/meridian")
@meridian_webhook(secret_env="MERIDIAN_WEBHOOK_SECRET")
def receive(payload):
    print(payload["event"], payload["resource"])
    return "ok"
```

## API

- `verify_signature(secret: str, body: bytes, received_sig: str) -> bool` — constant-time HMAC verify
- `verify_signature_async(...)` — same, awaitable wrapper
- `compute_signature(secret: str, body: bytes) -> str` — for tests
- `meridian_webhook(secret_env: str)` — Flask route decorator
- `MeridianWebhookMiddleware` — FastAPI/Starlette middleware

## Security

- HMAC-SHA256 with constant-time comparison (no timing leaks)
- Secret is hashed once with SHA-256 before being used as the HMAC key — matches Meridian server signing
- Rejects empty / malformed signatures explicitly

## License

MIT — see [LICENSE](LICENSE)
