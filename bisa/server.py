"""내 PC 웹 앱 (설치 없이 파이썬 기본 기능만): 오더 입력 → 백그라운드 실행 → 결과 파일 바로 열기/다운로드.
python -m bisa app          → http://127.0.0.1:8765
python -m bisa app --lan    → 같은 와이파이의 폰에서 접속 (주소 끝 ?key=... 비밀번호 필요)"""
import json
import mimetypes
import secrets
import socket
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agents, core, store

JOBS = {}
KEY = secrets.token_urlsafe(8)
PAGE = (store.ROOT / "bisa" / "app.html")


def _run(jid, kind, text):
    JOBS[jid]["status"] = "running"
    try:
        out = {"order": lambda: core.execute(text), "feedback": lambda: core.feedback(text),
               "upgrade": core.upgrade}[kind]()
        JOBS[jid].update(status="done", result=store.redact(out))
    except Exception as e:
        store.error(f"app {kind}", e)
        JOBS[jid].update(status="error", result=store.redact(f"⚠️ {type(e).__name__}: {str(e)[:200]}"))


class H(BaseHTTPRequestHandler):
    lan = False

    def log_message(self, *a):
        pass

    def _ok(self):
        if not self.lan:
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return q.get("key", [""])[0] == KEY or self.headers.get("X-Key") == KEY

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False) if not isinstance(body, str) else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._ok():
            return self._send(403, {"error": "주소 끝의 ?key= 비밀번호가 필요해요"})
        u = urllib.parse.urlparse(self.path)
        if u.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/state":
            return self._send(200, {"jobs": sorted(JOBS.values(), key=lambda j: j["id"], reverse=True)[:20],
                                    "history": list(reversed(store.read_jsonl("jobs.jsonl")[-20:])),
                                    "team": [{"name": n, "title": s.get("title", ""), "keywords": s.get("keywords") or []}
                                             for n, s in agents.all_agents().items()],
                                    "abilities": [{"key": k, "name": getattr(m, "NAME", k), "desc": getattr(m, "DESC", "")}
                                                  for k, m in core.registry().items()]})
        if u.path.startswith("/files/"):
            rel = urllib.parse.unquote(u.path[len("/files/"):])
            f = (store.ROOT / rel).resolve()
            if not (f.is_file() and (store.OUTPUT.resolve() in f.parents or store.REPORTS.resolve() in f.parents)):
                return self._send(404, {"error": "없음"})
            return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self._send(404, {"error": "없음"})

    def do_POST(self):
        if not self._ok():
            return self._send(403, {"error": "비밀번호 필요"})
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
        u = urllib.parse.urlparse(self.path).path
        if u == "/api/agent":
            return self._send(200, {"result": core.add_agent(d.get("name", ""), d.get("role", ""),
                                                             [k for k in d.get("keywords", "").split() if k])})
        kind = {"/api/order": "order", "/api/feedback": "feedback", "/api/upgrade": "upgrade"}.get(u)
        if not kind:
            return self._send(404, {"error": "없음"})
        text = (d.get("text") or "").strip()[:1000]
        if kind != "upgrade" and not text:
            return self._send(400, {"error": "내용을 적어 주세요"})
        jid = f"{store.now():%H%M%S}-{len(JOBS) + 1}"
        JOBS[jid] = {"id": jid, "kind": kind, "text": text, "status": "queued", "result": ""}
        threading.Thread(target=_run, args=(jid, kind, text), daemon=True).start()
        self._send(200, {"id": jid})


def serve(lan=False, port=8765):
    H.lan = lan
    host = "0.0.0.0" if lan else "127.0.0.1"
    srv = ThreadingHTTPServer((host, port), H)
    if lan:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
        except OSError:
            ip = "내-PC-IP"
        url = f"http://{ip}:{port}/?key={KEY}"
        print(f"📱 폰(같은 와이파이)에서 열기: {url}\n   이 주소는 비밀번호가 들어 있으니 남에게 공유하지 마세요. 끄기: Ctrl+C", flush=True)
    else:
        url = f"http://127.0.0.1:{port}/"
        print(f"🤵 AI 비서 앱: {url}  (끄기: Ctrl+C)", flush=True)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return "앱 종료"
