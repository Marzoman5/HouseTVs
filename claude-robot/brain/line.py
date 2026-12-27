"""The direct line: a way for programs on this PC to drive the running brain. brain/tell.py uses it.

It listens on 127.0.0.1 only, under a secret path kept in .stackchan/line.json in your user folder.
"""
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tv import APPS

REQUESTS = ("say", "ask", "show", "list", "picture", "timer", "remote", "clear", "do", "skill", "tv")


class Line:
    def __init__(self, brain):
        self.brain, self._file, self._server = brain, os.path.join(brain.home, "line.json"), None

    def act(self, m):
        if m.get("do") not in REQUESTS:
            return {"ok": False, "error": "unknown request"}
        try:
            return {"ok": True, "result": getattr(self, "_" + m["do"])(m) or "Done."}
        except Exception as e:  # whatever it was, the caller must get an answer
            return {"ok": False, "error": str(e) or type(e).__name__}

    def _say(self, m):
        text = m["text"].strip()
        if not 1 <= len(text) <= 1000:
            raise ValueError("1 to 1000 letters")
        self.brain.do_next(lambda: self.brain.say(text))

    def _ask(self, m):
        self.brain.inbox.put(m["text"][:2000])
        return "Asked."

    def _show(self, m):
        if not 1 <= len(m["text"]) <= 1000:
            raise ValueError("1 to 1000 letters")
        return self.brain.screen.text(m["text"])

    def _list(self, m):
        return self.brain.screen.list(m["items"], m.get("title", ""))

    def _picture(self, m):
        with open(m["path"], "rb") as f:
            return self.brain.screen.picture(f.read())

    def _timer(self, m):
        if not 1 <= m["seconds"] <= 86400:
            raise ValueError("1 second to 24 hours")
        return self.brain.screen.start_timer(m["seconds"], m["label"])

    def _remote(self, m):
        return self.brain.screen.remote()

    def _clear(self, m):
        return self.brain.screen.clear()

    def _do(self, m):
        step = {"cmd": m["cmd"], "args": m["args"]}
        self.brain.tools.check([step])  # the same commands a skill may use
        return json.dumps(self.brain.robot.call(m["cmd"], **m["args"]))

    def _skill(self, m):
        return self.brain.do_next(lambda: self.brain.tools.run_skill(m["name"]))

    def _tv(self, m):
        if m["action"] in APPS:
            return self.brain.tv.open(m["action"], m.get("tv", "house"))
        return self.brain.tv.press(m["action"], m["times"], m.get("tv", "house"))

    # ---- server ----

    def serve(self):
        line, path = self, "/" + secrets.token_urlsafe(24)

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                if self.path != path or size > 20000:
                    return self.send_error(404)
                try:
                    message = json.loads(self.rfile.read(size))
                    reply = line.act(message) if isinstance(message, dict) else line.act({})
                except ValueError:
                    reply = {"ok": False, "error": "not JSON"}
                body = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        with open(self._file, "w", encoding="utf-8") as f:
            json.dump({"url": f"http://127.0.0.1:{self._server.server_port}{path}"}, f)

    def close(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            os.remove(self._file)
