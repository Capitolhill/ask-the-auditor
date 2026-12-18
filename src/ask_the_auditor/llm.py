"""A small provider-neutral interface to a chat model with tools.

The agent only ever calls `chat(...)`. Two providers implement it:
  - OllamaChat:    a local open model. Used for every run reported in the README.
  - AnthropicChat: Claude through the Anthropic API. Written and unit-tested
                   against hand-built fake responses, never run live (to keep cost at zero; see README).

Messages use one neutral format:
  {"role": "user" | "assistant", "content": str, "tool_calls": [ToolCall]?}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
Tools are given as {"name", "description", "parameters": <JSON schema>}.
"""

import json
import time
import uuid
from dataclasses import dataclass, field

from ask_the_auditor.ollama_api import ModelUnavailable, post


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


class OllamaChat:
    def __init__(self, model: str, temperature: float = 0.0):
        self.model = model
        self.temperature = temperature  # 0 = as repeatable as the model allows

    def chat(self, system: str, messages: list[dict], tools: list[dict] | None = None,
             json_schema: dict | None = None) -> Reply:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}] + [self._to_ollama(m) for m in messages],
            "stream": False,
            "think": False,  # skip hidden reasoning: much faster on a laptop
            "options": {"temperature": self.temperature, "num_ctx": 16384},
        }
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        if json_schema:
            body["format"] = json_schema  # Ollama constrains decoding to this schema
        started = time.time()
        data = post("/api/chat", body)
        message = data["message"]
        calls = [
            ToolCall(id=uuid.uuid4().hex[:8], name=c["function"]["name"],
                     arguments=c["function"].get("arguments") or {})
            for c in message.get("tool_calls") or []
        ]
        return Reply(text=message.get("content", ""), tool_calls=calls,
                     input_tokens=data.get("prompt_eval_count", 0),
                     output_tokens=data.get("eval_count", 0),
                     seconds=time.time() - started)

    @staticmethod
    def _to_ollama(m: dict) -> dict:
        if m["role"] == "tool":
            return {"role": "tool", "tool_name": m["name"], "content": m["content"]}
        out = {"role": m["role"], "content": m["content"]}
        if m.get("tool_calls"):
            out["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}}
                                 for c in m["tool_calls"]]
        return out


class AnthropicChat:
    """Claude through the Messages API. The SDK already retries 429/5xx with backoff;
    we add a clear error when the API cannot be reached."""

    def __init__(self, model: str = "claude-haiku-5-5", client=None, max_tokens: int = 2048):
        import anthropic
        self.anthropic = anthropic
        self.client = client or anthropic.Anthropic(max_retries=4, timeout=120)
        self.model = model
        self.max_tokens = max_tokens

    def chat(self, system: str, messages: list[dict], tools: list[dict] | None = None,
             json_schema: dict | None = None) -> Reply:
        kwargs = {"model": self.model, "max_tokens": self.max_tokens, "system": system,
                  "messages": self._to_anthropic(messages)}
        if tools:
            kwargs["tools"] = [{"name": t["name"], "description": t["description"],
                                "input_schema": t["parameters"]} for t in tools]
        if json_schema:
            kwargs["output_config"] = {"format": {"type": "json_schema", "schema": json_schema}}
        started = time.time()
        try:
            response = self.client.messages.create(**kwargs)
        except (self.anthropic.APIConnectionError, self.anthropic.InternalServerError,
                self.anthropic.RateLimitError) as error:
            raise ModelUnavailable(f"The Anthropic API is unavailable: {error}") from error
        text = "".join(b.text for b in response.content if b.type == "text")
        calls = [ToolCall(id=b.id, name=b.name, arguments=b.input)
                 for b in response.content if b.type == "tool_use"]
        return Reply(text=text, tool_calls=calls,
                     input_tokens=response.usage.input_tokens,
                     output_tokens=response.usage.output_tokens,
                     seconds=time.time() - started)

    @staticmethod
    def _to_anthropic(messages: list[dict]) -> list[dict]:
        """Anthropic wants tool results as user turns holding tool_result blocks."""
        out: list[dict] = []
        for m in messages:
            if m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)  # several results go in one turn
                else:
                    out.append({"role": "user", "content": [block]})
            elif m.get("tool_calls"):
                blocks = [{"type": "text", "text": m["content"]}] if m["content"] else []
                blocks += [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                           for c in m["tool_calls"]]
                out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out


def make_model(name: str):
    """'claude-...' names go to Anthropic; anything else is an Ollama model tag."""
    return AnthropicChat(name) if name.startswith("claude-") else OllamaChat(name)


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in ```fences```; strip them before parsing."""
    text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    return json.loads(text)
