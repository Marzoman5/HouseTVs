"""Remotes and the TV guide, without a robot or the web."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain"))
import tools
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import remotes  # noqa: E402
from guide import Guide, when  # noqa: E402
from motorola_remote import bits, pulses  # noqa: E402


class Robot:
    def __init__(self):
        self.calls = []

    def call(self, name, **args):
        self.calls.append((name, args))


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.home, self.robot = tempfile.TemporaryDirectory(), Robot()
        self.addCleanup(self.home.cleanup)
        self.r = remotes.Remotes(self.robot, self.home.name)

    def test_codes_agree_with_another_source(self):
        """LIRC's dctxxxx.conf writes this box's function 56 as 0xE3F5, with the bits the other way round."""
        self.assertEqual(int("".join(str(1 - b) for b in bits(56)), 2), 0xE3F5)
        with open(os.path.join(remotes.OWN, "motorola-cable.json")) as f:
            self.assertEqual(json.load(f)["buttons"]["ok"], pulses(17))

    def test_press(self):
        remotes.GAP = 0
        self.r.press("motorola-cable", ["6", "0", "0"])
        self.assertEqual([c[0] for c in self.robot.calls], ["ir.raw"] * 3)
        self.assertEqual(self.robot.calls[0][1], {"pulses": pulses(6), "hz": 37000})
        for device, buttons in (("nothing", ["1"]), ("motorola-cable", ["buy"]), ("motorola-cable", []), ("motorola-cable", ["1"] * 13)):
            with self.assertRaises(ValueError):
                self.r.press(device, buttons)
        self.assertEqual(len(self.robot.calls), 3)

    def test_bluetooth_waits_for_the_link(self):
        remotes.GAP = 0
        links, call = [False, True, True], self.robot.call

        def answer(name, **args):
            call(name, **args)
            if name == "bt.status":
                return {"on": True, "ready": links.pop(0) if links else True}
        self.robot.call = answer
        self.r.press("fios-bluetooth", ["6", "0"])
        self.assertEqual([c for c in self.robot.calls if c[0] != "bt.status"],
                         [("bt.press", {"kind": "key", "code": 35}), ("bt.press", {"kind": "key", "code": 39})])
        self.assertFalse(self.r.needs_aim("fios-bluetooth"))
        self.assertTrue(self.r.needs_aim("motorola-cable"))

    def test_bluetooth_repeats_only_what_was_not_sent(self):
        for error, tries in (("bt.press: no paired device is connected", 2), ("bt.press: sending failed", 1)):
            sent = []

            def answer(name, **args):
                if name == "bt.press":
                    sent.append(args["code"])
                    if len(sent) == 1:
                        raise remotes.RobotError(error)
                return {"on": True, "ready": True}
            self.robot.call = answer
            if tries == 2:
                self.r.press("fios-bluetooth", ["6"])
            else:
                with self.assertRaises(remotes.RobotError):
                    self.r.press("fios-bluetooth", ["6"])
            self.assertEqual(sent, [35] * tries)

    def test_bluetooth_goes_off_again_after_the_last_button(self):
        was, remotes.QUIET, remotes.GAP = remotes.QUIET, 0.5, 0
        self.addCleanup(setattr, remotes, "QUIET", was)
        on, log = [False], []

        def answer(name, **args):
            if name == "bt.on":
                on[0] = args["on"]
                log.append((args["on"], time.time()))
            return {"on": on[0], "ready": on[0], "paired": int(on[0])}
        self.robot.call = answer
        self.r.press("fios-bluetooth", ["6"])
        time.sleep(0.3)
        self.r.press("fios-bluetooth", ["0"])
        last = time.time()
        time.sleep(0.8)
        self.assertEqual([x[0] for x in log], [True, False])  # not between the two
        self.assertGreater(log[1][1] - last, 0.35)
        self.r.press("motorola-cable", ["6"])
        time.sleep(0.6)
        self.assertEqual(len(log), 2)

    def test_bluetooth_not_connected_says_so(self):
        remotes.BACK = 0.3
        self.addCleanup(setattr, remotes, "BACK", 8)
        self.robot.call = lambda name, **args: {"on": True, "ready": False}
        with self.assertRaisesRegex(ValueError, "infrared"):
            self.r.press("fios-bluetooth", ["6"])

    def test_the_spare_takes_over_when_bluetooth_is_gone(self):
        remotes.BACK = 0.5
        self.addCleanup(setattr, remotes, "BACK", 8)
        state = {"on": True, "ready": False, "paired": 1}
        self.robot.call = lambda name, **args: dict(state)
        took = []
        for _ in range(2):
            started = time.time()
            self.assertEqual(self.r.best("fios-bluetooth", ["exit", "6", "0", "0"]), "motorola-cable")
            took.append(time.time() - started)
        self.assertGreater(took[0], 0.4)
        self.assertLess(took[1], 0.25)  # not waited for again
        self.assertEqual(self.r.best("fios-bluetooth", ["widgets"]), "fios-bluetooth")  # infrared has no such button
        self.assertEqual(self.r.best("motorola-cable", ["6"]), "motorola-cable")
        self.r._gone_at = 0
        threading.Timer(0.2, self.r.cut.set).start()
        with self.assertRaises(ValueError):  # told to stop while waiting: nothing goes out
            self.r.best("fios-bluetooth", ["6"])
        state["ready"] = True  # and back at once
        self.assertEqual(self.r.best("fios-bluetooth", ["6"]), "fios-bluetooth")

    def test_learned_buttons_add_to_the_known_ones(self):
        self.r.save("motorola-cable", {"voice": "9000,4500,560"})
        self.assertIn("ok", self.r.all()["motorola-cable"]["buttons"])
        self.assertEqual(self.r.all()["motorola-cable"]["buttons"]["voice"], "9000,4500,560")
        for device, buttons in (("../x", {"a": "9000,4500,560"}), ("x", {"a": "on"}), ("x", {})):
            with self.assertRaises(ValueError):
                self.r.save(device, buttons)

    def test_learn_ignores_short_noise(self):
        code = ",".join(["500"] * 33)
        call = self.robot.call

        def answer(name, **args):
            call(name, **args)
            if args.get("on"):
                self.r.heard("100,200,300")
                self.r.heard(code)
        self.robot.call = answer
        self.assertEqual(self.r.learn(1), code)
        self.assertEqual(self.robot.calls[-1], ("ir.listen", {"on": False}))
        self.robot.call = call
        self.assertIsNone(self.r.learn(0.2))


class GuideTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.g, self.now = Guide(home.name), time.time()
        self.g.save("verizon-fios", {"505": {"name": "Local Five", "id": "FIVE.us_locals1"}})
        n = self.now
        shows = [["CNN.HD.us2", n - 60, n + 600, "World News", "", "News", "All of it"],
                 ["CNN.HD.us2", n + 600, n + 1200, "Later Show", "", "", ""],
                 ["ESPN.HD.us2", n - 60, n + 600, "NBA Basketball", "", "Sports", "Celtics at Heat"],
                 ["ESPN.HD.us2", n - 900, n - 60, "Old News", "", "News", ""],
                 ["FIVE.us_locals1", n - 60, n + 600, "Movie Night", "", "Movie", ""]]
        self.asked = 0

        def fetch(want):
            self.asked += 1
            return {"at": time.time(), "ids": sorted(want), "shows": shows}
        self.g.fetch = fetch

    def test_find(self):
        self.assertTrue(self.g.find("news")[0].startswith("600 CNN: now until"))
        self.assertEqual(len(self.g.find("news")), 1)
        self.assertTrue(self.g.find("celtics")[0].startswith("570 ESPN"))
        self.assertTrue(self.g.find("movies")[0].startswith("505 Local Five"))
        self.assertEqual(self.g.find("celtics news"), [])
        self.assertEqual(len(self.g.find("", 0)), 3)
        self.assertEqual(self.asked, 1)

    def test_new_channel_means_new_listings(self):
        self.g.find()
        self.g.save("verizon-fios", {"506": {"name": "Six", "id": "SIX.us_locals1"}})
        self.g.find()
        self.assertEqual(self.asked, 2)

    def test_old_listings_are_better_than_none(self):
        self.g.find()

        def fail(want):
            raise OSError
        self.g.fetch = fail
        self.g.save("verizon-fios", {"506": {"name": "Six", "id": "SIX.us_locals1"}})
        self.assertTrue(self.g.find("news"))
        self.assertTrue(self.g.error)

    def test_times(self):
        self.assertEqual(when("20261226050000 -0600"), when("20261226110000 +0000"))

    def test_the_channel_file(self):
        channels = self.g.lineups()["verizon-fios"]["channels"]
        self.assertEqual([channels[n]["name"] for n in ("600", "570", "665")], ["CNN", "ESPN", "HGTV"])
        self.assertGreater(len(self.g.ids()), 180)


class Aim(unittest.TestCase):
    def setUp(self):
        from tools import Tools
        self.t = t = Tools.__new__(Tools)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        t._tv_place = os.path.join(folder.name, "tv_place.json")
        self.at, self.sent = [0, 14], []
        t.robot = type("R", (), {"call": lambda _, name: {"yaw": self.at[0], "pitch": self.at[1]}})()
        t.aim = lambda yaw, pitch: self.at.__setitem__(slice(None), [yaw, pitch])
        t.look = lambda yaw, pitch: self.at.__setitem__(slice(None), [yaw, pitch]) or ["photo", "head"]
        t.stopped = lambda: False
        t.infrared = type("I", (), {"press": lambda _, d, b: self.sent.append((*self.at, b[0])), "needs_aim": lambda _, d: d != "bluetooth",
                                     "best": lambda _, d, b: "box" if d == "lost" else d})()

    def test_each_aim_once_and_a_photo_after_it(self):
        out = self.t.remote_aim("box", "guide", -80, 14, [(0, 68), (0, 60)])
        self.assertEqual(self.sent, [(100, 68, "guide"), (100, 60, "guide")])
        self.assertEqual(out.count("photo"), 3)

    def test_it_reaches_all_around(self):
        self.t.remote_aim("box", "guide", 20, 14, [(0, 68), (15, 68)])
        self.assertIn(tools.FAR, self.t.remote_aim("box", "guide", 0, 14, [(0, 68), (15, 68)]))
        self.assertEqual([s[0] for s in self.sent], [-160, -145, -180, -165])

    def test_it_does_not_guess_where_the_tv_is(self):
        with self.assertRaisesRegex(ValueError, "Find it with look"):
            self.t.remote_press("box", ["6"])
        self.assertEqual((self.sent, self.t.tv_place()), ([], None))

    def test_the_place_where_the_tv_was_seen_is_used_next_time(self):
        self.t._seen(0, -80, 16)
        self.t.remote_press("box", ["6"])
        self.assertEqual((self.at, self.t.tv_place()), ([-80, 16], {"yaw": -80, "pitch": 16}))

    def test_a_blocked_head_does_not_make_it_send_twice(self):
        def blocked(yaw, pitch):
            raise ValueError("Something is in the way of your head.")
        self.t.look = blocked
        self.assertIn("Don't send it again", self.t.remote_press("bluetooth", ["6"], -80, 14)[0])

    def test_after_a_block_it_can_still_look_where_it_points(self):
        from tools import Tools
        now = {"yaw": -144.0, "pitch": 30.0, "moving": False, "blocked": True}
        self.t.robot = type("R", (), {"call": lambda _, name, **a: now})()
        self.assertEqual(Tools.aim(self.t), now)
        with self.assertRaisesRegex(ValueError, "in the way"):
            Tools.aim(self.t, -144, 30)

    def test_bluetooth_does_not_wait_until_the_tv_is_found(self):
        self.assertIn("Sent", self.t.remote_press("bluetooth", ["6"])[0])
        self.assertEqual([x[2] for x in self.sent], ["6"])

    def test_bluetooth_does_not_turn_away(self):
        self.t._seen = lambda wait, yaw, pitch: ["photo"]
        self.t.remote_press("bluetooth", ["6"], -88, 14)
        self.assertEqual(self.sent, [(0, 14, "6")])
        with self.assertRaises(ValueError):
            self.t.remote_aim("bluetooth", "menu", -88, 14)

    def test_without_bluetooth_it_aims_and_uses_infrared(self):
        self.t._seen = lambda wait, yaw, pitch: ["photo"]
        with self.assertRaisesRegex(ValueError, "Bluetooth isn't connected.*Nothing was sent"):
            self.t.remote_press("lost", ["6"])
        out = self.t.remote_press("lost", ["6"], -80, 14)
        self.assertEqual(self.sent, [(100, 68, "6")])
        self.assertIn("infrared", out[0])

    def test_nothing_that_confirms(self):
        with self.assertRaises(ValueError):
            self.t.remote_aim("box", "ok", -88, 14)


if __name__ == "__main__":
    unittest.main()
