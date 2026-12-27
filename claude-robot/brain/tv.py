"""The TVs. "The TV" is the house TV, a Samsung; the projector is a second choice, only when someone names it.

Only the buttons and apps listed here exist. Nothing here knows any film or menu: whoever presses has to look at the TV.
Buying can't be told apart from other presses here. So nobody may press on after an ok without looking, except in NO_SHOP, and the prompts forbid buying.

House TV: the same calls as the HouseTVs project (upnp.js and server.js there). Its server is not used because it
opens ports and imitates devices for Alexa. The TV's address and pairing are read from that project when needed.
Projector: a small remote-control API served by an app of our own on the projector's stick (not published).

If a project moves, put its new place in .stackchan/tv.json in your user folder:
{"house": "<HouseTVs folder>", "projector": "<its folder>/.state.json"}
"""
import asyncio
import base64
import json
import os
import re
import select
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HOUSE = os.path.expanduser("~/Documents/HomeTV jailbrake")
PROJECTOR = os.path.expanduser("~/Documents/projector/.state.json")
ARROWS = ("up", "down", "left", "right", "ok")
MORE = ("rewind", "forward", "stop", "info", "exit")
ACTIONS = ("volume_up", "volume_down", "mute", "play", "pause", "back", "home", "on", "off") + ARROWS + MORE
BUTTONS = ("play", "pause", "back", "home") + ARROWS + MORE  # may be pressed one after another
HOLDS = ("up", "down", "left", "right", "rewind", "forward")  # may be held down
LONGEST = 20  # seconds held in one go
NO_SHOP = ("netflix", "disney+", "tubi")  # these sell no single films, so ok may be pressed there without looking each time
LINKS = {"netflix": r"\d{5,10}", "youtube": r"[\w-]{11}"}  # what a title number looks like
APP_IDS = {  # Samsung's numbers, from HouseTVs
    "netflix": "11101200001", "youtube": "111299001912", "hulu": "3201601007625", "disney+": "3201901017640",
    "prime video": "3201512006785", "hbo max": "3202301029760", "peacock": "3202006020991", "paramount+": "3201710014981",
    "apple tv": "3202106024097", "spotify": "3201606009684", "tubi": "3201504001965", "espn": "3201708014618"}
APPS = tuple(APP_IDS)
TVS = ("house", "projector")
MOST = 5  # presses of one button in one go
ROW = 15  # buttons in one go


class TvError(Exception):
    """The TV refused, or isn't there. The text is fit to say aloud."""


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TvOff(TvError):
    """Nothing answers where the TV was, and no TV with its hardware address says it is here."""


class HouseTv:
    KEYS = {"play": "KEY_PLAY", "pause": "KEY_PAUSE", "back": "KEY_RETURN", "home": "KEY_HOME", "up": "KEY_UP", "down": "KEY_DOWN",
            "left": "KEY_LEFT", "right": "KEY_RIGHT", "ok": "KEY_ENTER", "rewind": "KEY_REWIND", "forward": "KEY_FF",
            "stop": "KEY_STOP", "info": "KEY_INFO", "exit": "KEY_EXIT"}
    SERVICE = "urn:schemas-upnp-org:service:RenderingControl:1"
    apps_port, link_port, scheme = 8001, 8080, "wss"
    gap = 0.3  # seconds between buttons; menus lose faster ones
    pair_wait = 35  # seconds the TV shows its Allow question

    def __init__(self, folder, home):
        self.folder, self._own_token = folder, os.path.join(home, "house-tv-token.json")
        self._moved = None  # its address, if it is no longer the one in the settings
        self.news = lambda text: None  # told how a slow request ended
        self._waking = False
        self._off_at = 0  # when it was last found to be off
        self._talking = None  # set when the last conversation about buttons is over
        self.cut = threading.Event()  # set to stop the buttons that are still to come
        self._no_asking_until = 0  # after a no, don't put the question on the TV again and again

    def _config(self):
        try:
            c = read(os.path.join(self.folder, "config.json"))
            return c | {"tvIp": self._moved} if self._moved else c
        except (OSError, ValueError):
            raise TvError("I can't find the house TV's settings on this PC.") from None

    # ---- is it there? ----

    def _answers(self, ip, wait=1.5):
        try:
            socket.create_connection((ip, self.apps_port), wait).close()
            return True
        except OSError:
            return False

    def _asleep(self, ip):
        """For a while after it is turned off the TV still answers, and says it is in standby."""
        try:
            with urllib.request.urlopen(f"http://{ip}:{self.apps_port}/api/v2/", timeout=2) as r:
                return json.load(r)["device"].get("PowerState", "on") != "on"
        except (OSError, ValueError, KeyError):
            return False

    def turn_on(self):
        try:
            self.reach()
            return "The TV is already on."
        except TvOff:
            pass
        self._wake()
        end = time.time() + 12
        while time.time() < end:
            ip = self._config()["tvIp"]
            if self._answers(ip, 1) and not self._asleep(ip):
                return "The TV is on."
            time.sleep(0.5)
        raise TvError("I sent the wake signal, but the TV did not come on.")

    def _search(self, mac, wait=1.5):  # MX: 1 has them answer within 1 s
        """Ask the network which TVs are here, and return the address of the one with this hardware address."""
        ask = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\n"
               "ST: urn:samsung.com:device:RemoteControlReceiver:1\r\n\r\n").encode()
        found, boxes = set(), []
        for own in socket.gethostbyname_ex(socket.gethostname())[2]:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.bind((own, 0))
                s.sendto(ask, ("239.255.255.250", 1900))
                boxes.append(s)
            except OSError:
                s.close()
        end = time.time() + wait
        while boxes and time.time() < end:
            for s in select.select(boxes, [], [], max(0, end - time.time()))[0]:
                try:
                    found.add(s.recvfrom(4000)[1][0])
                except OSError:
                    pass
        for s in boxes:
            s.close()
        for ip in found:
            try:
                with urllib.request.urlopen(f"http://{ip}:{self.apps_port}/api/v2/", timeout=1.5) as r:
                    if json.load(r)["device"].get("wifiMac", "").lower() == mac.lower():
                        return ip
            except (OSError, ValueError, KeyError):
                pass
        return None

    def reach(self):
        """Raise TvOff within about 2 seconds if the TV isn't there, and at once if that was just found out. If it only has a
        new address, use that from now on."""
        c = self._config()
        there = self._answers(c["tvIp"], 0.4)
        if not there and time.time() - self._off_at > 20:
            found = []
            looking = threading.Thread(target=lambda: found.append(self._search(c["tvMac"])), daemon=True)
            if c.get("tvMac"):
                looking.start()  # while the old address gets a longer try
            there = self._answers(c["tvIp"], 1.2)
            if not there and c.get("tvMac"):
                looking.join()
                if found and found[0]:
                    self._moved = found[0]
                    return
        if there and not self._asleep(c["tvIp"]):
            self._off_at = 0
            return
        if time.time() - self._off_at > 20:
            self._off_at = time.time()
        raise TvOff("The house TV is off." if there else
                    "The house TV is off, or not on the network. Tell them so now; checking again or looking at it won't say more.")

    def _wake(self):
        """The same wake signal HouseTVs uses. The TV doesn't confirm it."""
        self._off_at = 0
        c = self._config()
        packet = b"\xff" * 6 + bytes.fromhex(re.sub("[:-]", "", c["tvMac"])) * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for _ in range(3):
                s.sendto(packet, (c.get("broadcastIp", "255.255.255.255"), 9))

    wake_wait = 40  # seconds a TV may need to start

    def _wake_and_open(self, app):
        try:
            self._wake()
            end = time.time() + self.wake_wait
            while time.time() < end:
                time.sleep(1)
                if self._answers(self._config()["tvIp"], 1) and not self._asleep(self._config()["tvIp"]):
                    time.sleep(self.wake_wait / 10)  # its apps start a little later than its network
                    self._open(app)
                    return self.news(f"The TV woke up and was asked to open {app}.")
            self.news(f"The TV did not wake up, so {app} is not on. Someone has to turn it on with its remote.")
        except Exception as e:
            self.news(f"{app} is not on: {e if isinstance(e, TvError) else 'the TV could not be woken'}")
        finally:
            self._waking = False

    # ---- volume and mute: the TV says what it did, so these can be trusted ----

    def _sound(self, action, inner=""):
        c = self._config()
        body = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:{action} xmlns:u="{self.SERVICE}"><InstanceID>0</InstanceID><Channel>Master</Channel>{inner}'
                f'</u:{action}></s:Body></s:Envelope>')
        request = urllib.request.Request(
            f"http://{c['tvIp']}:{c.get('upnpPort', 9197)}{c.get('renderControlUrl', '/upnp/control/RenderingControl1')}",
            body.encode(), {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{self.SERVICE}#{action}"'})
        try:
            with urllib.request.urlopen(request, timeout=4) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise TvError(f"The TV refused the volume request ({e.code}).") from None
        except OSError:
            raise TvError("The house TV isn't answering. It is probably off.") from None

    def _number(self, what):
        found = re.search(rf"<Current{what}>(\d+)</Current{what}>", self._sound(f"Get{what}"))
        if not found:
            raise TvError(f"The TV didn't say its {what.lower()}.")
        return int(found[1])

    def _set(self, what, value):
        self._sound(f"Set{what}", f"<Desired{what}>{value}</Desired{what}>")
        if self._number(what) != value:
            raise TvError(f"The TV did not change its {what.lower()}. Its sound may go to another speaker.")

    def press(self, action, times):
        if action == "on":
            return self.turn_on()
        self.reach()
        if action == "off":  # the button is a toggle, but reach() has just seen that it is on
            self._send_keys(["KEY_POWER"])
            return "Sent the off button."
        if action in ("volume_up", "volume_down"):
            step = times if action == "volume_up" else -times
            volume = max(0, min(100, self._number("Volume") + step))
            self._set("Volume", volume)
            return f"The volume is now {volume}."
        if action == "mute":
            mute = 1 - self._number("Mute")
            self._set("Mute", mute)
            return "The TV is muted." if mute else "The TV's sound is back on."
        self._send_keys([self.KEYS[action]] * times)
        return f"Sent {action.replace('_', ' ')}. The TV doesn't confirm buttons."

    def press_row(self, buttons):
        self.reach()
        leaves = {"home", "back", "exit"} & set(buttons)
        if "ok" in buttons[:-1] and (leaves or not self._no_shop()):
            raise TvError("Outside " + ", ".join(NO_SHOP) + ", or with home, back or exit in the row, ok may only be the last button, so that you see what it did.")
        self._send_keys([self.KEYS[b] for b in buttons])

    def spell(self, buttons):
        self.reach()
        if not self._no_shop():
            raise TvError("Only in " + ", ".join(NO_SHOP) + ". Elsewhere press one letter at a time.")
        self._send_keys([self.KEYS[b] for b in buttons])

    def _no_shop(self):
        return any(self._in_front(app) for app in NO_SHOP)

    def type(self, text):
        self.reach()
        self._send_keys([("type", text)])

    def hold(self, button, seconds):
        self.reach()
        self._send_keys([("hold", self.KEYS[button], seconds)])

    def link(self, app, number, start=0):
        """Ask an app to open one title. It may stop at a profile or an error, so somebody has to look."""
        self.reach()
        if app == "netflix":  # it ignores a link while it is in front, so leave it first; seen on the real TV
            if self._in_front(app):
                self._send_keys(["KEY_HOME"])
                if self.cut.wait(self.gap * 7):
                    return
            return self._send_keys([("link", app, f"m=http://api.netflix.com/catalog/titles/movies/{number}&source_type=4")])
        if self.cut.is_set():
            return
        request = urllib.request.Request(f"http://{self._config()['tvIp']}:{self.link_port}/ws/apps/YouTube",
                                         (f"v={number}" + (f"&t={start}" if start else "")).encode(), {"Content-Type": "text/plain;charset=utf-8"})
        try:
            urllib.request.urlopen(request, timeout=6).close()
        except OSError:
            raise TvError(f"The TV did not take a link for {app}.") from None

    # ---- buttons ----

    def _token(self):
        for path in (self._own_token, os.path.join(self.folder, "token.json")):
            try:
                if token := read(path).get("token"):
                    return token
            except (OSError, ValueError):
                pass
        return None

    def _send_keys(self, keys):
        token = self._token()
        if not token:
            raise TvError("This PC isn't paired with the house TV.")
        left = self._no_asking_until - time.time()
        if left > 0:
            raise TvError("The house TV hasn't allowed this PC yet. I can ask it again in "
                          + (f"{left / 60:.0f} minutes." if left > 90 else "about a minute."))
        done, given_up, result = threading.Event(), threading.Event(), []

        def run():
            try:
                asyncio.run(self._talk(self._config(), token, keys, given_up))
            except Exception as e:
                result.append(e if isinstance(e, TvError) else TvError("The house TV isn't answering. It is probably off."))
            done.set()
        self._talking = done
        threading.Thread(target=run, daemon=True).start()  # goes on waiting for Allow after this returns
        if not done.wait(6 + self.gap * len(keys) + sum(k[2] for k in keys if k[0] == "hold")):
            given_up.set()
            self._no_asking_until = time.time() + self.pair_wait
            raise TvError("The TV is not letting me in yet. If it shows an Allow question, someone has to press Allow "
                          "with its remote. Then ask me again.")
        if result:
            raise result[0]

    def wait_for_allow(self):
        """If the TV is still showing its Allow question, wait for the answer. True if this PC is now allowed."""
        if not self._talking or self._talking.is_set():
            return False
        return self._talking.wait(self.pair_wait + 5) and self._no_asking_until == 0

    async def _talk(self, c, token, keys, given_up):
        import aiohttp
        name = urllib.parse.quote(base64.b64encode(c["clientName"].encode()).decode(), safe="")
        url = (f"{self.scheme}://{c['tvIp']}:{c.get('tvPort', 8002)}/api/v2/channels/samsung.remote.control"
               f"?name={name}&token={urllib.parse.quote(token)}")
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=4)) as session:
            # ssl=False: the TV signs its own certificate, so there is nothing to check it against
            async with session.ws_connect(url, ssl=False, timeout=aiohttp.ClientWSTimeout(ws_close=1)) as ws:
                while True:
                    message = await ws.receive_json(timeout=self.pair_wait)
                    event = message.get("event")
                    if event == "ms.channel.connect":
                        break
                    if event == "ms.channel.timeOut":
                        self._no_asking_until = time.time() + 30
                        raise TvError("Nobody answered the Allow question on the TV. Ask me again when someone has its remote.")
                    if event == "ms.channel.unauthorized":
                        self._no_asking_until = time.time() + 600
                        raise TvError("The house TV said no to this PC. Its settings list allowed devices.")
                new = str((message.get("data") or {}).get("token") or token)
                if new != token:
                    with open(self._own_token, "w", encoding="utf-8") as f:
                        json.dump({"token": new}, f)
                self._no_asking_until = 0
                if given_up.is_set():
                    return  # allowed too late for this press
                for key in keys:
                    if self.cut.is_set():
                        return
                    if key[0] == "hold":
                        await self._hold(ws, *key[1:])
                        continue
                    await ws.send_json(self._message(key))
                    await asyncio.sleep(self.gap if len(keys) > 1 else 0.15)

    async def _hold(self, ws, key, seconds):
        def message(what):
            return {"method": "ms.remote.control", "params": {
                "Cmd": what, "DataOfCmd": key, "Option": "false", "TypeOfRemote": "SendRemoteKey"}}
        end = time.monotonic() + seconds
        await ws.send_json(message("Press"))
        try:
            while time.monotonic() < end and not self.cut.is_set():
                await asyncio.sleep(0.03)
        finally:  # whatever happens, never leave it held
            await ws.send_json(message("Release"))
            await asyncio.sleep(0.15)

    @staticmethod
    def _message(key):
        """A button name, ("type", text) or ("link", app, link)."""
        if key[0] == "link":
            return {"method": "ms.channel.emit", "params": {"event": "ed.apps.launch", "to": "host", "data": {
                "appId": APP_IDS[key[1]], "action_type": "DEEP_LINK", "metaTag": key[2]}}}
        if key[0] == "type":
            return {"method": "ms.remote.control", "params": {
                "Cmd": base64.b64encode(key[1].encode()).decode(), "DataOfCmd": "base64", "TypeOfRemote": "SendInputString"}}
        return {"method": "ms.remote.control", "params": {
            "Cmd": "Click", "DataOfCmd": key, "Option": "false", "TypeOfRemote": "SendRemoteKey"}}

    # ---- apps and status ----

    def _in_front(self, app):
        return bool((self._about(app) or {}).get("visible"))

    def _about(self, app):
        """What the TV says about an app, or None if it isn't installed."""
        try:
            about = json.loads(self._rest(f"applications/{APP_IDS[app]}", timeout=2))
            return about if isinstance(about, dict) else None
        except (OSError, ValueError):
            return None

    def _rest(self, path, method="GET", timeout=8):
        request = urllib.request.Request(f"http://{self._config()['tvIp']}:{self.apps_port}/api/v2/{path}", method=method)
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return r.read()

    def open(self, app):
        if self._waking:
            return "The TV is still waking up. You will be told how it went."
        try:
            self.reach()
        except TvOff:
            if not self._config().get("tvMac"):
                raise
            self._waking = True
            threading.Thread(target=self._wake_and_open, args=(app,), daemon=True).start()
            return (f"The TV is off. I sent it a wake signal and will open {app} when it is up. That can take half a minute; "
                    "you will be told how it went. Don't try again.")
        return self._open(app)

    def _open(self, app):
        try:
            self._rest(f"applications/{APP_IDS[app]}", "POST")
        except urllib.error.HTTPError as e:
            raise TvError(f"{app} isn't installed on the house TV." if e.code == 404 else
                          f"The TV refused to open {app} ({e.code}).") from None
        except OSError:
            raise TvError("The house TV isn't answering. It is probably off.") from None
        return f"Asked the TV to open {app}."

    def status(self):
        self.reach()
        found = {}

        def ask(app):
            found[app] = self._about(app)
        asking = [threading.Thread(target=ask, args=(app,), daemon=True) for app in APPS]
        for t in asking:
            t.start()
        for t in asking:
            t.join(2.5)
        installed = [app for app in APPS if found.get(app)]
        front = [app for app in installed if found[app].get("visible")]
        return {"tv": "house", "volume": self._number("Volume"), "muted": bool(self._number("Mute")),
                "app_in_front": front[0] if front else "none of the apps I know",
                "apps_on_it": installed}


class Projector:
    MEDIA = {"play": "play_pause", "pause": "play_pause"}  # one button on this one
    KEYS = ("back", "home")
    OPENS = ("youtube", "netflix", "spotify", "disney+", "prime video")

    def __init__(self, state):
        self._state = state

    def _ask(self, path, body=None):
        try:
            tv = read(self._state)["tv"]
            url, token = tv["url"], tv["token"]
        except (OSError, KeyError, ValueError):
            raise TvError("This PC is not paired with the projector.") from None
        request = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(),
                                         {tv.get("header", "X-Token"): token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=4) as r:
                reply = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise TvError("The projector no longer accepts this PC. It needs pairing again.") from None
            try:
                reply = {"ok": False, **json.load(e)}
            except ValueError:
                reply = {"ok": False, "error": e.code}
        except (OSError, ValueError):
            raise TvError("The projector isn't answering. It is probably off.") from None
        if reply.get("ok") is False:
            raise TvError(f"The projector refused: {reply.get('error', 'no reason given')}")
        return reply

    def press(self, action, times):
        if action in self.MEDIA:  # the same button does both, so look first
            playing = self._ask("/api/now_playing").get("playing")
            if playing is not None and bool(playing) == (action == "play"):
                return "The projector is already playing." if playing else "The projector is already paused."
        for _ in range(times):
            if action in self.KEYS:
                self._ask("/api/key", {"key": action})
            else:
                self._ask("/api/media", {"action": self.MEDIA.get(action, action)})
        return f"Sent {action.replace('_', ' ')} to the projector."

    def open(self, app):
        if app not in self.OPENS:
            raise TvError(f"I can't open {app} on the projector.")
        return f"Opened {self._ask('/api/open', {'name': app}).get('opened', app)} on the projector."

    def status(self):
        screen, playing = self._ask("/api/screen"), self._ask("/api/now_playing")
        return {"tv": "projector", "app": screen.get("app"), **{k: playing.get(k) for k in ("title", "artist", "playing")}}


class Tv:
    """What the rest of the brain uses. Everything goes to the house TV unless the projector is named."""

    def __init__(self, home):
        try:
            places = read(os.path.join(home, "tv.json"))
        except (OSError, ValueError):
            places = {}
        self.house = HouseTv(places.get("house", HOUSE), home)
        self.projector = Projector(places.get("projector", PROJECTOR))

    def _which(self, tv):
        if tv not in TVS:
            raise TvError("I only know the house TV and the projector.")
        return getattr(self, tv)

    def press(self, action, times=1, tv="house"):
        if action not in ACTIONS:
            raise TvError("The TV can't do that from here.")
        if not 1 <= times <= MOST:
            raise TvError(f"1 to {MOST} presses at a time.")
        if action in ("mute", "play", "pause", "home", "on", "off", "ok"):
            times = 1  # twice would undo it
        self.house.cut.clear()
        return self._which(tv).press(action, times)

    def press_row(self, buttons):
        if not 1 <= len(buttons) <= ROW or not set(buttons) <= set(BUTTONS):
            raise TvError(f"1 to {ROW} buttons, each one of: {', '.join(BUTTONS)}.")
        self.house.cut.clear()  # only here, so that a stop during the whole call counts
        self.house.press_row(buttons)

    def type(self, text):
        if not 1 <= len(text) <= 60 or not text.isprintable():
            raise TvError("1 to 60 plain letters.")
        self.house.cut.clear()
        self.house.type(text)

    def spell(self, text, rows, at):
        """Letters on a keyboard that an app draws itself: work out the arrows from its rows, as somebody has seen them."""
        text, rows, at = text.lower(), [r.lower() for r in rows], at.lower()
        where = {c: (x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c != "."}
        if len({len(r) for r in rows}) != 1 or at not in where or not 1 <= len(text) <= 14 or not set(text) <= set(where):
            raise TvError("Give 1 to 14 letters that are all in the rows, rows of equal length with . for other keys, and the highlighted letter.")
        (x, y), buttons = where[at], []
        for c in text:
            nx, ny = where[c]
            buttons += ["down" if ny > y else "up"] * abs(ny - y) + ["right" if nx > x else "left"] * abs(nx - x) + ["ok"]
            x, y = nx, ny
        self.house.cut.clear()
        self.house.spell(buttons)

    def hold(self, button, seconds):
        if button not in HOLDS or not 0.3 <= seconds <= LONGEST:
            raise TvError(f"Hold one of {', '.join(HOLDS)}, for 0.3 to {LONGEST} seconds.")
        self.house.cut.clear()
        self.house.hold(button, seconds)

    def link(self, app, number, start=0):
        if start and (app != "youtube" or not 0 < start < 86400):
            raise TvError("Only YouTube takes a start time.")
        if app not in LINKS or not re.fullmatch(LINKS[app], number):
            raise TvError("That isn't a title number I can use. Netflix has digits only, YouTube 11 letters and digits.")
        self.house.cut.clear()
        self.house.link(app, number, start)

    def open(self, app, tv="house"):
        if app not in APPS:
            raise TvError("That app isn't on the list.")
        self.house.cut.clear()
        return self._which(tv).open(app)

    def status(self, tv="house"):
        return self._which(tv).status()

    def button(self, action):
        """For the remote on the screen: never raises, returns a short note."""
        try:
            return self.open(action) if action in APPS else self.press(action)
        except TvError as e:
            return "The TV is off" if isinstance(e, TvOff) else "TV not answering" if "answering" in str(e) else str(e)
