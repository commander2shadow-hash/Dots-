from fastapi import Request, HTTPException
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from .config import settings

def _serializer():
    if not settings.session_secret:
        raise RuntimeError("SESSION_SECRET is not configured.")
    return URLSafeTimedSerializer(settings.session_secret, salt="shadow-session")

def make_session(password):
    if not settings.web_password or password != settings.web_password:
        raise HTTPException(status_code=401, detail="Invalid password")
    return _serializer().dumps({"authenticated": True})

def require_auth(request: Request):
    try:
        data = _serializer().loads(request.cookies.get("shadow_session", ""), max_age=604800)
    except (BadSignature, SignatureExpired, RuntimeError):
        raise HTTPException(status_code=401, detail="Please sign in")
    if not data.get("authenticated"):
        raise HTTPException(status_code=401, detail="Please sign in")
