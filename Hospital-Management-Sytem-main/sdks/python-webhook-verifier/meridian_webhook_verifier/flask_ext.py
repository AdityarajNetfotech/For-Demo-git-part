"""Flask integration helpers."""
import os
import json
from functools import wraps

from . import verify_signature, MeridianSignatureError


def meridian_webhook(secret_env: str = "MERIDIAN_WEBHOOK_SECRET", header: str = "X-FHIR-Signature"):
    """Flask route decorator that verifies the signature and parses the JSON body
    for you. Your handler receives a single arg: the parsed payload dict.

    Usage:
        @app.post("/webhooks/meridian")
        @meridian_webhook(secret_env="MY_SECRET")
        def receive(payload):
            print(payload["event"])
            return "ok"
    """
    secret = os.environ.get(secret_env)
    if not secret:
        raise MeridianSignatureError(f"env var {secret_env} is not set")

    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            from flask import request, abort
            raw = request.get_data()
            received = request.headers.get(header, "")
            if not verify_signature(secret, raw, received):
                abort(401, "Invalid Meridian webhook signature")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                abort(400, "Invalid JSON body")
            return fn(payload, *args, **kwargs)
        return wrapped
    return decorator
