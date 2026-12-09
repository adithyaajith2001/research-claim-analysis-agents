from types import SimpleNamespace

import pytest
from google.genai.errors import ClientError

import llm_utils


class ModelGate:
    """Fake client: only `allowed` models answer; others raise 404 like the real API."""

    def __init__(self, allowed):
        self.allowed = set(allowed)
        self.calls = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        if model not in self.allowed:
            raise ClientError(404, {"error": {"code": 404, "message": f"models/{model} is not found", "status": "NOT_FOUND"}})
        return SimpleNamespace(text=f"ok from {model}")


@pytest.fixture(autouse=True)
def fresh_override(monkeypatch):
    monkeypatch.setattr(llm_utils, "_MODEL_OVERRIDE", {})


def test_falls_back_when_model_not_found():
    client = ModelGate({"gemini-2.5-flash-lite"})
    response = llm_utils.call_with_retry(client, "gemini-flash-lite-latest", "hi", {"temperature": 0})
    assert response.text == "ok from gemini-2.5-flash-lite"
    assert client.calls == ["gemini-flash-lite-latest", "gemini-2.5-flash-lite"]


def test_remembers_the_working_model():
    client = ModelGate({"gemini-2.5-flash-lite"})
    llm_utils.call_with_retry(client, "gemini-flash-lite-latest", "a", {})
    client.calls.clear()
    llm_utils.call_with_retry(client, "gemini-flash-lite-latest", "b", {})
    assert client.calls == ["gemini-2.5-flash-lite"]


def test_gives_up_when_no_model_works():
    client = ModelGate(set())
    with pytest.raises(ClientError):
        llm_utils.call_with_retry(client, "gemini-flash-lite-latest", "hi", {})
    assert len(client.calls) == len(llm_utils.FALLBACK_MODELS)


def test_client_uses_v1beta_by_default(monkeypatch):
    monkeypatch.delenv("GEMINI_API_VERSION", raising=False)
    client = llm_utils.make_gemini_client("test-key")
    assert client._api_client._http_options.api_version == "v1beta"


def test_works_with_answer_memory_on(tmp_path, monkeypatch):
    # The deployed server runs with the answer memory on; the other tests turn it off.
    monkeypatch.setenv("LLM_CACHE", "on")
    monkeypatch.setattr(llm_utils, "_CACHE_PATH", str(tmp_path / "cache.jsonl"))
    monkeypatch.setattr(llm_utils, "_CACHE", {})
    monkeypatch.setattr(llm_utils, "_CACHE_LOADED", False)
    client = ModelGate({"gemini-2.5-flash-lite"})
    first = llm_utils.call_with_retry(client, "gemini-flash-lite-latest", "same prompt", {})
    second = llm_utils.call_with_retry(client, "gemini-flash-lite-latest", "same prompt", {})
    assert first.text == second.text == "ok from gemini-2.5-flash-lite"
    assert getattr(second, "from_cache", False)
