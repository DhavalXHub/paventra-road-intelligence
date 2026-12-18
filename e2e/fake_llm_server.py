"""A tiny OpenAI-compatible chat server for demos and tests. It needs no API key and no internet.

    python e2e/fake_llm_server.py 9099      then set LLM_PROVIDER=openai_compatible LLM_BASE_URL=http://127.0.0.1:9099/v1

It does not understand language. It answers a question by quoting the first sentence of SOURCE [S1] with a
citation, drafts work orders as JSON citing [S1], and says INSUFFICIENT when the question asks about
"bitumen". That is enough to exercise the real HTTP provider, citation validation and the UI end to end.
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer


def first_sentence(user: str) -> str:
    m = re.search(r"\[S1\][^\n]*\n(.+?)(?:\n\n|$)", user, re.S)
    text = " ".join((m.group(1) if m else "").split())
    return (re.split(r"(?<=[.!?])\s", text)[0] if text else "")[:300]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        if "bitumen" in user.lower():
            content = "INSUFFICIENT"
        elif "ONE JSON object" in system:
            quote = first_sentence(user)
            content = json.dumps({
                "repair_approach": f"{quote} [S1]", "safety_considerations": None, "materials_equipment": None,
                "open_questions": ["Confirm site conditions before dispatch."],
            })
        else:
            content = f"{first_sentence(user)} [S1]\nSuggestion (not stated in the sources): confirm on site."
        payload = json.dumps({"model": "fake-demo-llm", "choices": [{"message": {"content": content}}],
                              "usage": {"prompt_tokens": len(user) // 4, "completion_tokens": len(content) // 4}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 9099), Handler).serve_forever()
