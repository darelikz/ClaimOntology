"""Minimal read-only MCP (Model Context Protocol) server over stdio.

No third-party MCP dependency: speaks JSON-RPC 2.0 newline-delimited messages
on stdin/stdout and exposes read-only tools backed by the same local data as
the web workbench. No write tools are registered.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .certified_release import list_certified_releases
from .knowledge import KnowledgeStore
from .semantic import RELEASE, rulespecs
from .store import ClaimStore

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_VERSION = "2024-11-05"


def _data_dir(data_dir=None) -> Path:
    return Path(data_dir or os.getenv("CLAIMGUARD_DATA", ROOT / "build" / "web"))


def _evaluation_summary(*paths: Path) -> dict | None:
    for path in paths:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if k not in {"records", "by_error_type"}}
    return None


def tool_definitions() -> list[dict]:
    return [
        {
            "name": "query_knowledge",
            "description": "只读查询本地知识库（条款/规则/医疗/案例）",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "category": {"type": "string"},
                    "limit": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
        },
        {
            "name": "get_release",
            "description": "返回当前演示语义发布（demo-2025.1）的规则规格",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "list_certified_releases",
            "description": "列出已认证的真实条款发布包（real-terms-*）",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "get_evaluation_summary",
            "description": "返回 demo 口径与认证口径的评测摘要（不含逐案记录）",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "get_run",
            "description": "按 run_id 读取持久化的核验底稿（含理算结果与溯源）",
            "inputSchema": {
                "type": "object",
                "properties": {"run_id": {"type": "string"}},
                "required": ["run_id"],
            },
        },
    ]


def call_tool(name: str, arguments: dict | None, data_dir=None):
    args = arguments or {}
    data = _data_dir(data_dir)
    if name == "query_knowledge":
        knowledge = KnowledgeStore(data / "knowledge.sqlite3")
        limit = min(int(args.get("limit", 5) or 5), 200)
        return {"items": knowledge.list(args.get("category", ""), args.get("query", ""), "", limit)}
    if name == "get_release":
        return {"release_id": RELEASE, "rules": [s.model_dump(mode="json") for s in rulespecs()]}
    if name == "list_certified_releases":
        items = []
        for release_id, manifest_path in list_certified_releases():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            items.append({
                "release_id": manifest.get("release_id", release_id),
                "created_at": manifest.get("created_at"),
                "rule_count": len(manifest.get("rules", [])),
            })
        return {"items": items}
    if name == "get_evaluation_summary":
        return {
            "demo": _evaluation_summary(
                ROOT / "build" / "evaluation" / "evaluation.json",
                ROOT / "docs" / "reports" / "evaluation-demo.json",
            ),
            "certified": _evaluation_summary(
                ROOT / "build" / "pingan-evaluation" / "evaluation.json",
                ROOT / "docs" / "reports" / "evaluation-certified.json",
            ),
        }
    if name == "get_run":
        run_id = args.get("run_id", "")
        store = ClaimStore(data / "claimguard.sqlite3")
        value = store.get_run(run_id)
        if not value:
            raise ValueError(f"运行记录不存在：{run_id}")
        return value
    raise ValueError(f"未知工具：{name}")


def handle_message(message: dict, data_dir=None) -> dict | None:
    """Handle one JSON-RPC message; returns response or None for notifications."""
    msg_id = message.get("id")
    method = message.get("method", "")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "claimguard-readonly", "version": "0.1.0"},
        }}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": tool_definitions()}}
    if method == "tools/call":
        params = message.get("params") or {}
        try:
            result = call_tool(params.get("name", ""), params.get("arguments"), data_dir)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                "isError": False,
            }}
        except Exception as error:  # tool errors are returned to the caller, not raised
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": f"工具调用失败：{error}"}],
                "isError": True,
            }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method.startswith("notifications/"):
        return None
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"未知方法：{method}"}}


def serve_stdio(stdin=None, stdout=None, data_dir=None):
    """Read newline-delimited JSON-RPC messages from stdin; write responses to stdout."""
    src = stdin or sys.stdin
    dst = stdout or sys.stdout
    for line in src:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle_message(message, data_dir)
        if response is not None:
            dst.write(json.dumps(response, ensure_ascii=False) + "\n")
            dst.flush()
