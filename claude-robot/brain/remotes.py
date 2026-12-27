"""Remotes the robot knows: files of buttons. A button is the times an infrared light is on and off, or a Bluetooth code.

Nothing here knows a brand or a device. A remote is a json file: {"about": "...", "hz": 38000, "buttons": {"ok": "9000,4500,..."}}.
A Bluetooth button is "key:40" (USB keyboard code) or "media:233" (USB consumer code); it needs no aim, but the device must be paired.
A Bluetooth remote may name a "spare": the infrared remote for the same device, used while Bluetooth is gone.
Those in remotes/ come with the program; what is learned from a real remote or found on the web goes to the robot's home.
"""
import json
import os
import re
import threading
import time

from robot import RobotError

OWN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotes")
NAME = re.compile(r"[a-z0-9][a-z0-9_+-]{0,30}")
MOST, GAP = 12, 0.3  # buttons in one call, seconds between two
BLUETOOTH = re.compile(r"(key|media):(\d{1,4})")
BACK = 8  # seconds a paired device gets to come back; after Bluetooth is switched on it takes 2.6
QUIET = 5  # seconds after the last button until Bluetooth goes off again: it shares the radio with Wi-Fi, and half of the microphone's sound got lost
GONE = 180  # seconds after that failed in which it is not tried again


class NotConnected(ValueError):
    pass


class Remotes:
    def __init__(self, robot, home):
        self.robot, self.home = robot, os.path.join(home, "remotes")
        self.lock, self.cut = threading.Lock(), threading.Event()
        self._gone_at = 0  # when Bluetooth was last waited for in vain
        self._used = 0  # when Bluetooth was last needed
        self._heard, self._listening = [], False

    def all(self):
        found = {}
        for folder in (OWN, self.home):
            for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                if f.endswith(".json"):
                    with open(os.path.join(folder, f), encoding="utf-8") as r:
                        one = json.load(r)
                    old = found.get(f[:-5], {"buttons": {}})
                    found[f[:-5]] = {**old, **one, "buttons": {**old["buttons"], **one["buttons"]}}
        return found

    def needs_aim(self, device):
        """Is it infrared?"""
        buttons = self.all().get(device, {"buttons": {}})["buttons"].values()
        return not any(BLUETOOTH.fullmatch(b) for b in buttons)

    def _ready(self):
        """Wait for the paired Bluetooth device."""
        started = self._used = time.time()
        end = started + (0 if started - self._gone_at < GONE else BACK)
        now = self.robot.call("bt.status")
        if not now["on"] and end > started:
            self.robot.call("bt.on", on=True)
        while not now["ready"]:
            unpaired = now.get("paired") == 0 and time.time() > started + 1
            if self.cut.is_set() or unpaired or time.time() > end:
                if not self.cut.is_set():
                    self._gone_at = time.time()
                self._off_soon()
                raise NotConnected("The Bluetooth device isn't connected. Use its infrared remote if it has one.")
            time.sleep(0.2)
            now = self.robot.call("bt.status")
        self._gone_at, self._used = 0, time.time()

    def _off_soon(self):
        def off():
            with self.lock:
                if time.time() - self._used < QUIET - 0.1:
                    return  # used again since; that has a timer of its own
                try:
                    self.robot.call("bt.on", on=False)
                except RobotError as e:
                    print(f"Bluetooth stays on: {e}", flush=True)
        t = threading.Timer(QUIET, off)
        t.daemon = True
        t.start()

    def best(self, device, buttons):
        """The remote to use now: this one, or its spare if it is a Bluetooth one that isn't connected."""
        known = self.all()
        spare = known.get(device, {}).get("spare")
        if spare not in known or not set(buttons) <= set(known[spare]["buttons"]):
            return device
        try:
            self.cut.clear()
            self._ready()
            return device
        except NotConnected:
            if self.cut.is_set():  # they said stop
                raise
            return spare

    def _send(self, button, hz):
        code = BLUETOOTH.fullmatch(button)
        if not code:
            return self.robot.call("ir.raw", pulses=button, hz=hz)
        for last in (False, False, True):
            self._ready()
            try:
                return self.robot.call("bt.press", kind=code[1], code=int(code[2]))
            except RobotError as e:  # the link dropped just now. Only this answer means that nothing was sent
                if last or "no paired device" not in str(e):
                    raise

    def press(self, device, buttons):
        remote = self.all().get(device)
        if not remote:
            raise ValueError(f"No remote named {device}. Known: {', '.join(self.all()) or 'none'}.")
        if not 0 < len(buttons) <= MOST:
            raise ValueError(f"1 to {MOST} buttons in one call")
        unknown = [b for b in buttons if b not in remote["buttons"]]
        if unknown:
            raise ValueError(f"{device} has no {', '.join(unknown)}. It has: {', '.join(remote['buttons'])}.")
        with self.lock:
            self.cut.clear()
            try:
                for i, b in enumerate(buttons):
                    if i:
                        time.sleep(GAP)
                    if self.cut.is_set():
                        return i
                    self._send(remote["buttons"][b], remote.get("hz", 38000))
            finally:
                if not self.needs_aim(device):
                    self._used = time.time()
                    self._off_soon()
        return len(buttons)

    def save(self, device, buttons, hz=None, about=""):
        """Add buttons to a remote in the home folder."""
        if not NAME.fullmatch(device) or not buttons or any(not NAME.fullmatch(b) for b in buttons):
            raise ValueError("Names are lowercase letters, digits, _, + and -.")
        for b, pulses in buttons.items():
            if BLUETOOTH.fullmatch(pulses):
                continue
            if len(pulses) > 2000 or not re.fullmatch(r"\d{2,5}(,\d{2,5}){2,398}", pulses):
                raise ValueError(f"{b}: write the times in microseconds, on first, like 9000,4500,560, or a Bluetooth code like key:40")
        os.makedirs(self.home, exist_ok=True)
        path = os.path.join(self.home, device + ".json")
        one = {"about": "", "buttons": {}}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                one = json.load(f)
        one["buttons"].update(buttons)
        if about:
            one["about"] = about
        if hz:
            one["hz"] = hz
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(one, f, indent=1)
        os.replace(path + ".new", path)

    def heard(self, pulses):  # called from the link's reader
        if self._listening:
            self._heard.append(pulses)

    def learn(self, seconds=15):
        """Wait for one press of a real remote pointed at the robot. Returns its times, or None."""
        self._heard, self._listening = [], True
        self.robot.call("ir.listen", on=True)
        try:
            end = time.time() + seconds
            while time.time() < end:
                whole = [p for p in self._heard if p.count(",") >= 16]  # shorter ones are noise or "still held"
                if whole:
                    return whole[0]
                time.sleep(0.1)
            return None
        finally:
            self._listening = False
            self.robot.call("ir.listen", on=False)
