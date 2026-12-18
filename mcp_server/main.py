import json
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from mcp_server.oauth import _base_url, router as oauth_router, verify_token
from mcp_server.tools import TOOL_REGISTRY

app = FastAPI(title="Webnovel Radar MCP Server")
app.include_router(oauth_router)

TOOL_SCHEMAS = [
    {
        "name": "get_rankings",
        "description": TOOL_REGISTRY["get_rankings"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string", "enum": ["fanqie", "qidian", "qimao", "jjwxc"]},
                "board_type": {"type": "string", "default": "read"},
                "channel": {"type": "string", "enum": ["male", "female"], "default": "male"},
                "category": {"type": "string"},
                "snapshot_date": {"type": "string", "description": "YYYY-MM-DD"},
                "limit": {"type": "integer", "default": 50},
            },
            "required": ["platform"],
        },
    },
    {
        "name": "get_book_detail",
        "description": TOOL_REGISTRY["get_book_detail"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string"},
                "title": {"type": "string"},
                "book_id": {"type": "string"},
            },
            "required": ["platform"],
        },
    },
    {
        "name": "compare_rankings",
        "description": TOOL_REGISTRY["compare_rankings"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string"},
                "board_type": {"type": "string", "default": "read"},
                "date_a": {"type": "string"},
                "date_b": {"type": "string"},
                "channel": {"type": "string", "default": "male"},
                "limit": {"type": "integer", "default": 50},
            },
            "required": ["platform"],
        },
    },
    {
        "name": "get_rising_books",
        "description": TOOL_REGISTRY["get_rising_books"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string"},
                "days": {"type": "integer", "default": 7},
                "channel": {"type": "string", "default": "male"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "analyze_genre_trends",
        "description": TOOL_REGISTRY["analyze_genre_trends"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "genres": {"type": "array", "items": {"type": "string"}},
                "days": {"type": "integer", "default": 30},
                "platform": {"type": "string"},
            },
        },
    },
    {
        "name": "search_hot_books",
        "description": TOOL_REGISTRY["search_hot_books"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string"},
                "platform": {"type": "string"},
                "category": {"type": "string"},
                "limit": {"type": "integer", "default": 20},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "get_new_books",
        "description": TOOL_REGISTRY["get_new_books"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string"},
                "channel": {"type": "string", "default": "male"},
                "category": {"type": "string"},
                "snapshot_date": {"type": "string"},
                "limit": {"type": "integer", "default": 50},
            },
            "required": ["platform"],
        },
    },
    {
        "name": "get_book_history",
        "description": TOOL_REGISTRY["get_book_history"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string"},
                "title": {"type": "string"},
                "book_id": {"type": "string"},
                "days": {"type": "integer", "default": 30},
            },
            "required": ["platform"],
        },
    },
    {
        "name": "cross_platform_search",
        "description": TOOL_REGISTRY["cross_platform_search"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "author": {"type": "string"},
            },
            "required": ["title"],
        },
    },
    {
        "name": "generate_market_report",
        "description": TOOL_REGISTRY["generate_market_report"][1],
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "focus_genres": {"type": "array", "items": {"type": "string"}},
                "days": {"type": "integer", "default": 7},
                "target_channel": {"type": "string", "default": "male"},
            },
        },
    },
]


def _check_auth(request: Request, authorization: str | None) -> None:
    base = _base_url(request)
    www_auth = f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource"'
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized", headers={"WWW-Authenticate": www_auth})
    token = authorization.removeprefix("Bearer ").strip()
    try:
        verify_token(token, expected_type="access")
    except HTTPException as exc:
        raise HTTPException(status_code=401, detail=exc.detail, headers={"WWW-Authenticate": www_auth}) from exc


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.post("/mcp")
async def mcp_endpoint(request: Request, authorization: str | None = Header(default=None)):
    _check_auth(request, authorization)
    body: dict[str, Any] = await request.json()
    method = body.get("method")
    rpc_id = body.get("id")
    params = body.get("params") or {}

    if method == "initialize":
        return JSONResponse({
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "webnovel-radar", "version": "1.0.0"},
            },
        })
    if method == "notifications/initialized":
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {}})
    if method == "tools/list":
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOL_SCHEMAS}})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in TOOL_REGISTRY:
            return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}, status_code=404)
        try:
            res = TOOL_REGISTRY[name][0](**args)
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}]},
            })
        except Exception as exc:
            return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]}})

    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Unsupported method: {method}"}}, status_code=400)
