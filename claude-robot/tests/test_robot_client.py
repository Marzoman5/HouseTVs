"""The PC side reads the same frames the robot writes, even with log text mixed in."""
import os
import queue
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain"))
from robot import SAY_HELLO, FrameReader, Robot, encode_frame  # noqa: E402


class Frames(unittest.TestCase):
    def test_logs_and_messages_are_separated(self):
        stream = b"I (1) boot\nI (2) ha" + encode_frame({"id": 1}) + b"lf\n" + encode_frame({"ev": "x"})
        for size in (1, 7, 1000):
            r, got, log = FrameReader(), [], b""
            for i in range(0, len(stream), size):
                m, text = r.feed(stream[i:i + size])
                got, log = got + m, log + text
            self.assertEqual(got, [{"id": 1}, {"ev": "x"}])
            self.assertEqual(log, b"I (1) boot\nI (2) half\n")
            self.assertEqual(r.damaged, 0)

    def test_damaged_and_cut_frames_are_dropped(self):
        good = encode_frame({"id": 1})
        r = FrameReader()
        self.assertEqual(r.feed(good[:4] + b"?" + good[5:] + good[:6] + good)[0], [{"id": 1}])
        self.assertEqual(r.damaged, 2)


class Forgetful:
    """A stand-in robot that forgets us once, and whose cable drops once."""

    def __init__(self):
        self.out, self.greeted, self.seen, self.dropped = queue.Queue(), False, [], False

    def send(self, m):
        self.seen.append(m["cmd"])
        self.greeted |= m["cmd"] == "sys.hello"
        self.out.put({"id": m["id"], "ok": True, "result": {}} if self.greeted else
                     {"id": m["id"], "ok": False, "error": SAY_HELLO})

    def receive(self):
        if self.dropped:
            raise OSError("cable out")
        try:
            return [self.out.get(timeout=0.02)], b""
        except queue.Empty:
            return [], b""

    def reopen(self):
        self.dropped = False

    def close(self):
        pass


class ComingBack(unittest.TestCase):
    def test_greets_again_and_reconnects(self):
        link, back = Forgetful(), []
        with Robot(link, on_back=lambda: back.append(1)) as robot:
            link.greeted = False
            robot.call("head.get")
            self.assertEqual(link.seen, ["sys.hello", "head.get", "sys.hello", "head.get"])
            self.assertEqual(back, [1])
            link.dropped = True
            end = time.time() + 4
            while link.dropped and time.time() < end:
                time.sleep(0.02)
            self.assertFalse(link.dropped, "it did not reconnect")
            robot.call("head.get")


class KeptKey(unittest.TestCase):
    """Starting over Wi-Fi without the cable."""

    def setUp(self):
        import tempfile
        import robot
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.keep, self.opened, self.cable, test = os.path.join(folder.name, "wifi.json"), [], [], self
        self.dead = set()

        class Fake(robot.Robot):
            def __init__(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def call(self, name, **_):
                return {"token": "t"} if name == "sys.token" else {"ip": "new"}

            @classmethod
            def usb(cls, port, **kw):
                test.cable.append(port)
                return cls()

            @classmethod
            def wifi(cls, host, token, **kw):
                test.opened.append((host, token))
                if host in test.dead:
                    raise OSError("gone")
                return cls()
        self.robot = Fake

    def test_the_cable_is_needed_once(self):
        self.robot.wifi_from_usb("COM1", self.keep)
        self.robot.wifi_from_usb("COM1", self.keep)
        self.assertEqual((self.cable, self.opened), (["COM1"], [("new", "t")] * 2))

    def test_an_old_address_falls_back_to_the_cable(self):
        with open(self.keep, "w") as f:
            f.write('{"host": "old", "token": "t"}')
        self.dead.add("old")
        self.robot.wifi_from_usb("COM1", self.keep)
        self.assertEqual((self.cable, self.opened), (["COM1"], [("old", "t"), ("new", "t")]))

if __name__ == "__main__":
    unittest.main()
