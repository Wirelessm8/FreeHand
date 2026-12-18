#!/usr/bin/env python3
# PoC: логин-окно вместо токена в URL (порт 8124, НЕ 8123).
import hmac, secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

PORT = 8124
TOKEN = secrets.token_urlsafe(24)      # внутренний секрет, наружу не отдаём
PASSWORD = "demo123"                   # в форке — хэш из файла
COOKIE = "fh_demo_token"

def host_ok(h): return h in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

LOGIN = ("""<!doctype html><html><head><meta charset=utf-8><title>Вход</title></head>
<body><h2>Freehand — вход</h2><p>Пароль PoC: demo123</p>
<form method=post action=/login><input type=password name=password autofocus>
<button type=submit>Войти</button></form></body></html>""").encode("utf-8")

APP = "<h1>Приложение</h1><p>Доступ открыт.</p>".encode("utf-8")

class H(BaseHTTPRequestHandler):
    def send(self, code, body=b"", ct="text/html; charset=utf-8", extra=None, loc=None):
        self.send_response(code); self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        if loc: self.send_header("Location", loc)
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def cookie(self):
        for p in (self.headers.get("Cookie") or "").split(";"):
            n, _, v = p.strip().partition("=")
            if n == COOKIE: return v
        return ""
    def do_GET(self):
        if not host_ok(self.headers.get("Host", "")): return self.send(403, b"bad host", "text/plain")
        if self.path == "/login": return self.send(200, LOGIN)
        if hmac.compare_digest(self.cookie(), TOKEN): return self.send(200, APP)
        return self.send(303, b"", loc="/login")            # вместо 403 — окно входа
    def do_POST(self):
        if not host_ok(self.headers.get("Host", "")): return self.send(403, b"bad host", "text/plain")
        if self.path == "/login":
            n = int(self.headers.get("Content-Length") or 0)
            pw = parse_qs(self.rfile.read(n).decode("utf-8")).get("password", [""])[0]
            if hmac.compare_digest(pw, PASSWORD):
                return self.send(303, b"", extra={"Set-Cookie": f"{COOKIE}={TOKEN}; HttpOnly; SameSite=Strict; Path=/"}, loc="/")
            return self.send(401, "<p>Неверный пароль.</p><a href=/login>назад</a>".encode("utf-8"))
        return self.send(404, b"not found", "text/plain")
    def log_message(self, *a): pass

if __name__ == "__main__":
    print(f"PoC на http://127.0.0.1:{PORT}/ (порт {PORT}, не 8123)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
