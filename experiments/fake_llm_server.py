#!/usr/bin/env python3
# Фейковый OpenAI-совместимый LLM для тестов FIFO. Порт 5646.
# Все /v1/chat/completions -> "а"*50. Поддерживает stream(SSE) и json.
import json, os, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("FAKE_LLM_PORT", 5646))
CONTENT = "а" * 50
DELAY = float(os.environ.get("FAKE_LLM_DELAY", 0))
MODEL = os.environ.get("FAKE_LLM_MODEL", "fake-llm")
LOG = os.environ.get("FAKE_LLM_LOG", "/tmp/fake_llm.log")
USAGE = {"prompt_tokens": 10, "completion_tokens": len(CONTENT), "total_tokens": 10 + len(CONTENT)}

def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass

def mk_chunk(model, delta=None, finish=None, usage=None):
    ch = {"id": "chatcmpl-" + uuid.uuid4().hex[:12], "object": "chat.completion.chunk",
          "created": int(time.time()), "model": model, "choices": []}
    if delta is not None or finish is not None:
        ch["choices"] = [{"index": 0, "delta": delta or {}, "finish_reason": finish}]
    if usage is not None:
        ch["usage"] = usage
    return ch

class H(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _sse(self, obj):
        self.wfile.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n"); self.wfile.flush()
    def do_GET(self):
        p = self.path.split("?")[0].rstrip("/")
        if p == "/v1/models":
            return self._json(200, {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "fake"}]})
        if p == "/health":
            return self._json(200, {"ok": True, "model": MODEL, "delay": DELAY})
        return self._json(404, {"error": {"message": "not found", "path": self.path}})
    def do_POST(self):
        p = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8", "replace"))
        except Exception:
            body = {}
        if p.rstrip("/") != "/v1/chat/completions":
            return self._json(404, {"error": {"message": "not found", "path": p}})
        model = body.get("model") or MODEL
        stream = bool(body.get("stream", True))
        inc_usage = bool((body.get("stream_options") or {}).get("include_usage"))
        um = ""
        for m in reversed(body.get("messages") or []):
            if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
                um = m["content"][:30]; break
        log(f"POST /v1/chat/completions model={model} stream={stream} msgs={len(body.get('messages') or [])} user={um!r} delay={DELAY}")
        if DELAY:
            time.sleep(DELAY)
        if not stream:
            return self._json(200, {"id": "chatcmpl-" + uuid.uuid4().hex[:12], "object": "chat.completion",
                                    "created": int(time.time()), "model": model,
                                    "choices": [{"index": 0, "message": {"role": "assistant", "content": CONTENT},
                                                  "finish_reason": "stop"}], "usage": USAGE})
        self.send_response(200); self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache"); self.send_header("Connection", "keep-alive"); self.end_headers()
        self._sse(mk_chunk(model, {"role": "assistant", "content": ""}))
        for i in range(0, len(CONTENT), 10):
            self._sse(mk_chunk(model, {"content": CONTENT[i:i+10]}))
        self._sse(mk_chunk(model, {}, finish="stop"))
        if inc_usage:
            self._sse(mk_chunk(model, usage=USAGE))
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush(); log("  -> stream done")
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    log(f"FAKE LLM start http://127.0.0.1:{PORT} content={CONTENT!r} delay={DELAY}s model={MODEL}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
