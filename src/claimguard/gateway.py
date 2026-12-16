"""Minimal model gateway: local Ollama now, OpenAI-compatible providers next."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from pydantic import BaseModel, ValidationError


class ModelGatewayError(RuntimeError):
    pass


class OllamaGateway:
    def __init__(self, base_url=None, timeout=180):
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
        self.timeout = timeout

    def _post(self, endpoint, payload):
        request = urllib.request.Request(
            f"{self.base_url}{endpoint}", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise ModelGatewayError(f"Ollama HTTP {error.code}: {error.read().decode('utf-8', errors='replace')[:500]}") from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ModelGatewayError(f"Ollama unavailable or invalid response at {self.base_url}: {error}") from error

    def list_models(self):
        request = urllib.request.Request(f"{self.base_url}/api/tags")
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 10)) as response:
                return json.loads(response.read().decode("utf-8")).get("models", [])
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ModelGatewayError(f"Cannot list Ollama models at {self.base_url}: {error}") from error

    def extract_json(self, model, schema, system, prompt, temperature=0.0):
        options = {"temperature": temperature,
                   "num_ctx": int(os.getenv("OLLAMA_NUM_CTX", "16384"))}
        try:
            try:
                response = self._post("/api/chat", {
                    "model": model, "stream": False,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    "format": schema, "options": options, "think": False,
                })
            except ModelGatewayError as error:
                if "does not support chat" in str(error):
                    raise
                if "think" not in str(error):
                    raise
                response = self._post("/api/chat", {
                    "model": model, "stream": False,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    "format": schema, "options": options,
                })
            content = response.get("message", {}).get("content")
        except ModelGatewayError as error:
            if "does not support chat" not in str(error):
                raise
            # completion-only local models (e.g. tev1:4b) have no chat template
            response = self._post("/api/generate", {
                "model": model, "stream": False,
                "prompt": f"{system}\n\n{prompt}",
                "format": schema, "options": options,
            })
            content = response.get("response")
        if not content:
            raise ModelGatewayError(f"Ollama returned no message content: {response}")
        try:
            return json.loads(content), response
        except json.JSONDecodeError as error:
            raise ModelGatewayError(f"Model returned non-JSON content: {content[:500]}") from error

    def embed(self, model, text):
        response = self._post("/api/embed", {"model": model, "input": text})
        embeddings = response.get("embeddings")
        if not embeddings or not embeddings[0]:
            raise ModelGatewayError(f"Ollama returned no embedding: {response}")
        return embeddings[0], response


def validate_json(model_class: type[BaseModel], value: Any):
    try:
        return model_class.model_validate(value)
    except ValidationError as error:
        raise ModelGatewayError(f"Model JSON failed Pydantic validation: {error}") from error
