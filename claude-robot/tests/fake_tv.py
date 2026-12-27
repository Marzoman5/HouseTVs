"""Stand-ins for the two TVs. They record what they were asked and answer the way the real ones are documented to."""
import asyncio
import base64
import json
import os
import re
import threading

from aiohttp import WSMsgType, web

PROJECTOR_TOKEN, HOUSE_TOKEN = "t" * 64, "12345678"


class FakeTvs:
    def __init__(self, home):
        self.home, self.volume, self.mute = home, 12, 0
        self.asked, self.projector_asked = [], []  # what each TV did
        self.deaf = False       # takes volume requests but doesn't act on them
        self.allow = "yes"      # what the TV says to a PC with the wrong token: yes, no, or wait
        self.prompts = 0
        self._loop, ready = asyncio.new_event_loop(), threading.Event()

        def run():
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._start())
            ready.set()
            self._loop.run_forever()
        threading.Thread(target=run, daemon=True).start()
        assert ready.wait(5)
        self.pair()
        self.playing = True     # on the projector

    async def _start(self):
        app = web.Application()
        app.router.add_post("/upnp/control/RenderingControl1", self._sound)
        app.router.add_post("/api/v2/applications/{id}", self._app)
        app.router.add_get("/api/v2/applications/{id}", self._front)
        app.router.add_post("/ws/apps/{name}", self._link)
        app.router.add_get("/api/v2/channels/samsung.remote.control", self._keys)
        app.router.add_route("*", "/api/{what}", self._projector)
        self._runner = web.AppRunner(app, shutdown_timeout=0.2)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]

    def pair(self, house=HOUSE_TOKEN, projector=PROJECTOR_TOKEN):
        def write(name, value):
            with open(os.path.join(self.home, name), "w") as f:
                json.dump(value, f)
        write("config.json", {"tvIp": "127.0.0.1", "tvPort": self.port, "upnpPort": self.port, "clientName": "Test"})
        write("token.json", {"token": house})
        write("state.json", {"tv": {"url": f"http://127.0.0.1:{self.port}", "token": projector}})
        write("tv.json", {"house": self.home, "projector": os.path.join(self.home, "state.json")})

    def aim(self, tv):
        """The real house TV has fixed ports and encryption; the stand-in has one plain port."""
        tv.house.apps_port = tv.house.link_port = self.port
        tv.house.scheme, tv.house.gap = "ws", 0.01
        return tv

    async def _sound(self, request):
        body = await request.text()
        action = re.search(r"<u:(\w+)", body)[1]
        value = re.search(r"<Desired\w+>(\d+)<", body)
        if value and not self.deaf:
            name = action[3:].lower()
            setattr(self, name, int(value[1]))
            self.asked.append(f"{name}={value[1]}")
        answer = f"<Current{action[3:]}>{getattr(self, action[3:].lower())}</Current{action[3:]}>" if action[0] == "G" else ""
        return web.Response(text=f"<s:Envelope><s:Body><u:{action}Response>{answer}</u:{action}Response></s:Body></s:Envelope>")

    async def _app(self, request):
        if request.match_info["id"] == "3201708014618":  # ESPN isn't installed here
            return web.json_response({"code": 404}, status=404)
        self.asked.append("app " + request.match_info["id"])
        return web.json_response(True)

    async def _front(self, request):
        return web.json_response({"visible": request.match_info["id"] == "11101200001"})

    async def _link(self, request):
        self.asked.append(f"link {request.match_info['name']} {await request.text()}")
        return web.Response(status=201)

    async def _keys(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        data = {}
        if request.query.get("token") != HOUSE_TOKEN:
            self.prompts += 1
            while self.allow == "wait":
                await asyncio.sleep(0.05)
            if self.allow in ("no", "nobody"):
                await ws.send_json({"event": "ms.channel." + ("unauthorized" if self.allow == "no" else "timeOut")})
                return ws
            data = {"token": HOUSE_TOKEN}
        await ws.send_json({"event": "ms.channel.connect", "data": data})
        async for m in ws:
            if m.type == WSMsgType.TEXT:
                p = m.json()["params"]
                if p.get("event") == "ed.apps.launch":
                    self.asked.append(f"link {p['data']['appId']} {p['data']['metaTag']}")
                    continue
                self.asked.append("type " + base64.b64decode(p["Cmd"]).decode() if p["TypeOfRemote"] == "SendInputString" else p["DataOfCmd"] if p["Cmd"] == "Click" else f"{p['Cmd']} {p['DataOfCmd']}")
        return ws

    async def _projector(self, request):
        body = await request.json() if request.can_read_body else {}
        if request.headers.get("X-Token") != PROJECTOR_TOKEN:
            return web.json_response({}, status=401)
        what = request.match_info["what"]
        if body.get("name") == "spotify":
            return web.json_response({"ok": False, "error": "no app matches"}, status=409)
        if what in ("screen", "now_playing"):
            return web.json_response({"ok": True, "app": "YouTube", "title": "A film", "artist": None, "playing": self.playing})
        self.projector_asked.append((what, *body.values()))
        return web.json_response({"ok": True, "opened": str(body.get("name")).title()})

    def close(self):
        if self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._runner.cleanup(), self._loop).result(5)
            self._loop.call_soon_threadsafe(self._loop.stop)
