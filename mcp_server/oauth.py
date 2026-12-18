import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

router = APIRouter()

ALLOWED_REDIRECT_PREFIXES = (
    "https://oauth-redirect.googleusercontent.com/r/",
    "https://oauth-redirect-sandbox.googleusercontent.com/r/",
    "https://oauth-redirect-test.googleusercontent.com/r/",
)

_CLIENTS: dict[str, dict[str, Any]] = {}
_AUTH_CODES: dict[str, dict[str, Any]] = {}
_REVOKED_TOKENS: dict[str, int] = {}


def _signing_key() -> bytes:
    secret = os.environ.get("OAUTH_SIGNING_SECRET", "")
    if not secret:
        secret = os.environ.setdefault("OAUTH_SIGNING_SECRET", secrets.token_hex(32))
    return secret.encode("utf-8")


def _base_url(request: Request) -> str:
    env_url = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    if env_url:
        return env_url
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.url.netloc)
    return f"{proto}://{host}".rstrip("/")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_allowed_redirect(uri: str) -> bool:
    if any(uri.startswith(prefix) for prefix in ALLOWED_REDIRECT_PREFIXES):
        return True
    parsed = urlparse(uri)
    return parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")


def _cleanup_expired() -> None:
    now = int(time.time())
    for k in [k for k, v in _AUTH_CODES.items() if int(v.get("exp", 0)) < now]:
        _AUTH_CODES.pop(k, None)
    for h in [h for h, exp in _REVOKED_TOKENS.items() if exp < now]:
        _REVOKED_TOKENS.pop(h, None)


def _decode_token_exp(token: str) -> int | None:
    parts = token.split(".")
    if len(parts) != 2:
        return None
    try:
        payload = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
        exp = payload.get("exp")
        return int(exp) if exp is not None else None
    except Exception:
        return None


def issue_token(token_type: str, client_id: str, scope: str, ttl_seconds: int) -> str:
    now = int(time.time())
    payload = {
        "typ": token_type,
        "cid": client_id,
        "scope": scope,
        "iat": now,
        "exp": now + ttl_seconds,
        "jti": secrets.token_urlsafe(12),
    }
    raw = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url_encode(hmac.new(_signing_key(), raw.encode("ascii"), hashlib.sha256).digest())
    return f"{raw}.{sig}"


def verify_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 2:
        raise HTTPException(status_code=401, detail="Malformed token")
    raw, sig = parts
    expected_sig = _b64url_encode(hmac.new(_signing_key(), raw.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid token signature")
    try:
        payload = json.loads(_b64url_decode(raw).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token payload") from exc
    if payload.get("typ") != expected_type:
        raise HTTPException(status_code=401, detail="Unexpected token type")
    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="Token expired")
    if _sha256_hex(token) in _REVOKED_TOKENS:
        raise HTTPException(status_code=401, detail="Token revoked")
    return payload


def _verify_pkce(code_verifier: str, code_challenge: str, method: str) -> bool:
    if method != "S256" or not code_verifier or not code_challenge:
        return False
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    computed = _b64url_encode(digest)
    return hmac.compare_digest(computed, code_challenge)


@router.get("/.well-known/oauth-protected-resource")
async def protected_resource_metadata(request: Request):
    base = _base_url(request)
    return JSONResponse({
        "resource": f"{base}/mcp",
        "authorization_servers": [base],
        "scopes_supported": ["read:rankings"],
        "bearer_methods_supported": ["header"],
    })


@router.get("/.well-known/oauth-authorization-server")
async def authorization_server_metadata(request: Request):
    base = _base_url(request)
    return JSONResponse({
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "code_challenge_methods_supported": ["S256"],
        "scopes_supported": ["read:rankings"],
    })


@router.post("/oauth/register")
async def register_client(request: Request):
    body = await request.json()
    redirect_uris = body.get("redirect_uris") or []
    if not redirect_uris or not all(_is_allowed_redirect(u) for u in redirect_uris):
        return JSONResponse(
            {"error": "invalid_redirect_uri", "error_description": "Redirect URI is not in allowlist"},
            status_code=400,
        )

    client_id = f"wnr_{secrets.token_urlsafe(16)}"
    auth_method = body.get("token_endpoint_auth_method", "none")
    client_secret = secrets.token_urlsafe(24) if auth_method != "none" else None

    record: dict[str, Any] = {
        "client_id": client_id,
        "client_name": body.get("client_name", "Gemini Connected App"),
        "redirect_uris": redirect_uris,
        "token_endpoint_auth_method": auth_method,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "scope": body.get("scope", "read:rankings"),
    }
    if client_secret:
        record["client_secret"] = client_secret
    _CLIENTS[client_id] = record
    return JSONResponse(record, status_code=201)


@router.get("/oauth/authorize", response_class=HTMLResponse)
async def authorize_page(
    response_type: str,
    client_id: str,
    redirect_uri: str,
    state: str = "",
    scope: str = "read:rankings",
    code_challenge: str = "",
    code_challenge_method: str = "S256",
):
    if response_type != "code":
        raise HTTPException(status_code=400, detail="Only response_type=code is supported")
    if not _is_allowed_redirect(redirect_uri):
        raise HTTPException(status_code=400, detail="Invalid redirect_uri")
    if code_challenge_method != "S256" or not code_challenge:
        raise HTTPException(status_code=400, detail="PKCE S256 code_challenge is required")

    need_passcode = bool(os.environ.get("OAUTH_ADMIN_PASSCODE"))
    passcode_html = (
        '<label>管理口令：<input type="password" name="passcode" required /></label><br/><br/>'
        if need_passcode
        else ""
    )
    html = f"""
    <!doctype html>
    <html lang="zh-CN">
      <head><meta charset="utf-8"><title>授权 Webnovel Radar MCP</title></head>
      <body style="font-family:sans-serif;max-width:420px;margin:60px auto;padding:20px;border:1px solid #ddd;border-radius:8px;">
        <h2>授权 Gemini 访问扫榜服务</h2>
        <p>客户端：<code>{client_id}</code></p>
        <p>权限范围：<code>{scope}</code>（只读榜单与趋势数据）</p>
        <form method="post" action="/oauth/authorize">
          <input type="hidden" name="client_id" value="{client_id}" />
          <input type="hidden" name="redirect_uri" value="{redirect_uri}" />
          <input type="hidden" name="state" value="{state}" />
          <input type="hidden" name="scope" value="{scope}" />
          <input type="hidden" name="code_challenge" value="{code_challenge}" />
          <input type="hidden" name="code_challenge_method" value="{code_challenge_method}" />
          {passcode_html}
          <button type="submit" style="padding:8px 16px;cursor:pointer;">同意并授权</button>
        </form>
      </body>
    </html>
    """
    return HTMLResponse(html)


@router.post("/oauth/authorize")
async def authorize_submit(
    client_id: str = Form(...),
    redirect_uri: str = Form(...),
    state: str = Form(""),
    scope: str = Form("read:rankings"),
    code_challenge: str = Form(...),
    code_challenge_method: str = Form("S256"),
    passcode: str = Form(""),
):
    expected_passcode = os.environ.get("OAUTH_ADMIN_PASSCODE")
    if expected_passcode and not hmac.compare_digest(passcode, expected_passcode):
        raise HTTPException(status_code=403, detail="管理口令错误")
    if not _is_allowed_redirect(redirect_uri):
        raise HTTPException(status_code=400, detail="Invalid redirect_uri")

    _cleanup_expired()
    code = secrets.token_urlsafe(24)
    _AUTH_CODES[code] = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope,
        "code_challenge": code_challenge,
        "code_challenge_method": code_challenge_method,
        "exp": int(time.time()) + 300,
    }
    params = {"code": code}
    if state:
        params["state"] = state
    return RedirectResponse(url=f"{redirect_uri}?{urlencode(params)}", status_code=302)


@router.post("/oauth/token")
async def token_endpoint(
    grant_type: str = Form(...),
    code: str = Form(""),
    redirect_uri: str = Form(""),
    client_id: str = Form(""),
    code_verifier: str = Form(""),
    refresh_token: str = Form(""),
):
    _cleanup_expired()
    if grant_type == "authorization_code":
        if not code:
            return JSONResponse({"error": "invalid_request", "error_description": "Missing code"}, status_code=400)
        record = _AUTH_CODES.pop(code, None)
        if not record:
            return JSONResponse({"error": "invalid_grant", "error_description": "Code invalid or already used"}, status_code=400)
        if int(record["exp"]) < int(time.time()):
            return JSONResponse({"error": "invalid_grant", "error_description": "Code expired"}, status_code=400)
        if redirect_uri and record["redirect_uri"] != redirect_uri:
            return JSONResponse({"error": "invalid_grant", "error_description": "Redirect URI mismatch"}, status_code=400)
        if not _verify_pkce(code_verifier, record["code_challenge"], record["code_challenge_method"]):
            return JSONResponse({"error": "invalid_grant", "error_description": "PKCE verification failed"}, status_code=400)

        cid = client_id or record["client_id"]
        scope = record["scope"]
        return JSONResponse({
            "access_token": issue_token("access", cid, scope, ttl_seconds=3600),
            "refresh_token": issue_token("refresh", cid, scope, ttl_seconds=30 * 86400),
            "token_type": "Bearer",
            "expires_in": 3600,
            "scope": scope,
        })

    if grant_type == "refresh_token":
        if not refresh_token:
            return JSONResponse({"error": "invalid_request", "error_description": "Missing refresh_token"}, status_code=400)
        payload = verify_token(refresh_token, expected_type="refresh")
        return JSONResponse({
            "access_token": issue_token("access", payload["cid"], payload["scope"], ttl_seconds=3600),
            "refresh_token": issue_token("refresh", payload["cid"], payload["scope"], ttl_seconds=30 * 86400),
            "token_type": "Bearer",
            "expires_in": 3600,
            "scope": payload["scope"],
        })

    return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)


@router.post("/oauth/revoke")
async def revoke_endpoint(token: str = Form("")):
    now = int(time.time())
    if token:
        _REVOKED_TOKENS[_sha256_hex(token)] = _decode_token_exp(token) or (now + 30 * 86400)
    _cleanup_expired()
    return JSONResponse({"status": "revoked"})
