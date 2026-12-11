"""A local stand-in for the Claude Messages API, for tests and offline demos.

It answers POST /v1/messages in the API's response shape (and GET /v1/models/{id}, the free
key check), records every request it receives, and sends the CORS headers a browser needs.
A `responder` function decides each reply; the default one answers the evaluation questions with
their reference SQL. Add "(test the fix)" to a question to see one failed query get corrected.

    uv run python -m text_to_sql.mock_api --port 8787
    # then point the SDK at it: Anthropic(base_url="http://127.0.0.1:8787", api_key="test")
"""

from __future__ import annotations

import argparse
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

Responder = Callable[[dict], dict]


def message(text: str, stop_reason: str = "end_turn", **usage) -> dict:
    """A Messages API response with one text block."""
    return {
        "id": "msg_local_stand_in",
        "type": "message",
        "role": "assistant",
        "model": "stand-in",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage.get("input_tokens", 40),
            "output_tokens": usage.get("output_tokens", 120),
            "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0),
            "cache_read_input_tokens": usage.get("cache_read_input_tokens", 3000),
        },
    }


def draft(sql: str, title: str = "Result", assumptions: str = "", answerable: bool = True) -> dict:
    payload = {"answerable": answerable, "sql": sql, "title": title, "assumptions": assumptions}
    return message(json.dumps(payload))


def last_user_text(request: dict) -> str:
    content = request["messages"][-1]["content"]
    if isinstance(content, str):
        return content
    return "".join(block.get("text", "") for block in content if isinstance(block, dict))


def reference_responder(request: dict) -> dict:
    """Answer known evaluation questions with their reference SQL; explain requests with text."""
    from text_to_sql.questions import load_questions

    if "output_config" not in request or "format" not in request["output_config"]:
        return message("This is the local stand-in, so there is no real explanation here.")
    question = request["messages"][0]["content"]
    if "(test the fix)" in question and len(request["messages"]) == 1:
        return draft("SELECT revenue FROM fact_orders", title="Orders")  # no such column
    for q in load_questions():
        if q.question == question:
            if not q.answerable:
                return draft("", answerable=False, assumptions="The data has no such figures.")
            note = "Reference SQL from the evaluation set (local stand-in, not a model answer)."
            return draft(q.sql, title=q.question, assumptions=note)
    if "could not run that query" in last_user_text(request):
        return draft("SELECT COUNT(*) AS orders FROM fact_orders", title="Orders")
    return draft(
        "", answerable=False, assumptions="The local stand-in only knows the example questions."
    )


class MockAPI:
    """Run the stand-in on a background thread; use as a context manager in tests."""

    def __init__(self, responder: Responder = reference_responder, port: int = 0):
        self.responder = responder
        self.requests: list[dict] = []
        self.headers: list[dict] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def _cors(self):
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

            def do_OPTIONS(self):  # browser preflight
                self.send_response(204)
                self._cors()
                self.end_headers()

            def do_GET(self):  # GET /v1/models/{id}: the free check that a key works
                if not self.path.startswith("/v1/models/"):
                    self.send_response(404)
                    self.end_headers()
                    return
                api.headers.append({k.lower(): v for k, v in self.headers.items()})
                model_id = self.path.rsplit("/", 1)[-1].split("?")[0]
                reply = {"type": "model", "id": model_id, "display_name": model_id,
                         "created_at": "2026-01-01T00:00:00Z"}  # fmt: skip
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors()
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                api.requests.append(body)
                api.headers.append({k.lower(): v for k, v in self.headers.items()})
                reply = json.dumps(api.responder(body)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("request-id", "req_local_stand_in")
                self._cors()
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):  # keep test output clean
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self) -> MockAPI:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Local stand-in for the Claude Messages API")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    api = MockAPI(port=args.port)
    print(f"stand-in API at {api.url} (answers the evaluation questions with reference SQL)")
    api.server.serve_forever()


if __name__ == "__main__":
    main()
