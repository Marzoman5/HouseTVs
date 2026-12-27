#!/usr/bin/env python3
"""Tests on the real robot. It moves its head, makes sounds and lights up.

  python tests/live/live_test.py COM10              everything the robot can prove by itself
  python tests/live/live_test.py COM10 Head Sound   only those groups

STACKCHAN_WIFI=1 runs it over Wi-Fi: the USB port is only used at the start, to ask for the secret.

Pictures go to the folder in STACKCHAN_OUT (default: a temp folder) for someone to look at.
A pass here is not proof of the screen's or lights' real look; see docs/HARDWARE.md.
"""
import array
import base64
import io
import json
import math
import os
import sys
import tempfile
import time
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "brain"))
import screen  # noqa: E402
from robot import Robot, RobotError  # noqa: E402

PORT = sys.argv.pop(1) if len(sys.argv) > 1 else "COM10"
OUT = os.environ.get("STACKCHAN_OUT") or tempfile.mkdtemp(prefix="stackchan-")
events = []
logs = []
robot = None


def setUpModule():
    global robot
    connect = Robot.wifi_from_usb if os.environ.get("STACKCHAN_WIFI") else Robot.usb
    robot = connect(PORT, on_event=lambda e, d: events.append((e, d)), on_log=logs.append)


def tearDownModule():
    robot.call("head.relax")
    robot.call("lights.set", r=0, g=0, b=0)
    robot.close()
    with open(os.path.join(OUT, "robot.log"), "w", encoding="utf-8") as f:
        f.write("".join(logs))
    print("Pictures and log:", OUT)


def silent_for(seconds, silent):
    call = robot.call
    if silent:
        robot.call = lambda *a, **k: None  # holds back the keep-alive too
    time.sleep(seconds)
    robot.call = call
    robot.call("sys.hello")


def save(name, data):
    with open(os.path.join(OUT, name), "wb") as f:
        f.write(data)


def loudness(samples, hz):
    """Strength of one frequency in 24 kHz samples (Goertzel)."""
    k = 2 * math.cos(2 * math.pi * hz / 24000)
    a = b = 0.0
    for s in samples:
        a, b = s + k * a - b, a
    return math.sqrt(max(0, a * a + b * b - k * a * b)) / max(1, len(samples))


class System(unittest.TestCase):
    def test_who_and_status(self):
        info = robot.call("sys.hello")
        self.assertEqual(info["name"], "stackchan-body")
        status = robot.call("sys.status")
        print("\n ", info, "\n ", status)
        self.assertEqual(status["slot"], "ota_0")
        self.assertGreater(status["lowest_ram"], 15000)
        robot.call("sys.beat")
        if os.environ.get("STACKCHAN_WIFI"):
            with self.assertRaisesRegex(RobotError, "only over USB"):
                robot.call("sys.token")
        else:
            self.assertRegex(robot.call("sys.token")["token"], "^[0-9a-f]{32}$")

    def test_limits_are_enforced_by_the_robot(self):
        for command, args in (("head.move", dict(yaw=181, pitch=40)), ("head.move", dict(yaw=0, pitch=86)),
                              ("lights.set", dict(r=169, g=0, b=0)), ("sound.volume", dict(level=101)),
                              ("nope", {})):
            with self.assertRaisesRegex(RobotError, "must be|unknown command"):  # refused, not just silent
                robot.call(command, **args)


class Face(unittest.TestCase):
    def test_every_expression(self):
        robot.call("face.alive", on=False)
        shots = set()
        for name in ("neutral", "happy", "angry", "sad", "doubt", "sleepy"):
            robot.call("face.emotion", name=name)
            time.sleep(0.5)
            picture = robot.snapshot()  # "face.snapshot"
            save(f"face-{name}.jpg", picture)
            shots.add(picture)
        self.assertEqual(len(shots), 6, "two expressions look the same")
        robot.call("face.emotion", name="neutral")
        robot.call("face.alive", on=True)

    def test_parts(self):
        plain = robot.snapshot()
        robot.call("face.look", x=80, y=-40)
        robot.call("face.mouth", open=90)
        robot.call("face.say", text="Hello, I'm testing")
        time.sleep(0.4)
        busy = robot.snapshot()
        save("face-parts.jpg", busy)
        self.assertNotEqual(plain, busy)
        robot.call("face.look", x=0, y=0)
        robot.call("face.mouth", open=0)
        robot.call("face.say", text="")
        robot.call("face.brightness", level=20)
        time.sleep(0.5)
        robot.call("face.brightness", level=75)


class Picture(unittest.TestCase):
    """What the robot says is on its screen, compared with what was sent."""

    def seen(self):
        return np.asarray(Image.open(io.BytesIO(robot.snapshot())).convert("RGB"), float)

    def test_shows_what_was_drawn_and_gives_the_face_back(self):  # "screen.draw", "screen.show"
        s = screen.Screen(robot)
        try:
            for name, image, show in (
                    ("text", screen.draw_text("Dinner at 6")[0], lambda: s.text("Dinner at 6")),
                    ("list", screen.draw_list(["Milk", "Eggs"], "To do")[0], lambda: s.list(["Milk", "Eggs"], "To do")),
                    ("remote", screen.draw_remote(), s.remote)):
                start = time.time()
                show()
                took = time.time() - start
                wrong = np.abs(self.seen() - np.asarray(image, float)).mean()
                print(f"\n  {name}: drawn in {took:.2f} s, average error {wrong:.1f} of 255", end="")
                self.assertLess(wrong, 6)
            s.clear()
            self.assertGreater(np.abs(self.seen() - np.asarray(image, float)).mean(), 15, "the face did not return")
        finally:
            s.close()

    def test_bad_rows_are_refused(self):
        rows = base64.b64encode(bytes(1280)).decode()
        for bad in ({"y": 239, "rows": rows}, {"y": 0, "rows": rows[:100]}, {"y": 240, "rows": rows}, {"y": 0, "rows": "?"}):
            with self.assertRaises(RobotError):
                robot.call("screen.draw", **bad)

    def test_the_face_is_back_after_the_pc_was_silent(self):
        robot.call("face.alive", on=False)
        time.sleep(0.5)
        face = self.seen()
        s = screen.Screen(robot)
        s.text("Still here?")
        shown = self.seen()
        s.close()
        time.sleep(0.5)
        silent_for(7, True)
        time.sleep(0.5)
        now = self.seen()
        robot.call("face.alive", on=True)
        to_face, to_text = np.abs(now - face).mean(), np.abs(now - shown).mean()
        print(f"\n  after silence: differs from the face by {to_face:.1f}, from the text by {to_text:.1f}", end="")
        self.assertLess(to_face * 4, to_text)


class Head(unittest.TestCase):
    def go(self, yaw, pitch, speed=80):
        at = robot.call("head.get")
        far = max(abs(yaw - at["yaw"]), abs(pitch - at["pitch"]))
        robot.call("head.move", yaw=yaw, pitch=pitch, speed=speed)
        time.sleep(1 + 3 * far / speed)  # the time docs/COMMANDS.md promises, plus a margin
        where = robot.call("head.get")
        print(f"\n  asked {yaw},{pitch} got {where['yaw']},{where['pitch']}", end="")
        self.assertAlmostEqual(where["yaw"], yaw, delta=4)
        self.assertAlmostEqual(where["pitch"], pitch, delta=5)

    def test_1_small_move_from_where_it_is(self):
        """First, and slowly: proves direction and readback before any larger move."""
        start = robot.call("head.get")
        yaw = max(-80, min(80, round(start["yaw"])))
        pitch = max(12, min(78, round(start["pitch"])))
        print("\n  starts at", start, end="")
        for dy, dp in ((0, 0), (5, 0), (-5, 0), (0, 5), (0, 0)):
            self.go(yaw + dy, pitch + dp, speed=40)
        self.assertNotIn("ignore invalid current pos", "".join(logs), "a servo did not answer")

    def test_2_moves_and_reads_back(self):
        for yaw, pitch in ((0, 30), (15, 30), (-15, 30), (0, 45), (0, 30)):
            self.go(yaw, pitch)
        robot.call("head.relax")

    def test_3_speed_is_degrees_per_second(self):
        for speed in (20, 100):
            robot.call("head.move", yaw=-50, pitch=30, speed=150)
            time.sleep(2.5)
            robot.call("head.move", yaw=50, pitch=30, speed=speed)
            track = []
            while not track or time.time() - track[0][0] < 160 / speed + 1:
                track.append((time.time(), robot.call("head.get")["yaw"]))
                time.sleep(0.05)
            top = max((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(track, track[8:]))
            print(f"\n  asked for {speed} deg/s, measured {top:.0f} at most", end="")
            self.assertTrue(speed * 0.6 < top < speed * 1.4)


class Lights(unittest.TestCase):
    def test_colours(self):  # by eye: red, green, blue, then left and right differ
        for r, g, b in ((120, 0, 0), (0, 120, 0), (0, 0, 120)):
            robot.call("lights.set", r=r, g=g, b=b, ms=200)
            time.sleep(0.7)
        robot.call("lights.set", side="left", r=120, g=60, b=0)
        robot.call("lights.set", side="right", r=0, g=60, b=120)
        time.sleep(0.7)
        robot.call("lights.set", r=0, g=0, b=0)


class Sound(unittest.TestCase):
    def listen(self, seconds):
        time.sleep(0.2)
        events.clear()
        time.sleep(seconds)
        pcm = array.array("h")
        for e, d in list(events):
            if e == "mic.audio":
                pcm.frombytes(base64.b64decode(d["b64"]))
        return pcm

    def test_the_microphone_hears_the_speaker(self):
        robot.call("sound.volume", level=80)
        robot.call("mic.start")
        try:
            before = self.listen(0.6)
            self.assertGreater(len(before), 24000 * 0.4, "too little microphone sound arrived")
            self.assertGreater(max(before) - min(before), 4, "the microphone is flat")
            robot.call("sound.tone", hz=1000, ms=1200, level=50)
            during = self.listen(0.7)
            quiet, tone = loudness(before, 1000), loudness(during, 1000)
            print(f"\n  1000 Hz: quiet {quiet:.1f}, playing {tone:.1f}", end="")
            self.assertGreater(tone, 10 * max(quiet, 0.5))
            time.sleep(0.8)
            pcm = array.array("h", (int(8000 * math.sin(2 * math.pi * 700 * i / 24000)) for i in range(72000)))
            robot.play(pcm.tobytes())  # "sound.write"
            streamed = loudness(self.listen(0.5), 700)
            print(f"; streamed 700 Hz {streamed:.1f}", end="")
            self.assertGreater(streamed, 10 * max(loudness(before, 700), 0.5))
            events.clear()
            robot.call("sound.stop")
            end = time.time() + 4  # Wi-Fi pauses for up to 1.4 s now and then
            while "sound.done" not in [e for e, _ in list(events)] and time.time() < end:
                time.sleep(0.05)
            self.assertIn("sound.done", [e for e, _ in events])
        finally:
            robot.call("mic.stop")


class Camera(unittest.TestCase):
    def test_photo(self):
        picture = robot.photo()  # "camera.photo"
        save("camera.jpg", picture)
        self.assertEqual(picture[:2], b"\xff\xd8")
        self.assertGreater(len(picture), 2000)


class Sensors(unittest.TestCase):
    def test_all_answer(self):
        s = robot.call("sensors.read")
        print("\n ", s, end="")
        self.assertEqual([k for k, v in s.items() if v is None], [], "these parts did not answer")
        self.assertAlmostEqual(math.hypot(*s["accel_g"]), 1, delta=0.1)
        field = math.hypot(*s["compass_ut"])
        self.assertTrue(5 < field < 2000, f"field {field} uT")


    def test_compass_turns_with_the_head(self):
        """The compass is in the head, so its field must turn when the head does."""
        angles = []
        for yaw in (-40, 0, 40):
            robot.call("head.move", yaw=yaw, pitch=30, speed=80)
            time.sleep(2.5)
            readings = [robot.call("sensors.read")["compass_ut"] for _ in range(5)]
            angles.append([sum(r[i] for r in readings if r) / 5 for i in range(3)])
        print("\n  field at -40, 0, 40:", [[round(x, 1) for x in a] for a in angles], end="")
        moved = [math.dist(angles[0], angles[1]), math.dist(angles[1], angles[2])]
        self.assertGreater(min(moved), 5, "the field did not change as the head turned")


class Infrared(unittest.TestCase):
    def test_hears_its_own_code(self):  # works if the light bounces back; a remote is the real test
        robot.call("ir.listen", on=True)
        events.clear()
        for _ in range(3):
            robot.call("ir.send", address=0x1234, command=0xA55A)
            time.sleep(0.3)
        robot.call("ir.listen", on=False)
        self.assertIn(("ir.received", {"address": 0x1234, "command": 0xA55A}), events)

    def test_hears_any_signal(self):
        """A cable box's code goes out and comes back with the same times, within a fifth."""
        sent = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "remotes", "motorola-cable.json")))
        want = sent["buttons"]["guide"]
        robot.call("ir.listen", on=True)
        events.clear()
        for _ in range(3):
            robot.call("ir.raw", pulses=want, hz=sent["hz"])
            time.sleep(0.4)
        robot.call("ir.listen", on=False)
        heard = [list(map(int, d["pulses"].split(","))) for e, d in events if e == "ir.signal"]
        want = list(map(int, want.split(",")))
        want = want[:next((i for i, t in enumerate(want) if t > 20000), len(want))]  # the receiver ends a signal at a long pause
        self.assertTrue(any(len(h) == len(want) and all(abs(a - b) < max(200, b / 5) for a, b in zip(h, want)) for h in heard), heard)

    def test_refuses_a_light_that_stays_on(self):
        for bad in ("9000", "40000,500,500", "500,x,500", ",".join(["32000", "50"] * 12), ",".join(["60"] * 500)):
            with self.assertRaises(RobotError):
                robot.call("ir.raw", pulses=bad)


class Nfc(unittest.TestCase):
    def test_reader_starts(self):
        """The reader starts only if the chip identifies itself and its oscillator runs. Reading needs a card."""
        robot.call("nfc.listen", on=True)
        events.clear()
        time.sleep(3)
        robot.call("sensors.read")  # the shared bus still works while the reader looks for cards
        robot.call("nfc.listen", on=False)
        print("\n  cards seen:", [d for e, d in events if e == "nfc.card"], end="")

    @unittest.skipUnless(os.environ.get("STACKCHAN_CARD"), "set STACKCHAN_CARD=1 and hold a card to the robot")
    def test_reads_a_card(self):
        robot.call("nfc.listen", on=True)
        events.clear()
        end = time.time() + 20
        while time.time() < end and not any(e == "nfc.card" for e, _ in events):
            time.sleep(0.1)
        robot.call("nfc.listen", on=False)
        self.assertTrue([d for e, d in events if e == "nfc.card"], "no card was read in 20 s")


class Bluetooth(unittest.TestCase):
    """No device is paired here. Pairing needs a second device."""
    def tearDown(self):
        robot.call("bt.on", on=False)

    def test_a_pairing_window_closes_by_itself(self):
        robot.call("bt.pair", name="Test remote", seconds=5)
        s = robot.call("bt.status")
        self.assertTrue(s["on"] and s["pairing"])
        time.sleep(5.5)
        self.assertFalse(robot.call("bt.status")["pairing"])

    def test_no_press_without_a_device(self):
        with self.assertRaisesRegex(RobotError, "no paired device"):
            robot.call("bt.press", kind="media", code=0x9C)

    def test_forgetting(self):
        robot.call("bt.on", on=True)
        if robot.call("bt.status")["paired"]:
            self.skipTest("a device is paired, and this would forget it")
        robot.call("bt.forget")
        self.assertEqual(robot.call("bt.status")["paired"], 0)

    def test_memory_left(self):
        robot.call("bt.on", on=True)
        s = robot.call("sys.status")
        print(f"\n  free {s['free_ram']}, lowest {s['lowest_ram']}", end="")
        self.assertGreater(s["free_ram"], 25000)  # at 28,000 everything ran at once for 50 s, dipping to 11,000


class Quiet(unittest.TestCase):
    """The PC goes silent. Each check also runs with the keep-alive on, to show that it can fail."""

    def tone_after(self, silent):
        """4 s of queued silence, then a 3 s tone: without the cut it plays from 4 to 7 s."""
        robot.call("sound.stop")
        time.sleep(0.6)
        robot.play(bytes(4 * 48000))
        robot.call("sound.tone", hz=1000, ms=3000, level=40)
        silent_for(5.4, silent)
        events.clear()
        robot.call("mic.start")
        time.sleep(0.8)
        robot.call("mic.stop")
        heard = array.array("h", b"".join(base64.b64decode(d["b64"]) for e, d in events if e == "mic.audio"))
        return loudness(heard[len(heard) // 3:], 1000)

    def test_sound_stops(self):
        kept, cut = self.tone_after(False), self.tone_after(True)
        print(f"\n  tone at 6 s: brain present {kept:.0f}, brain silent {cut:.1f}", end="")
        self.assertGreater(kept, 100, "the control heard no tone, so this test proves nothing")
        self.assertLess(cut, kept / 50)

    def test_recovers_after_a_gap(self):
        """The robot refuses everything until greeted again; the PC side does that, and hearing comes back."""
        back = []
        robot.on_back = lambda: back.append(robot.call("mic.start"))
        call, robot.call = robot.call, lambda *a, **k: None
        time.sleep(6.5)
        robot.call = call
        events.clear()
        robot.call("head.get")
        time.sleep(1)
        robot.on_back = None
        robot.call("mic.stop")
        self.assertTrue(back, "the robot did not ask for a greeting")
        self.assertGreater(sum(e == "mic.audio" for e, _ in events), 10)

    def head_after(self, silent):
        robot.call("head.move", yaw=-60, pitch=30, speed=120)
        time.sleep(3)
        robot.call("head.move", yaw=60, pitch=30, speed=15)
        silent_for(6, silent)
        first = robot.call("head.get")["yaw"]
        time.sleep(1.5)
        return first, robot.call("head.get")["yaw"]

    def test_head_stops(self):
        kept, cut = self.head_after(False), self.head_after(True)
        print(f"\n  yaw at 6 and 7.5 s: brain present {kept}, brain silent {cut}", end="")
        self.assertGreater(kept[1] - kept[0], 2, "the control was not moving, so this test proves nothing")
        self.assertLess(abs(cut[1] - cut[0]), 1)
        self.assertLess(cut[1], 50)


class Reboot(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("STACKCHAN_REBOOT"), "set STACKCHAN_REBOOT=1; ends the USB connection")
    def test_reboot(self):
        robot.call("sys.reboot")

    @unittest.skipUnless(os.environ.get("STACKCHAN_OFF"), "set STACKCHAN_OFF=1; afterwards someone must press its power button")
    def test_off(self):
        robot.call("sys.off")
        time.sleep(3)
        with self.assertRaises(Exception):
            robot.call("sys.status")


if __name__ == "__main__":
    unittest.main(verbosity=2)
