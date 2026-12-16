import json
import urllib.error
import urllib.request

import pytest
from pydantic import BaseModel

from claimguard.gateway import ModelGatewayError, OllamaGateway, validate_json


class Example(BaseModel):
    value: int


def test_ollama_structured_json_and_pydantic_validation():
    def handler(request):
        assert request.full_url.endswith("/api/chat")
        payload = json.loads(request.data)
        assert payload["format"]["type"] == "object"
        assert payload["options"]["temperature"] == 0
        return {"message": {"content": '{"value": 7}'}}

    gateway = OllamaGateway("http://test-ollama")
    gateway._post = lambda endpoint, payload: handler(type("Request", (), {
        "full_url": "http://test-ollama" + endpoint, "data": json.dumps(payload).encode()
    })())
    value, _ = gateway.extract_json("qwen3:8b", Example.model_json_schema(), "system", "prompt")
    assert validate_json(Example, value).value == 7


def test_ollama_schema_error_is_explicit():
    with pytest.raises(ModelGatewayError, match="Pydantic"):
        validate_json(Example, {"value": "not-an-int"})


def test_ollama_connection_failure_has_actionable_error():
    gateway = OllamaGateway("http://127.0.0.1:1", timeout=0.01)
    with pytest.raises(ModelGatewayError, match="unavailable|Cannot list"):
        gateway.list_models()
