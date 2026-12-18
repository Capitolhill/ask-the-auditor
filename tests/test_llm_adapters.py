"""The model adapters, tested without any real model:
- Ollama: a fake HTTP server (respx) that fails, rate-limits, or is down.
- Anthropic: a fake client returning a hand-built response in the API's shape, so the adapter is
  proven to build the right request and read the reply, without spending money."""

from types import SimpleNamespace

import httpx
import pytest
import respx

from ask_the_auditor import ollama_api
from ask_the_auditor.llm import AnthropicChat, OllamaChat, ToolCall

CHAT_URL = f"{ollama_api.OLLAMA_URL}/api/chat"
OK = {"message": {"content": "hi", "tool_calls": [{"function": {"name": "search_reports",
      "arguments": {"query": "ambulance"}}}]}, "prompt_eval_count": 10, "eval_count": 3}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(ollama_api.time, "sleep", lambda s: None)


@respx.mock
def test_ollama_retries_rate_limit_then_succeeds():
    route = respx.post(CHAT_URL).mock(side_effect=[httpx.Response(429), httpx.Response(503), httpx.Response(200, json=OK)])
    reply = OllamaChat("m").chat("sys", [{"role": "user", "content": "q"}])
    assert route.call_count == 3
    assert reply.tool_calls[0].name == "search_reports" and reply.input_tokens == 10


@respx.mock
def test_ollama_gives_up_with_clear_message():
    respx.post(CHAT_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(ollama_api.ModelUnavailable, match="kept failing after 4 attempts"):
        OllamaChat("m").chat("sys", [{"role": "user", "content": "q"}])


@respx.mock
def test_ollama_down_says_how_to_fix():
    respx.post(CHAT_URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ollama_api.ModelUnavailable, match="ollama serve"):
        OllamaChat("m").chat("sys", [{"role": "user", "content": "q"}])


class FakeMessages:
    def __init__(self):
        self.sent = None

    def create(self, **kwargs):
        self.sent = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="Searching."),
                     SimpleNamespace(type="tool_use", id="toolu_1", name="search_reports",
                                     input={"query": "ambulance response"})],
            usage=SimpleNamespace(input_tokens=120, output_tokens=15))


def test_anthropic_adapter_builds_request_and_reads_reply():
    fake = SimpleNamespace(messages=FakeMessages())
    chat = AnthropicChat("claude-haiku-5-5", client=fake)
    history = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [ToolCall("t1", "search_reports", {"query": "a"})]},
        {"role": "tool", "tool_call_id": "t1", "name": "search_reports", "content": "result"},
    ]
    tool = {"name": "search_reports", "description": "d", "parameters": {"type": "object", "properties": {}}}
    reply = chat.chat("sys", history, tools=[tool], json_schema={"type": "object"})

    sent = fake.messages.sent
    assert sent["system"] == "sys"
    assert sent["tools"][0]["input_schema"] == {"type": "object", "properties": {}}
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["messages"][1]["content"][0]["type"] == "tool_use"
    assert sent["messages"][2] == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": "result"}]}
    assert reply.text == "Searching." and reply.tool_calls[0].id == "toolu_1"
    assert (reply.input_tokens, reply.output_tokens) == (120, 15)
