"""Talk to the robot from Python, over USB or Wi-Fi.

    with Robot.usb("COM10") as robot:
        robot.call("face.emotion", name="happy")
        open("photo.jpg", "wb").write(robot.photo())

Limits are enforced by the robot. See docs/COMMANDS.md.
"""
import asyncio
import base64
import collections
import hashlib
import hmac
import itertools
import json
import os
import queue
import re
import threading
import time
import zlib


SAY_HELLO = "say hello first"  # the robot's words after a restart or 5 s of silence


class RobotError(Exception):
    """The robot refused, or did not answer."""


def encode_frame(message):
    raw = json.dumps(message, separators=(",", ":")).encode()
    return b"\x1e" + raw + b"*%08x\n" % zlib.crc32(raw)


class FrameReader:
    """Splits the USB stream into messages and log text. The rules are in body/frame.h."""

    def __init__(self):
        self._buf = b""
        self.damaged = 0

    def feed(self, data):
        self._buf += data
        messages, log = [], b""
        while self._buf:
            start = self._buf.find(b"\x1e")
            if start < 0:
                log, self._buf = log + self._buf, b""
                break
            log, self._buf = log + self._buf[:start], self._buf[start:]
            end = self._buf.find(b"\n")
            again = self._buf.find(b"\x1e", 1)
            if again > 0 and (end < 0 or again < end):
                self.damaged += 1
                self._buf = self._buf[again:]
                continue
            if end < 0:
                break
            body, self._buf = self._buf[1:end], self._buf[end + 1:]
            try:
                if body[-9:-8] != b"*" or int(body[-8:], 16) != zlib.crc32(body[:-9]):
                    raise ValueError
                messages.append(json.loads(body[:-9]))
            except ValueError:
                self.damaged += 1
        return messages, log


class _Usb:
    def __init__(self, port):
        import serial
        self._s = serial.Serial()
        self._s.port, self._s.baudrate, self._s.timeout = port, 115200, 0.05
        self._s.write_timeout = 2
        self._s.dtr = self._s.rts = False  # these lines can reset the robot
        self._s.open()
        self._reader = FrameReader()

    def reopen(self):
        self._s.close()
        self._s.open()
        self._reader = FrameReader()

    def send(self, message):
        self._s.write(encode_frame(message))

    def receive(self):
        return self._reader.feed(self._s.read(max(1, self._s.in_waiting)))

    def close(self):
        self._s.close()


class _Wifi:
    """The same messages over a WebSocket. The traffic is not encrypted."""

    def __init__(self, host, token):
        self._host, self._token, self._box = host, token, queue.Queue()
        self.times_opened = 0
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()
        self._session = self._ws = None
        try:
            self.reopen()
        except OSError:
            self.close()
            raise

    def _run(self, work, timeout=8):
        import aiohttp
        try:
            return asyncio.run_coroutine_threadsafe(work, self._loop).result(timeout)
        except (aiohttp.ClientError, TimeoutError, TypeError, ValueError) as e:
            raise OSError(f"Wi-Fi: {type(e).__name__}: {e}") from None

    def reopen(self):
        self._run(self._disconnect())
        self._box = queue.Queue()
        self._run(self._connect(self._box))
        self.times_opened += 1

    def drop(self):
        """Give up on this connection, so that receive() raises and a new one is made."""
        self._box.put(None)

    async def _connect(self, box):
        import aiohttp
        self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=5))
        self._ws = await self._session.ws_connect(f"ws://{self._host}/body", max_msg_size=1 << 20)
        nonce = (await self._ws.receive_json(timeout=5))["nonce"]
        await self._ws.send_json({"auth": hmac.new(self._token.encode(), nonce.encode(), hashlib.sha256).hexdigest()})
        if (await self._ws.receive_json(timeout=5)).get("ev") != "auth.ok":
            raise ValueError("the robot did not accept the token")
        self._reader = asyncio.create_task(self._read(self._ws, box))

    @staticmethod
    async def _read(ws, box):
        async for m in ws:
            try:
                box.put(json.loads(m.data))
            except (TypeError, ValueError):
                pass
        box.put(None)

    async def _disconnect(self):
        if self._session:
            await self._session.close()

    def send(self, message):
        self._run(self._ws.send_str(json.dumps(message, separators=(",", ":"))))

    def receive(self):
        try:
            m = self._box.get(timeout=0.05)
        except queue.Empty:
            return [], b""
        if m is None:
            raise OSError("Wi-Fi connection closed")
        return [m], b""

    def close(self):
        try:
            self._run(self._disconnect())
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)


def find_port():
    """The USB port with an Espressif chip on it."""
    from serial.tools import list_ports
    ports = [p.device for p in list_ports.comports() if p.vid == 0x303A]
    if len(ports) != 1:
        raise RobotError("no robot found on USB" if not ports else f"more than one robot: {', '.join(ports)}; use --port")
    return ports[0]


# Asked once more if the connection was lost before the answer came: doing these twice is the same as once.
REPEATABLE = ("face.", "lights.", "head.", "screen.", "camera.", "sensors.", "mic.", "sound.volume", "sound.stop", "sys.status")


class Robot:
    def __init__(self, link, on_event=None, on_log=None, on_back=None):
        """on_back is called after the robot restarted or stopped waiting for us: turn the microphone on again there."""
        self._link, self.on_event, self.on_log, self.on_back = link, on_event, on_log, on_back
        self._ids = itertools.count(1)
        self._waiting, self._blobs = {}, {}
        self._plays_until = 0  # when the robot will run out of sound
        self._send_lock = threading.Lock()
        self._losses = 0  # how many connections were lost
        self._greeted = threading.Event()  # clear while a new connection hasn't said hello
        self._greeted.set()
        self._open = True
        self.error = None
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.info = self.call("sys.hello")
        except Exception:
            self.close()
            raise
        threading.Thread(target=self._beat, daemon=True).start()

    @classmethod
    def usb(cls, port, **kw):
        return cls(_Usb(port), **kw)

    @classmethod
    def wifi(cls, host, token, **kw):
        return cls(_Wifi(host, token), **kw)

    @classmethod
    def wifi_from_usb(cls, port, keep=None, **kw):
        """Over Wi-Fi, without the cable if this PC knows the robot's address and secret: they are kept in the private file
        keep. Otherwise ask for them over the cable, which can then come out. Needed again after each restart of the robot."""
        if keep and os.path.exists(keep):
            try:
                with open(keep, encoding="utf-8") as f:
                    known = json.load(f)
                return cls.wifi(known["host"], known["token"], **kw)
            except (OSError, RobotError, ValueError, KeyError):
                pass  # it restarted, or has another address
        with cls.usb(port or find_port()) as robot:
            token, end = robot.call("sys.token")["token"], time.time() + 25
            while not (host := robot.call("sys.status").get("ip")):
                if time.time() > end:
                    raise RobotError("the robot is not on Wi-Fi")
                time.sleep(1)
        robot = cls.wifi(host, token, **kw)
        if keep:
            with open(os.open(keep, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump({"host": host, "token": token}, f)
        return robot

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._open = False
        time.sleep(0.1)
        self._link.close()

    def call(self, command, /, timeout=5, **args):
        """Run one command and return its result. Raises RobotError if the robot refuses."""
        try:
            return self._finish(self._start(command, args), timeout)
        except RobotError as e:
            if not command.startswith(REPEATABLE) or not str(e).endswith(": connection lost"):
                raise
        return self._finish(self._start(command, args), timeout)

    def _start(self, command, args, since=None):
        """Send it. While a lost connection is being replaced, wait a little for the new one.
        since: refuse if a connection was lost after that many losses."""
        end = time.time() + 6
        while True:
            if command != "sys.hello" and not self._greeted.wait(max(0, end - time.time())):
                raise RobotError(f"{command}: not connected ({self.error})")
            with self._send_lock:
                if command != "sys.hello" and not self._greeted.is_set():
                    continue  # lost just now
                if since is not None and since != self._losses:
                    raise RobotError(f"{command}: not connected (earlier ones were lost)")
                number, box = next(self._ids), queue.Queue(2)
                self._waiting[number] = box
                if command == "sound.stop":
                    self._plays_until = 0
                try:
                    self._link.send({"id": number, "cmd": command, "args": args})
                except OSError as e:
                    self._waiting.pop(number, None)
                    raise RobotError(f"{command}: not connected ({e})") from None
                return number, box, command, args, self._losses

    def _reply(self, started, timeout=5):
        number, box, command = started[:3]
        try:
            return box.get(timeout=timeout)
        except queue.Empty:
            raise RobotError(f"{command}: no answer in {timeout} s" + (f" ({self.error})" if self.error else "")) from None
        finally:
            self._waiting.pop(number, None)

    def _finish(self, started, timeout=5):
        command, args, reply = started[2], started[3], self._reply(started, timeout)
        if reply.get("error") == SAY_HELLO and command != "sys.hello":
            self.info = self.call("sys.hello")
            if self.on_back:
                self.on_back()
            return self.call(command, timeout, **args)
        if not reply["ok"]:
            raise RobotError(f"{command}: {reply['error']}")
        return reply["result"]

    def photo(self, quality=80):
        for left in (1, 0):
            try:
                return self._blob(self.call("camera.photo", quality=quality))
            except RobotError as e:
                if not left or "incomplete" not in str(e):  # a piece got lost on the way
                    raise

    def snapshot(self):
        return self._blob(self.call("face.snapshot"))

    def play(self, pcm):
        """Queue 16-bit mono 24 kHz sound. Returns when the last of it has been sent, up to 3.3 s before it is heard.
        Three pieces are on their way at a time, so that a slow Wi-Fi reply doesn't leave a gap."""
        sent = collections.deque()
        for at in range(0, len(pcm), 4800):
            while self._plays_until - time.time() > 3.3:  # the robot holds 4 s
                time.sleep(0.02)
            if len(sent) == 3:
                self._settle(sent)
            part = pcm[at:at + 4800]
            args = {"pcm": base64.b64encode(part).decode()}
            try:
                sent.append(self._start("sound.write", args, sent[0][4] if sent else None))
            except RobotError:  # the earlier pieces go first
                while sent:
                    self._settle(sent)
                self._insist("sound.write", args)
            self._plays_until = max(time.time(), self._plays_until) + len(part) / 48000
        while sent:
            self._settle(sent)

    def _settle(self, sent):
        """Wait for the oldest piece. If it failed, send it and every failed piece after it again, in order. A piece
        whose answer was lost with the connection may then be heard twice; that is a tenth of a second."""
        def failed(started):
            try:
                return not self._reply(started)["ok"]
            except RobotError:
                return True
        first = sent.popleft()
        if failed(first):
            again = [first] + [one for one in sent if failed(one)]
            sent.clear()
            for _, _, command, args, _ in again:
                self._insist(command, args)

    def _insist(self, command, args, seconds=15):
        """Try until it works, as long as the reason is a full queue or a connection that is being replaced."""
        end = time.time() + seconds
        while True:
            try:
                return self.call(command, **args)
            except RobotError as e:
                if time.time() > end or not re.search("full$|not connected|connection lost|no answer", str(e)):
                    raise
                time.sleep(0.05)

    def _blob(self, result):
        data = b"".join(self._blobs.pop(result["id"], []))
        if len(data) != result["size"]:
            raise RobotError(f"picture arrived incomplete: {len(data)} of {result['size']} bytes")
        return data

    def _read(self):
        while self._open:
            try:
                messages, log = self._link.receive()
            except Exception as e:
                self._lost(f"connection lost: {e}")
                if not self._open or not self._reopen():
                    self._open = False
                    return
                continue
            if log and self.on_log:
                self.on_log(log.decode("utf-8", "replace"))
            for m in messages:
                if "ev" not in m:
                    box = self._waiting.get(m.get("id"))
                    if box:
                        self._answer(box, m)
                elif m["ev"] == "data.chunk":
                    self._blobs.setdefault(m["data"]["id"], []).append(base64.b64decode(m["data"]["b64"]))
                elif self.on_event:
                    self.on_event(m["ev"], m["data"])

    @staticmethod
    def _answer(box, reply):
        try:
            box.put_nowait(reply)  # never wait here: nobody may be reading this one any more
        except queue.Full:
            pass

    def _lost(self, why):
        with self._send_lock:
            self.error = why
            self._losses += 1
            self._greeted.clear()
            for box in list(self._waiting.values()):  # their answers are not coming any more
                self._answer(box, {"ok": False, "error": "connection lost"})

    def _reopen(self):
        """Keep trying: the cable may be out or the PC may have slept."""
        while self._open and hasattr(self._link, "reopen"):
            time.sleep(1)
            try:
                with self._send_lock:
                    self._link.reopen()
                threading.Thread(target=self._greet, daemon=True).start()  # this thread has to read the answer
                self.error = None
                return True
            except Exception:  # whatever it was, the next try may work
                pass
        return False

    def _greet(self):
        """The robot listens to whoever said hello last, so every new connection starts with it."""
        try:
            self.info = self.call("sys.hello")
        except RobotError as e:
            self.error = str(e)
            return
        finally:
            self._greeted.set()
        if self.on_back:
            try:
                self.on_back()
            except RobotError as e:
                self.error = str(e)

    def _beat(self):
        while self._open:
            time.sleep(1.5)
            opened = getattr(self._link, "times_opened", 0)
            try:
                self.call("sys.beat")
            except Exception as e:
                self.error = str(e)
                # Wi-Fi can stall without either end being told.
                if opened and self._greeted.is_set() and opened == self._link.times_opened:
                    self._link.drop()
