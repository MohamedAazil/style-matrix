"""Provider-agnostic chat with tool use.

Pick the backend with LLM_PROVIDER = mock | anthropic | openai, plus LLM_API_KEY
and LLM_MODEL. The model id only ever comes from LLM_MODEL. Without a key or a
model the mock runs, so every feature still works in demo mode.

Messages use one shape for every provider:

    {"role": "user", "content": "text" or [parts]}
    {"role": "assistant", "content": "text", "tool_calls": [{"id", "name", "arguments"}]}
    {"role": "tool", "tool_call_id": "...", "name": "...", "content": "result text"}

    parts: {"type": "text", "text": ...}
           {"type": "image_url", "url": "https://..."}
           {"type": "image_base64", "media_type": "image/png", "data": "<base64>"}

Tools are {"name", "description", "parameters": <JSON schema>} (dicts or Tool).

The mock answers through handlers that features register per task:

    from app.providers import llm

    def classify_event(request: llm.MockRequest) -> llm.LLMResult:
        return llm.mock_result(text='{"occasion": "work"}')

    llm.register_mock_handler("classify_event", classify_event)
    result = llm.chat(messages, system="...", task="classify_event")
"""
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from app.config import get_settings, llm_configured

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """The provider could not answer: missing SDK, bad key, network or API error."""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict

    def to_dict(self) -> dict:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "arguments": self.arguments}


@dataclass
class LLMResult:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    # "end", "tool_use", "max_tokens", "refusal" or "other"
    stop_reason: str = "end"
    # "mock", "anthropic" or "openai"
    provider: str = "mock"
    # The provider's own content blocks, replayed on the next request of a tool loop
    raw_content: Any = None

    def assistant_message(self) -> dict:
        """This result as a message to append to the conversation."""
        message = {"role": "assistant", "content": self.text, "tool_calls": [call.to_dict() for call in self.tool_calls]}
        if self.raw_content is not None:
            message["provider_content"] = {"provider": self.provider, "content": self.raw_content}
        return message


@dataclass
class MockRequest:
    messages: list[dict]
    tools: list[dict]
    system: str | None
    task: str | None

    def last_user_text(self) -> str:
        for message in reversed(self.messages):
            if message["role"] == "user":
                return content_text(message.get("content"))
        return ""

    def tool_results(self) -> list[dict]:
        """Tool messages since the last user message, oldest first."""
        results = []
        for message in reversed(self.messages):
            if message["role"] == "user":
                break
            if message["role"] == "tool":
                results.append(message)
        return list(reversed(results))

    def tool_names(self) -> set[str]:
        return {tool["name"] for tool in self.tools}


MockHandler = Callable[[MockRequest], "LLMResult | str"]
_mock_handlers: dict[str, MockHandler] = {}


def register_mock_handler(task: str, handler: MockHandler):
    """Deterministic answer for `task` when the mock provider runs."""
    _mock_handlers[task] = handler


def mock_result(text: str = "", tool_calls: list[ToolCall] | None = None) -> LLMResult:
    tool_calls = tool_calls or []
    return LLMResult(text=text, tool_calls=tool_calls, stop_reason="tool_use" if tool_calls else "end", provider="mock")


def tool_call(name: str, arguments: dict | None = None) -> ToolCall:
    """A tool call for mock handlers to return."""
    return ToolCall(id=f"call_{uuid.uuid4().hex[:12]}", name=name, arguments=arguments or {})


def content_text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content if part.get("type") == "text")


def provider_name() -> str:
    """The provider that will actually answer: the configured one, or "mock"."""
    settings = get_settings()
    return settings.llm_provider if llm_configured(settings) else "mock"


def is_live() -> bool:
    return provider_name() != "mock"


def _tool_dicts(tools) -> list[dict]:
    return [tool.to_dict() if isinstance(tool, Tool) else tool for tool in (tools or [])]


def chat(messages: list[dict], tools=None, system: str | None = None, *, task: str | None = None,
         max_tokens: int | None = None, fallback_to_mock: bool = False) -> LLMResult:
    """One model turn. Returns text and any tool calls; running the tools is up to the caller
    (or use run_tool_loop). With fallback_to_mock, a provider error falls back to the mock."""
    tools = _tool_dicts(tools)
    settings = get_settings()
    name = provider_name()
    max_tokens = max_tokens or settings.llm_max_tokens
    try:
        if name == "anthropic":
            return _anthropic_chat(settings, messages, tools, system, max_tokens)
        if name == "openai":
            return _openai_chat(settings, messages, tools, system, max_tokens)
    except LLMError:
        if not fallback_to_mock:
            raise
        logger.exception("LLM provider %s failed, answering with the mock", name)
    return _mock_chat(messages, tools, system, task)


def _mock_chat(messages, tools, system, task) -> LLMResult:
    request = MockRequest(messages=messages, tools=tools, system=system, task=task)
    handler = _mock_handlers.get(task or "")
    if handler is None:
        return mock_result(text=_default_mock_text(request))
    result = handler(request)
    if isinstance(result, str):
        return mock_result(text=result)
    result.provider = "mock"
    if result.tool_calls and result.stop_reason == "end":
        result.stop_reason = "tool_use"
    return result


def _default_mock_text(request: MockRequest) -> str:
    results = request.tool_results()
    if results:
        return "Here is what I found: " + "; ".join(content_text(r.get("content"))[:200] for r in results)
    return "Demo mode: connect an LLM provider (LLM_PROVIDER, LLM_API_KEY, LLM_MODEL) for full answers."


# --- JSON helpers ---------------------------------------------------------

_JSON_PATTERN = re.compile(r"(\{.*\}|\[.*\])", re.DOTALL)


def parse_json(text: str):
    """The first JSON object or array in `text` (fenced or not), or None."""
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        pass
    match = _JSON_PATTERN.search(text)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except ValueError:
        return None


def chat_json(messages: list[dict], system: str | None = None, *, task: str | None = None,
              max_tokens: int | None = None, fallback_to_mock: bool = True):
    """Asks for a JSON answer and parses it. Returns (data or None, LLMResult).
    Say in the system prompt or message which JSON shape you want."""
    result = chat(messages, system=system, task=task, max_tokens=max_tokens, fallback_to_mock=fallback_to_mock)
    return parse_json(result.text), result


# --- Tool loop ------------------------------------------------------------

@dataclass
class ToolLoopResult:
    text: str
    # Messages added during the loop (assistant turns and tool results), in order
    new_messages: list[dict]
    # [{"name", "arguments", "result"}] for every tool that ran
    tool_runs: list[dict]
    provider: str
    stop_reason: str


def run_tool_loop(messages: list[dict], tools, tool_handlers: dict[str, Callable[[dict], Any]],
                  system: str | None = None, *, task: str | None = None, max_steps: int = 6,
                  max_tokens: int | None = None, fallback_to_mock: bool = True) -> ToolLoopResult:
    """Calls the model, runs the tools it asks for, and repeats until it answers in text.

    A tool handler takes the arguments dict and returns anything JSON-serialisable.
    A handler that raises gives the model {"error": "..."} instead of failing the loop.
    """
    conversation = list(messages)
    new_messages: list[dict] = []
    tool_runs: list[dict] = []
    result = LLMResult()
    for _ in range(max_steps):
        result = chat(conversation, tools=tools, system=system, task=task,
                      max_tokens=max_tokens, fallback_to_mock=fallback_to_mock)
        assistant = result.assistant_message()
        conversation.append(assistant)
        new_messages.append(assistant)
        if not result.tool_calls:
            break
        for call in result.tool_calls:
            handler = tool_handlers.get(call.name)
            try:
                if handler is None:
                    raise LLMError(f"Unknown tool {call.name}")
                output = handler(call.arguments)
            except Exception as error:  # the model should hear about any tool failure
                logger.warning("Tool %s failed: %s", call.name, error)
                output = {"error": str(error)}
            tool_runs.append({"name": call.name, "arguments": call.arguments, "result": output})
            message = {
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.name,
                "content": json.dumps(output, default=str),
            }
            conversation.append(message)
            new_messages.append(message)
    return ToolLoopResult(
        text=result.text,
        new_messages=new_messages,
        tool_runs=tool_runs,
        provider=result.provider,
        stop_reason=result.stop_reason,
    )


# --- Anthropic ------------------------------------------------------------

_ANTHROPIC_STOP = {"end_turn": "end", "stop_sequence": "end", "tool_use": "tool_use",
                   "max_tokens": "max_tokens", "refusal": "refusal"}


def _anthropic_parts(content) -> str | list[dict]:
    if isinstance(content, str) or content is None:
        return content or ""
    parts = []
    for part in content:
        if part["type"] == "text":
            parts.append({"type": "text", "text": part["text"]})
        elif part["type"] == "image_url":
            parts.append({"type": "image", "source": {"type": "url", "url": part["url"]}})
        elif part["type"] == "image_base64":
            parts.append({"type": "image", "source": {"type": "base64", "media_type": part["media_type"], "data": part["data"]}})
    return parts


def _to_anthropic_messages(messages: list[dict]) -> list[dict]:
    converted: list[dict] = []
    for message in messages:
        role = message["role"]
        if role == "user":
            converted.append({"role": "user", "content": _anthropic_parts(message.get("content"))})
        elif role == "assistant":
            replay = message.get("provider_content")
            if replay and replay.get("provider") == "anthropic":
                # Replay the exact blocks, which keeps any thinking blocks the API needs back
                converted.append({"role": "assistant", "content": replay["content"]})
                continue
            blocks = []
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message.get("tool_calls") or []:
                blocks.append({"type": "tool_use", "id": call["id"], "name": call["name"], "input": call["arguments"]})
            converted.append({"role": "assistant", "content": blocks or ""})
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": message.get("content") or ""}
            # All results for one assistant turn go back in a single user message
            previous = converted[-1] if converted else None
            if previous and previous["role"] == "user" and isinstance(previous["content"], list) \
                    and previous["content"] and previous["content"][0].get("type") == "tool_result":
                previous["content"].append(block)
            else:
                converted.append({"role": "user", "content": [block]})
    return converted


def _anthropic_chat(settings, messages, tools, system, max_tokens) -> LLMResult:
    try:
        import anthropic
    except ImportError as error:
        raise LLMError("LLM_PROVIDER is anthropic but the anthropic package is not installed") from error

    client_options = {"api_key": settings.llm_api_key}
    if settings.llm_base_url:
        client_options["base_url"] = settings.llm_base_url
    client = anthropic.Anthropic(**client_options)

    request = {
        "model": settings.llm_model,
        "max_tokens": max_tokens,
        "messages": _to_anthropic_messages(messages),
    }
    if system:
        request["system"] = system
    if tools:
        request["tools"] = [
            {"name": tool["name"], "description": tool["description"], "input_schema": tool["parameters"]}
            for tool in tools
        ]
    try:
        response = client.messages.create(**request)
    except anthropic.APIError as error:
        raise LLMError(f"Anthropic request failed: {error}") from error

    text = "".join(block.text for block in response.content if block.type == "text")
    calls = [
        ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {}))
        for block in response.content
        if block.type == "tool_use"
    ]
    return LLMResult(
        text=text,
        tool_calls=calls,
        stop_reason=_ANTHROPIC_STOP.get(response.stop_reason, "other"),
        provider="anthropic",
        raw_content=[block.model_dump(mode="json", exclude_none=True) for block in response.content],
    )


# --- OpenAI ---------------------------------------------------------------

_OPENAI_STOP = {"stop": "end", "tool_calls": "tool_use", "function_call": "tool_use",
                "length": "max_tokens", "content_filter": "refusal"}


def _openai_parts(content) -> str | list[dict]:
    if isinstance(content, str) or content is None:
        return content or ""
    parts = []
    for part in content:
        if part["type"] == "text":
            parts.append({"type": "text", "text": part["text"]})
        elif part["type"] == "image_url":
            parts.append({"type": "image_url", "image_url": {"url": part["url"]}})
        elif part["type"] == "image_base64":
            parts.append({"type": "image_url", "image_url": {"url": f"data:{part['media_type']};base64,{part['data']}"}})
    return parts


def _to_openai_messages(messages: list[dict], system: str | None) -> list[dict]:
    converted: list[dict] = [{"role": "system", "content": system}] if system else []
    for message in messages:
        role = message["role"]
        if role == "user":
            converted.append({"role": "user", "content": _openai_parts(message.get("content"))})
        elif role == "assistant":
            entry = {"role": "assistant", "content": message.get("content") or None}
            calls = message.get("tool_calls") or []
            if calls:
                entry["tool_calls"] = [
                    {"id": call["id"], "type": "function",
                     "function": {"name": call["name"], "arguments": json.dumps(call["arguments"])}}
                    for call in calls
                ]
            converted.append(entry)
        elif role == "tool":
            converted.append({"role": "tool", "tool_call_id": message["tool_call_id"], "content": message.get("content") or ""})
    return converted


def _openai_chat(settings, messages, tools, system, max_tokens) -> LLMResult:
    try:
        import openai
    except ImportError as error:
        raise LLMError("LLM_PROVIDER is openai but the openai package is not installed") from error

    client_options = {"api_key": settings.llm_api_key}
    if settings.llm_base_url:
        client_options["base_url"] = settings.llm_base_url
    client = openai.OpenAI(**client_options)

    request = {
        "model": settings.llm_model,
        "max_completion_tokens": max_tokens,
        "messages": _to_openai_messages(messages, system),
    }
    if tools:
        request["tools"] = [
            {"type": "function", "function": {"name": tool["name"], "description": tool["description"], "parameters": tool["parameters"]}}
            for tool in tools
        ]
    try:
        response = client.chat.completions.create(**request)
    except openai.OpenAIError as error:
        raise LLMError(f"OpenAI request failed: {error}") from error

    choice = response.choices[0]
    calls = []
    for call in choice.message.tool_calls or []:
        try:
            arguments = json.loads(call.function.arguments or "{}")
        except ValueError:
            arguments = {}
        calls.append(ToolCall(id=call.id, name=call.function.name, arguments=arguments))
    return LLMResult(
        text=choice.message.content or "",
        tool_calls=calls,
        stop_reason=_OPENAI_STOP.get(choice.finish_reason, "other"),
        provider="openai",
    )
