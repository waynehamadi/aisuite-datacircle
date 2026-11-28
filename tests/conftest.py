"""Stand-ins on 127.0.0.1: Datacircle's API, and a model that speaks OpenAI's Chat Completions (whole and streamed,
which aisuite's openai and ollama providers call) and Anthropic's Messages. The model asks, in one turn, for each of
the four tools and the app's own add_two_numbers (or what a test sets in state.calls; on Anthropic's, one a turn), then,
given their results, answers with the text it read."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from aisuite_datacircle import _api  # noqa: E402

PLAN = {"api": "Employee email", "rank": 1, "provider": "Hunter", "plan": "Starter", "score": 80.1, "perThousand": 4.9,
        "page": "https://datacircle.dev/x", "terms": "long", "aggregators": ["a"]}
CALLS = [{"name": "datacircle_list_apis", "arguments": {"query": "email"}},
         {"name": "datacircle_best_plans", "arguments": {"slug": "email-finder", "limit": 1}},
         {"name": "datacircle_search_plans", "arguments": {"api": "email-finder", "sort": "price", "limit": 2}},
         {"name": "datacircle_provider", "arguments": {"slug": "Bright Data"}},
         {"name": "add_two_numbers", "arguments": {"a": 1, "b": 2}}]


def add_two_numbers(a: int, b: int) -> int:
    """Adds two numbers: the app's own tool, beside Datacircle's.

    Args:
        a: The first number.
        b: The second number.
    """
    return a + b


def results(body):
    """The tool results a model request carries, in both protocols' shapes."""
    found = []
    for message in body.get("messages") or []:
        if message.get("role") == "tool":
            found.append(message.get("content"))
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                inner = block.get("content")
                found.append(inner if isinstance(inner, str) else "".join(part.get("text", "") for part in inner or []))
    return found


class State:
    def __init__(self):
        self.seen, self.busy, self.bodies, self.calls = [], [], [], CALLS

    def results(self):
        """The tool results the last model request carried, each read from its JSON text."""
        return [json.loads(text) for text in results(self.bodies[-1][1])]


def _send(handler, status, body, headers=None):
    data = json.dumps(body).encode()
    handler.send_response(status)
    for key, value in {"Content-Type": "application/json", "Content-Length": str(len(data)), **(headers or {})}.items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(data)


def _final_text(body):
    return "read: " + " | ".join(str(text) for text in results(body))


def _chat(handler, body, state):
    """OpenAI's /v1/chat/completions, whole or streamed."""
    calls = [] if results(body) else state.calls
    if body.get("stream"):
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.end_headers()

        def chunk(delta, finish=None):
            data = {"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": int(time.time()), "model": body["model"],
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            handler.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
        chunk({"role": "assistant", "content": None if calls else ""})
        if calls:
            for index, made in enumerate(calls):
                text = json.dumps(made["arguments"])
                chunk({"tool_calls": [{"index": index, "id": f"call_{index}", "type": "function",
                                       "function": {"name": made["name"], "arguments": text[:7]}}]})
                chunk({"tool_calls": [{"index": index, "function": {"arguments": text[7:]}}]})
            chunk({}, "tool_calls")
        else:
            chunk({"content": _final_text(body)})
            chunk({}, "stop")
        handler.wfile.write(b"data: [DONE]\n\n")
        return
    message = {"role": "assistant", "content": None if calls else _final_text(body)}
    if calls:
        message["tool_calls"] = [{"id": f"call_{index}", "type": "function",
                                  "function": {"name": made["name"], "arguments": json.dumps(made["arguments"])}}
                                 for index, made in enumerate(calls)]
    _send(handler, 200, {"id": "chatcmpl-1", "object": "chat.completion", "created": int(time.time()), "model": body["model"],
                         "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if calls else "stop"}],
                         "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}})


def _anthropic(handler, body, state):
    """Anthropic's /v1/messages, whole: one tool call a turn, as aisuite's anthropic provider keeps only a reply's first."""
    answered = len(results(body))
    calls = state.calls[answered:answered + 1]
    content = ([{"type": "tool_use", "id": f"toolu_{index}", "name": made["name"], "input": made["arguments"]}
                for index, made in enumerate(calls)] if calls else [{"type": "text", "text": _final_text(body)}])
    _send(handler, 200, {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": content,
                         "stop_reason": "tool_use" if calls else "end_turn", "stop_sequence": None,
                         "usage": {"input_tokens": 5, "output_tokens": 5}})


def _handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            path = urlparse(self.path).path
            state.bodies.append((path, body))
            if path.endswith("/chat/completions"):
                _chat(self, body, state)
            elif path.endswith("/messages"):
                _anthropic(self, body, state)
            else:
                _send(self, 404, {"error": f"no {path}"})

        def do_GET(self):
            url = urlparse(self.path)
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            state.seen.append((url.path, query, self.headers.get("User-Agent")))
            headers = {}
            if url.path == "/v1/plans" and query.get("query") == "busy" and not state.busy:
                state.busy.append(1)
                status, body, headers = 429, {"error": "slow down"}, {"Retry-After": "1"}
            elif url.path == "/v1/plans" and query.get("query") == "always-busy":
                status, body, headers = 429, {"error": "slow down"}, {"Retry-After": "1"}
            elif url.path == "/v1/apis":
                status, body = 200, [{"api": "Employee email", "slug": "email-finder", "plans": 9, "providers": 3, "extra": 1},
                                     {"api": "Employee profile", "slug": "linkedin-profile", "plans": 4, "providers": 2}]
            elif url.path == "/v1/apis/email-finder/best":
                status, body = 200, {"api": "Employee email", "slug": "email-finder", "total": 1, "plans": [PLAN]}
            elif url.path.startswith("/v1/apis/"):
                status, body = 404, {"error": "no API has the slug nope", "slugs": ["email-finder", "linkedin-profile"]}
            elif url.path == "/v1/plans" and query.get("query") == "down":
                status, body = 503, {"error": "down for a minute"}
            elif url.path == "/v1/plans":
                status, body = 200, {"total": 1, "offset": 0, "plans": [PLAN]}
            elif url.path == "/v1/providers/bright-data":
                status, body = 200, {"provider": "Bright Data", "slug": "bright-data",
                                     "apis": [{"api": "Employee email", "slug": "email-finder", "rank": 7, "bestPage": "b",
                                               "plans": [{**PLAN, "rank": 9}, {**PLAN, "rank": 7, "plan": "Pro"}]}]}
            else:
                status, body = 404, {"error": "no provider has the slug nope"}
            _send(self, status, body, headers)
    return Handler


@pytest.fixture()
def stub(monkeypatch):
    state = State()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(state))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state.url = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(_api, "BASE_URL", state.url + "/v1")
    yield state
    server.shutdown()
