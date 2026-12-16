"""OpenAI-compatible assistant configuration and privacy-limited model gateway."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from pydantic import BaseModel, Field


class AssistantPlan(BaseModel):
    intent: str = Field(pattern="^(case_result|rule_query|audit_help|lineage|intake_help|dashboard|general)$")
    answer: str = Field(min_length=1, max_length=4000)


def load_local_env(path):
    """Load only project-local process configuration; never persist returned secrets."""
    source = Path(path)
    if not source.is_file():
        return
    for raw in source.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.fullmatch(r"CLAIMGUARD_[A-Z0-9_]+", key) and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


class OpenAICompatibleGateway:
    def __init__(self, base_url=None, api_key=None, model=None, timeout=60):
        self.base_url = (base_url or os.getenv("CLAIMGUARD_LLM_BASE_URL", "")).rstrip("/")
        self.api_key = api_key or os.getenv("CLAIMGUARD_LLM_API_KEY", "")
        self.model = model or os.getenv("CLAIMGUARD_LLM_MODEL", "")
        self.timeout = timeout

    @property
    def configured(self):
        return bool(self.base_url and self.api_key and self.model)

    def public_config(self):
        return {"provider": "openai_compatible", "configured": self.configured,
                "model": self.model or None, "base_url_configured": bool(self.base_url),
                "api_key_configured": bool(self.api_key), "api_key": None}

    def plan(self, message, context):
        if not self.configured:
            raise RuntimeError("大模型未配置，请先设置 CLAIMGUARD_LLM_BASE_URL、CLAIMGUARD_LLM_API_KEY 和 CLAIMGUARD_LLM_MODEL")
        system = """你是ClaimGuard核赔平台助手。你只能将用户问题分类，并基于提供的真实记录回答。
禁止计算赔付、编造条款、作出审计决定、生成认证规则或声称已访问未提供的资料。
intent只能是case_result、rule_query、audit_help、lineage、intake_help、dashboard、general。
answer是简短中文答复，必须明确说明查询型工具会提供后续真实数据，不能把猜测写成事实。
只输出一个JSON对象：{"intent":"...","answer":"..."}。"""
        payload = {"model": self.model, "temperature": 0,
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": json.dumps({"question": message, "context": context}, ensure_ascii=False)}],
                   "response_format": {"type": "json_object"}}
        request = urllib.request.Request(
            self.base_url + "/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode())
            content = body["choices"][0]["message"]["content"]
            return AssistantPlan.model_validate_json(content)
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as error:
            # Do not include request headers, payloads or raw provider content in errors.
            raise RuntimeError(f"大模型请求或结构化响应失败：{type(error).__name__}") from error


    def stream_plan(self, message, context):
        """Yield sanitized provider text chunks; credentials and raw frames stay server-side."""
        if not self.configured:
            raise RuntimeError("大模型未配置，请先设置 CLAIMGUARD_LLM_BASE_URL、CLAIMGUARD_LLM_API_KEY 和 CLAIMGUARD_LLM_MODEL")
        system = """你是ClaimGuard核赔平台助手。你只能将用户问题分类，并基于提供的真实记录回答。
禁止计算赔付、编造条款、作出审计决定、生成认证规则或声称已访问未提供的资料。
intent只能是case_result、rule_query、audit_help、lineage、intake_help、dashboard、general。
answer是简短中文答复，必须明确说明查询型工具会提供后续真实数据，不能把猜测写成事实。
只输出一个JSON对象：{"intent":"...","answer":"..."}。"""
        payload = {"model": self.model, "temperature": 0, "stream": True,
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": json.dumps({"question": message, "context": context}, ensure_ascii=False)}]}
        request = urllib.request.Request(
            self.base_url + "/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                for raw in response:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        content = chunk["choices"][0].get("delta", {}).get("content")
                        if content:
                            yield content
                    except (ValueError, KeyError, IndexError):
                        continue
        except (urllib.error.URLError, TimeoutError) as error:
            raise RuntimeError(f"大模型流式连接失败：{type(error).__name__}") from error


def privacy_context(run):
    if not run:
        return {"has_current_case": False}
    return {"has_current_case": True, "case_id": run["case_id"],
            "status": run["status"], "release": run["release_id"],
            "human_review_required": run["dossier"]["human_review_required"]}
