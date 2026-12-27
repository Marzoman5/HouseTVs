"""Pictures, the TV, the direct line and the Wi-Fi link, with stand-ins. No robot, TV or Claude needed."""
import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "brain")]
try:
    import numpy as np
    from PIL import Image
    import screen
    import tell
    from aiohttp import web
    from line import Line
    from tools import EXTRA, Tools
except ImportError as e:
    raise unittest.SkipTest(f"needs a package: {e}")
from fake_tv import FakeTvs  # noqa: E402
from robot import Robot, RobotError  # noqa: E402
from tv import ACTIONS, APPS, Tv, TvError  # noqa: E402


class Panel:
    """A stand-in robot that only has a screen."""

    def __init__(self):
        self.next, self.shown, self.on, self.rows = np.zeros((240, 320), "<u2"), None, False, 0

    def call(self, command, /, **a):
        if command == "screen.draw":
            rows = np.frombuffer(base64.b64decode(a["rows"]), "<u2").reshape(-1, 320)
            assert len(a["rows"]) <= 8000 and a["y"] + len(rows) <= 240
            self.next[a["y"]:a["y"] + len(rows)] = rows
            self.rows += len(rows)
        elif command == "screen.show":
            self.on = a["on"]
            if a["on"]:
                self.shown = self.next.copy()
        return {}


def wait(test, seconds=3):
    end = time.time() + seconds
    while not test() and time.time() < end:
        time.sleep(0.02)
    return test()


class Pictures(unittest.TestCase):
    def setUp(self):
        self.panel, self.ended, self.pressed = Panel(), [], []
        self.s = screen.Screen(self.panel, self.ended.append, lambda a: self.pressed.append(a) or "ok")
        self.addCleanup(self.s.close)

    def test_colours_are_what_the_robot_expects(self):
        red, green, blue = (Image.new("RGB", (320, 240), c) for c in ((255, 0, 0), (0, 255, 0), (0, 0, 255)))
        self.assertEqual([int(screen.pixels(i)[0, 0]) for i in (red, green, blue)], [0xF800, 0x07E0, 0x001F])

    def test_only_changed_rows_are_sent(self):
        self.s.text("one")
        self.assertEqual(self.panel.rows, 240)
        self.s.text("two")
        self.assertLess(self.panel.rows, 400)
        self.assertTrue((self.panel.shown == screen.pixels(screen.draw_text("two")[0])).all())
        self.panel.next[:] = 0  # the robot restarted
        self.s.reset()
        self.assertTrue(wait(lambda: (self.panel.shown == screen.pixels(screen.draw_text("two")[0])).all()))

    def test_a_web_address_is_shown_whole(self):
        address = "https://example.com/" + "a1b2c3" * 16
        f = screen.font(21)
        self.assertEqual("".join(screen.wrap(address, f, 288)), address)
        self.assertTrue(all(f.getlength(line) <= 288 for line in screen.wrap(address, f, 288)))
        self.assertEqual(self.s.text(address), "Shown.")
        start = time.time()
        self.assertIn("cut off", self.s.text("x" * 1000))
        self.assertLess(time.time() - start, 2)
        self.assertIn("cut off", self.s.list(["word " * 30]))

    def test_a_picture_comes_after_a_failed_try(self):
        real, fail = self.panel.call, [1]

        def call(command, /, **a):
            if fail and command == "screen.draw":
                fail.pop()
                raise RobotError("connection lost")
            return real(command, **a)
        self.panel.call = call
        with self.assertRaises(RobotError):
            self.s.text("late")
        late = screen.pixels(screen.draw_text("late")[0])
        self.assertTrue(wait(lambda: self.panel.on and (self.panel.shown == late).all()))

    def test_a_stroke_shows_the_time_then_the_face(self):
        old, screen.GLANCE = screen.GLANCE, 1
        self.addCleanup(lambda: setattr(screen, "GLANCE", old))
        self.s.glance()
        self.assertTrue(wait(lambda: self.s.view == "clock"))
        self.assertTrue(wait(lambda: self.s.view is None))

    def test_a_stroke_never_replaces_what_is_shown(self):
        self.s.text("reading this")
        self.s.glance()
        time.sleep(0.6)
        self.assertEqual(self.s.view, "text")

    def test_a_stroke_is_silent_and_stops_nothing(self):
        import brain
        b = brain.Brain.__new__(brain.Brain)  # no robot, no Claude
        b.screen, b.inbox, b.done = self.s, queue.Queue(), threading.Event()
        b.speaking = b.stop = False
        b.last_event = 0
        b.on_event("touch.head", {"gesture": "release"})
        time.sleep(0.4)
        self.assertIsNone(self.s.view)
        b.on_event("touch.head", {"gesture": "forward"})
        self.assertTrue(wait(lambda: self.s.view == "clock"))
        self.assertTrue(b.inbox.empty() and not b.stop)
        self.s.clear()
        b.speaking = True
        b.on_event("touch.head", {"gesture": "press"})
        time.sleep(0.4)
        self.assertTrue(not b.stop and self.s.view is None)

    def test_a_timer_is_announced_even_with_no_link(self):
        self.s.start_timer(1, "Tea")
        call, self.panel.call = self.panel.call, lambda *a, **k: (_ for _ in ()).throw(RobotError("not connected"))
        self.assertTrue(wait(lambda: self.ended == ["Tea"]))
        self.panel.call = call

    def test_a_half_sent_picture_is_not_trusted(self):
        self.s.text("one")
        call, left = self.panel.call, [8]

        def failing(*a, **k):
            left[0] -= 1
            if left[0] < 0:
                raise RobotError("not connected")
            return call(*a, **k)
        self.panel.call = failing
        with self.assertRaises(RobotError):
            self.s.text("a much longer text that changes many more rows than the first one did")
        self.panel.call = call
        self.s.text("one")
        self.assertTrue((self.panel.shown == screen.pixels(screen.draw_text("one")[0])).all())

    def test_taps_on_a_slow_tv_do_not_pile_up(self):
        self.s.press = lambda a: (time.sleep(1), self.pressed.append(a), "ok")[-1]
        self.s.remote()
        for _ in range(4):
            self.s.tap(300, 40)
        time.sleep(0.5)
        self.s.tap(300, 10)
        self.assertTrue(wait(lambda: self.s.view is None, 0.9), "Close had to wait for the TV")
        time.sleep(1.5)
        self.assertEqual(self.pressed, ["volume_up"])

    def test_long_text_says_so(self):
        self.assertEqual(self.s.text("Dinner at 6"), "Shown.")
        self.assertIn("cut off", self.s.text("word " * 200))

    def test_timer_ends_behind_other_things(self):
        self.s.start_timer(1, "Tea")
        self.s.text("something else")
        self.assertTrue(wait(lambda: self.ended == ["Tea"]))
        self.assertTrue(self.panel.on)

    def test_time_runs_out_and_the_face_returns(self):
        self.s.text("x", seconds=0.3)
        self.assertTrue(wait(lambda: not self.panel.on))
        self.assertIsNone(self.s.view)

    def test_taps(self):
        self.s.remote()
        self.s.tap(300, 40)
        self.assertTrue(wait(lambda: self.pressed == ["volume_up"]))
        self.assertEqual(self.s.view, "remote")
        self.s.tap(300, 10)
        self.assertTrue(wait(lambda: self.s.view is None))
        self.s.text("hello")
        self.s.tap(5, 5)
        self.assertTrue(wait(lambda: self.s.view is None))
        for row in [row for page in screen.REMOTES for row in page]:
            for _, action in row:
                self.assertIn(action, ACTIONS + APPS + ("more",))
        self.s.remote()
        self.s.tap(300, 220)
        self.s.tap(10, 40)
        self.assertTrue(wait(lambda: self.pressed == ["volume_up", "netflix"]))

    def test_question_buttons(self):
        answers = []
        self.s.question("Is the TV free?", ["Yes", "No"], answers.append)
        self.s.tap(80, 60)  # beside the buttons: nothing
        time.sleep(0.5)
        self.assertEqual((self.s.view, answers), ("question", []))
        self.s.tap(240, 190)
        self.assertTrue(wait(lambda: answers == ["No"] and self.s.view is None))
        self.assertTrue(screen.draw_question("Is anyone watching TV right now? I need it for five minutes.", ["Go ahead", "Not now"])[1])
        self.assertFalse(screen.draw_question("word " * 200, ["Yes", "No"])[1])

    def test_a_picture_of_any_shape(self):
        data = io.BytesIO()
        Image.new("RGB", (50, 400), "white").save(data, "PNG")
        self.s.picture(data.getvalue())
        self.assertEqual(int(self.panel.shown[120, 160]), 0xFFFF)


class Television(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.fake = FakeTvs(home.name)
        self.addCleanup(self.fake.close)
        self.tv = self.fake.aim(Tv(home.name))

    def test_volume_is_read_back(self):
        self.assertEqual(self.tv.press("volume_up", 2), "The volume is now 14.")
        self.assertEqual(self.tv.press("volume_down"), "The volume is now 13.")
        self.assertEqual(self.tv.press("mute", 2), "The TV is muted.")  # twice would undo it
        self.assertEqual(self.tv.press("mute"), "The TV's sound is back on.")
        self.assertEqual(self.fake.asked, ["volume=14", "volume=13", "mute=1", "mute=0"])
        self.fake.volume = 99
        self.assertEqual(self.tv.press("volume_up", 5), "The volume is now 100.")
        self.fake.deaf = True
        with self.assertRaisesRegex(TvError, "did not change"):
            self.tv.press("volume_down")

    def test_buttons_and_apps(self):
        self.tv.press("pause")
        self.tv.press("back", 2)
        self.tv.press("home")
        self.tv.open("youtube")
        self.assertTrue(wait(lambda: len(self.fake.asked) == 5))
        self.assertEqual(self.fake.asked, ["KEY_PAUSE", "KEY_RETURN", "KEY_RETURN", "KEY_HOME", "app 111299001912"])
        with self.assertRaisesRegex(TvError, "isn't installed"):
            self.tv.open("espn")
        self.assertEqual(self.fake.prompts + len(self.fake.projector_asked), 0)

    def test_ok_is_not_pressed_blindly_where_things_are_sold(self):
        self.tv.press_row(["ok", "right", "ok"])
        self.tv.house._in_front = lambda app: False
        self.assertRaises(TvError, self.tv.press_row, ["ok", "right", "ok"])
        self.tv.press_row(["right", "ok"])
        self.tv.press("ok", 5)
        self.assertTrue(wait(lambda: len(self.fake.asked) == 6))

    def test_stop_ends_a_row(self):
        self.tv.house.gap = 0.1
        threading.Timer(0.35, self.tv.house.cut.set).start()
        self.tv.press_row(["down"] * 15)
        self.assertLess(len(self.fake.asked), 8)

    def test_ok_does_not_follow_a_button_that_leaves_netflix(self):
        for leaving in ("home", "back", "exit"):
            self.assertRaises(TvError, self.tv.press_row, [leaving, "right", "ok", "ok"])
        self.assertEqual(self.fake.asked, [])

    def test_stop_before_the_first_button_counts(self):
        reach = self.tv.house.reach
        self.tv.house.reach = lambda *a, **k: (reach(*a, **k), self.tv.house.cut.set())
        self.tv.press_row(["down", "down"])
        self.tv.link("netflix", "80049832")
        self.tv.link("youtube", "jNQXAC9IVRw")
        time.sleep(0.3)
        self.assertEqual(self.fake.asked, [])
        self.tv.house.reach = reach
        self.tv.press("pause")  # an old stop must not block what comes after it
        self.assertTrue(wait(lambda: self.fake.asked == ["KEY_PAUSE"]))

    def test_spelling_on_a_drawn_keyboard(self):
        grid = ["abcdef", "ghijkl", "mnopqr", "stuvwx", "yz1234"]
        self.tv.spell("Hob", grid, "a")
        self.assertTrue(wait(lambda: len(self.fake.asked) == 10))
        self.assertEqual([k[4:] for k in self.fake.asked], ["DOWN", "RIGHT", "ENTER", "DOWN", "RIGHT", "ENTER", "UP", "UP", "LEFT", "ENTER"])
        for wrong in (("a b", grid, "a"), ("a", grid, "9"), ("a", ["ab", "c"], "a"), ("a" * 15, grid, "a")):
            self.assertRaises(TvError, self.tv.spell, *wrong)
        self.tv.house._in_front = lambda app: False
        self.assertRaises(TvError, self.tv.spell, "a", grid, "a")

    def test_holding_a_button(self):
        start = time.time()
        self.tv.hold("right", 0.5)
        self.assertGreater(time.time() - start, 0.5)
        self.assertTrue(wait(lambda: self.fake.asked == ["Press KEY_RIGHT", "Release KEY_RIGHT"]))
        for wrong in (("ok", 1), ("right", 21), ("off", 1)):
            self.assertRaises(TvError, self.tv.hold, *wrong)

    def test_stop_lets_go(self):
        threading.Timer(0.4, self.tv.house.cut.set).start()
        start = time.time()
        self.tv.hold("left", 10)
        self.assertLess(time.time() - start, 2)
        self.assertTrue(wait(lambda: self.fake.asked == ["Press KEY_LEFT", "Release KEY_LEFT"]))

    def test_only_youtube_takes_a_time(self):
        self.tv.link("youtube", "jNQXAC9IVRw", 300)
        self.assertEqual(self.fake.asked, ["link YouTube v=jNQXAC9IVRw&t=300"])
        self.assertRaises(TvError, self.tv.link, "netflix", "80049832", 300)

    def test_stop_between_home_and_the_link(self):
        self.tv.house.gap = 0.1
        threading.Timer(0.4, self.tv.house.cut.set).start()
        self.tv.link("netflix", "80049832")
        time.sleep(0.3)
        self.assertEqual(self.fake.asked, ["KEY_HOME"])

    def test_a_lost_photo_is_not_a_lost_press(self):
        t = Tools.__new__(Tools)
        t.tv_box, t.look = self.tv, unittest.mock.Mock(side_effect=RobotError("gone"))
        self.assertIn("It was sent", t.tv_press(["down"])[0])

    def test_finding_a_title(self):
        self.tv.press_row(["down", "right", "ok"])
        self.tv.type("Our Planet")
        self.tv.link("netflix", "80049832")
        self.tv.link("youtube", "jNQXAC9IVRw")
        self.assertTrue(wait(lambda: len(self.fake.asked) == 7))
        self.assertEqual(self.fake.asked[:4], ["KEY_DOWN", "KEY_RIGHT", "KEY_ENTER", "type Our Planet"])
        self.assertEqual(self.fake.asked[4], "KEY_HOME")  # it is in front, where it would ignore the link
        self.assertRegex(self.fake.asked[5], r"^link 11101200001 m=.*/80049832&")
        self.assertEqual(self.fake.asked[6], "link YouTube v=jNQXAC9IVRw")
        self.assertEqual(self.tv.status()["app_in_front"], "netflix")
        self.assertIn("disney+", self.tv.status()["apps_on_it"])

    def test_nothing_else_gets_through(self):
        for bad in (lambda: self.tv.press("power"), lambda: self.tv.press("volume_up", 6), lambda: self.tv.press("KEY_POWER"), lambda: self.tv.press("source"), lambda: self.tv.press_row(["off"]),
                    lambda: self.tv.press_row(["ok"] * 16), lambda: self.tv.type("a\n"), lambda: self.tv.link("netflix", "1&x=2"),
                    lambda: self.tv.link("hulu", "12345"),
                    lambda: self.tv.open("com.android.settings"), lambda: self.tv.press("mute", tv="__class__")):
            self.assertRaises(TvError, bad)
        self.assertEqual(self.fake.asked, [])

    def test_a_no_is_not_asked_again(self):
        self.fake.pair(house="old")
        self.fake.allow = "no"
        for _ in range(3):
            with self.assertRaisesRegex(TvError, "said no|hasn't allowed"):
                self.tv.press("home")
        self.assertEqual(self.fake.prompts, 1)

    def test_nobody_at_the_tv_can_be_asked_again_soon(self):
        self.fake.pair(house="old")
        self.fake.allow = "nobody"
        with self.assertRaisesRegex(TvError, "Nobody answered"):
            self.tv.press("home")
        self.assertLess(self.tv.house._no_asking_until - time.time(), 31)

    def test_a_late_allow_is_kept_but_the_old_press_is_not_sent(self):
        self.fake.pair(house="old")
        self.fake.allow = "wait"
        with self.assertRaisesRegex(TvError, "press Allow"):
            self.tv.press("home")
        self.fake.allow = "yes"
        self.assertTrue(wait(lambda: os.path.exists(self.tv.house._own_token)))
        self.assertTrue(wait(lambda: self.tv.house._no_asking_until == 0))
        self.assertEqual(self.fake.asked, [])
        self.tv.press("back")
        self.assertTrue(wait(lambda: self.fake.asked == ["KEY_RETURN"]))
        self.assertEqual(self.fake.prompts, 1)

    def test_off_is_said_quickly(self):
        self.tv.house.apps_port = 1  # nothing answers there
        start = time.time()
        with self.assertRaisesRegex(TvError, "off, or not on the network"):
            self.tv.press("volume_up")
        self.assertEqual(self.tv.button("volume_up"), "The TV is off")
        self.assertLess(time.time() - start, 9)

    def test_a_new_address_is_found_and_kept(self):
        config = os.path.join(self.fake.home, "config.json")
        with open(config) as f:
            c = json.load(f)
        with open(config, "w") as f:
            json.dump(c | {"tvIp": "127.0.0.9", "tvMac": "02:00:00:00:00:01"}, f)
        real = self.tv.house._answers
        self.tv.house._answers = lambda ip, wait=1: ip != "127.0.0.9" and real(ip, wait)
        self.tv.house._search = lambda mac: "127.0.0.1" if mac.endswith("01") else None
        self.assertEqual(self.tv.press("volume_up"), "The volume is now 13.")
        self.assertEqual(self.tv.house._moved, "127.0.0.1")

    def test_opening_an_app_wakes_the_tv(self):
        config = os.path.join(self.fake.home, "config.json")
        with open(config) as f:
            c = json.load(f)
        with open(config, "w") as f:
            json.dump(c | {"tvMac": "02:00:00:00:00:01", "broadcastIp": "127.0.0.1"}, f)
        house, news, awake = self.tv.house, [], []
        real, house.news, house._search = house._answers, news.append, lambda mac: None
        house._answers = lambda ip, wait=1: bool(awake) and real(ip, wait)
        house._wake, house.wake_wait = lambda: threading.Timer(1.5, awake.append, [1]).start(), 6
        self.assertIn("wake signal", self.tv.open("netflix"))
        self.assertIn("still waking", self.tv.open("netflix"))
        self.assertTrue(wait(lambda: news, 8))
        self.assertIn("asked to open netflix", news[0])
        self.assertEqual(self.fake.asked, ["app 11101200001"])
        awake.clear()
        house._wake, house.wake_wait = lambda: None, 2
        self.tv.open("netflix")
        self.assertTrue(wait(lambda: len(news) == 2, 6))
        self.assertIn("did not wake up", news[1])

    def test_a_tv_that_was_just_off_is_not_searched_again(self):
        house, searched, on = self.tv.house, [], []
        c = house._config() | {"tvMac": "02:00:00:00:00:01"}
        house._config = lambda: c
        house._search = lambda mac: searched.append(mac)
        real, house._answers = house._answers, lambda ip, wait=1: bool(on) and real(ip, wait)
        for _ in range(3):
            with self.assertRaisesRegex(TvError, "off, or not on the network"):
                self.tv.press("pause")
        self.assertEqual(len(searched), 1)
        on.append(1)  # somebody turned it on: noticed at once
        self.assertEqual(self.tv.press("volume_up"), "The volume is now 13.")

    def test_the_projector_only_when_named(self):
        self.assertIn("already playing", self.tv.press("play", tv="projector"))
        self.tv.press("pause", tv="projector")
        self.tv.press("volume_up", 2, "projector")
        self.assertEqual(self.tv.open("youtube", "projector"), "Opened Youtube on the projector.")
        self.assertEqual(self.fake.projector_asked, [("media", "play_pause"), ("media", "volume_up"), ("media", "volume_up"),
                                                     ("open", "youtube")])
        self.assertEqual(self.tv.status("projector")["app"], "YouTube")
        with self.assertRaisesRegex(TvError, "no app matches"):
            self.tv.open("spotify", "projector")
        self.assertEqual(self.fake.asked, [])

    def test_a_tv_that_is_off(self):
        self.fake.close()
        for tv, words in (("house", "is off, or not on the network"), ("projector", "isn't answering")):
            with self.assertRaisesRegex(TvError, words):
                self.tv.press("mute", tv=tv)
        for bad in (lambda: self.tv.press("home"), lambda: self.tv.open("netflix")):
            with self.assertRaisesRegex(TvError, "is off, or not on the network"):
                bad()
        self.assertEqual(self.tv.button("mute"), "The TV is off")


class DirectLine(unittest.TestCase):
    def setUp(self):
        import brain
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.old, tell.HOME = tell.HOME, home.name
        self.addCleanup(lambda: setattr(tell, "HOME", self.old))
        b = self.b = brain.Brain.__new__(brain.Brain)
        b.home, b.inbox, b.robot, self.said = home.name, queue.Queue(), Panel(), []
        b.say, b.tv = self.said.append, None
        b.screen = screen.Screen(b.robot)
        self.addCleanup(b.screen.close)
        b.tools = Tools(b.robot, home.name, b.say, screen=b.screen)
        b.line = Line(b)

        def loop():
            while (job := b.inbox.get()) is not None:
                self.said.append(job) if isinstance(job, str) else job()
        threading.Thread(target=loop, daemon=True).start()
        self.addCleanup(lambda: b.inbox.put(None))

    def test_commands(self):
        self.b.line.serve()
        self.assertTrue(tell.send(tell.request("say", ["Hi", "Mom"]))["ok"])
        self.assertTrue(tell.send(tell.request("ask", ["Tell a joke"]))["ok"])
        self.assertTrue(wait(lambda: self.said == ["Hi Mom", "Tell a joke"]))
        self.assertTrue(tell.send(tell.request("list", ["To do", "Milk", "Eggs"]))["ok"])
        self.assertEqual(self.b.screen.view, "list")
        self.assertTrue(tell.send(tell.request("timer", ["5m", "Tea"]))["ok"])
        self.assertEqual(self.b.screen.timer[1:], (300, "Tea"))
        self.assertTrue(tell.send(tell.request("do", ["head.move", "yaw=30", "pitch=40"]))["ok"])
        self.b.tv = type("Broken", (), {"press": lambda *a: 1 / 0})()
        for bad in ({"do": "tv", "action": "mute", "times": 1}, {"do": "_init__"}, {"do": "say", "text": 5}, {"do": ["say"]},
                    {"do": "do", "cmd": "sys.token", "args": {}}, {"do": "serve"}, {"do": "_say"}, {}, {"do": "say", "text": ""},
                    {"do": "skill", "name": "nothing"}, {"do": "picture", "path": __file__}):
            self.assertFalse(tell.send(bad)["ok"], bad)
        self.b.line.close()
        self.assertIsNone(tell.send({"do": "clear"}), "a closed line must look closed")

    def test_tv_commands_need_no_robot(self):
        import brain
        import tv
        fake = FakeTvs(tell.HOME)
        self.addCleanup(fake.close)
        real, tv.Tv = tv.Tv, lambda home: fake.aim(real(home))
        self.addCleanup(lambda: setattr(tv, "Tv", real))
        old, brain.Brain = brain.Brain, None  # opening the robot would fail
        self.addCleanup(lambda: setattr(brain, "Brain", old))
        self.assertEqual(tell.alone(tell.request("tv", ["volume_up", "2"]), None)["result"], "The volume is now 14.")
        self.assertTrue(tell.alone(tell.request("tv", ["prime", "video"]), None)["ok"])
        self.assertTrue(tell.alone(tell.request("projector", ["pause"]), None)["ok"])
        self.assertFalse(tell.alone(tell.request("tv", ["power"]), None)["ok"])
        self.assertEqual(fake.asked, ["volume=14", "app 3201512006785"])
        fake.pair(house="old")  # somebody presses Allow after the first try has given up
        fake.allow = "wait"
        threading.Timer(7, setattr, [fake, "allow", "yes"]).start()
        self.assertTrue(tell.alone(tell.request("tv", ["home"]), None)["ok"])
        self.assertTrue(wait(lambda: fake.asked[-1] == "KEY_HOME"))
        self.assertEqual(fake.prompts, 1)

    def test_every_extra_tool_has_a_description(self):
        listed = {t.name: t for t in asyncio.run(self.b.tools.server.list_tools())}
        for name in EXTRA:
            self.assertTrue(listed[name].description, name)
        self.assertEqual(listed["tv"].input_schema["properties"]["times"]["maximum"], 5)


class FakeWifiRobot:
    """The robot's end of link_wifi.cpp, able to drop its client."""

    def __init__(self, token):
        self.token, self.sockets, self.hellos, self.ready = token, [], 0, threading.Event()
        self.first, self.sound, self.refuse = [], [], {}  # first command on each connection; pieces; piece -> refusal
        self.silent = None  # a connection that no longer answers
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.main, daemon=True).start()
        self.ready.wait(5)

    def main(self):
        asyncio.set_event_loop(self.loop)

        async def start():
            app = web.Application()
            app.router.add_get("/body", self.body)
            self.runner = web.AppRunner(app)
            await self.runner.setup()
            site = web.TCPSite(self.runner, "127.0.0.1", 0)
            await site.start()
            self.port = site._server.sockets[0].getsockname()[1]
            self.ready.set()
        self.loop.run_until_complete(start())
        self.loop.run_forever()

    async def body(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"ev": "auth", "nonce": "n"})
        answer = (await ws.receive_json())["auth"]
        if answer != hmac.new(self.token.encode(), b"n", hashlib.sha256).hexdigest():
            await ws.close()
            return ws
        await ws.send_json({"ev": "auth.ok"})
        self.sockets.append(ws)
        count = 0
        async for m in ws:
            if ws is self.silent:
                continue
            m = m.json()
            self.hellos += m["cmd"] == "sys.hello"
            if not count:
                self.first.append(m["cmd"])
            count += 1
            if m["cmd"] == "sound.write":
                piece = base64.b64decode(m["args"]["pcm"])[0]
                if why := self.refuse.pop(piece, None):
                    await ws.send_json({"id": m["id"], "ok": False, "error": why})
                    continue
                self.sound.append(piece)
            await ws.send_json({"id": m["id"], "ok": True, "result": {"cmd": m["cmd"]}})
        return ws

    def drop(self):
        asyncio.run_coroutine_threadsafe(self.sockets[-1].close(), self.loop).result(3)

    def close(self):
        asyncio.run_coroutine_threadsafe(self.runner.cleanup(), self.loop).result(5)
        self.loop.call_soon_threadsafe(self.loop.stop)


class LossyLink:
    """A link that loses one chosen message, and itself with it."""

    def __init__(self, lose=None):
        self.lose, self.box, self.sound, self.dead = lose, queue.Queue(), [], False

    def reopen(self):
        self.box, self.dead = queue.Queue(), False

    def send(self, m):
        piece = base64.b64decode(m["args"]["pcm"])[0] if m["cmd"] == "sound.write" else None
        if not self.dead and self.lose is not None and self.lose in (piece, m["cmd"]):
            self.lose, self.dead = None, True
            threading.Timer(0.02, self.box.put, [None]).start()
        if self.dead:
            return
        if piece is not None:
            self.sound.append(piece)
        threading.Timer(0.01, self.box.put, [{"id": m["id"], "ok": True, "result": {}}]).start()

    def receive(self):
        try:
            m = self.box.get(timeout=0.05)
        except queue.Empty:
            return [], b""
        if m is None:
            raise OSError("dropped")
        return [m], b""

    def close(self):
        pass


class Wifi(unittest.TestCase):
    def setUp(self):
        self.fake = FakeWifiRobot("secret")
        self.addCleanup(self.fake.close)
        self.host = f"127.0.0.1:{self.fake.port}"

    def test_talks_and_comes_back(self):
        with Robot.wifi(self.host, "secret") as robot:
            self.assertEqual(robot.call("head.get"), {"cmd": "head.get"})
            self.fake.drop()
            self.assertTrue(wait(lambda: len(self.fake.sockets) == 2, 6), "it did not reconnect")
            self.assertEqual(robot.call("head.get"), {"cmd": "head.get"})

    def test_a_new_connection_says_hello_first(self):
        back = []
        with Robot.wifi(self.host, "secret", on_back=lambda: back.append(1)) as robot:
            robot._link.drop()
            for _ in range(20):  # others are calling meanwhile
                try:
                    robot.call("head.get")
                except RobotError:
                    pass
                time.sleep(0.1)
            self.assertEqual(self.fake.first, ["sys.hello", "sys.hello"])
            self.assertEqual(back, [1])

    def test_refused_sound_is_sent_again_in_order(self):
        with Robot.wifi(self.host, "secret") as robot:
            why = "say hello first"
            self.fake.refuse = {3: why, 4: why, 5: why}  # as when the robot stopped waiting for us
            robot.play(b"".join(bytes([n]) * 4800 for n in range(10)))
            self.assertEqual(self.fake.sound, list(range(10)))

    def test_speech_goes_on_after_a_slow_reconnect(self):
        with Robot.wifi(self.host, "secret") as robot:
            real, tries = robot._link.reopen, []

            def slow():
                tries.append(1)
                if len(tries) < 7:
                    raise OSError("still gone")
                real()
            robot._link.reopen = slow
            threading.Timer(1, robot._link.drop).start()
            robot.play(b"".join(bytes([n]) * 4800 for n in range(80)))
            heard = self.fake.sound
            self.assertEqual(sorted(set(heard)), list(range(80)), "a piece is missing")
            self.assertLessEqual(len(heard), 83, "more than the three on their way were repeated")

    def test_speech_stays_in_order_when_a_piece_is_lost(self):
        link = LossyLink(lose=45)
        with Robot(link) as robot:
            robot.play(b"".join(bytes([n]) * 4800 for n in range(60)))
        self.assertEqual(link.sound, list(range(60)))

    def test_two_losses_with_an_unread_answer(self):
        with Robot(LossyLink()) as robot:
            started = robot._start("head.get", {})
            time.sleep(0.2)  # answered, but nobody has read it
            both = threading.Thread(target=lambda: (robot._lost("one"), robot._lost("two")), daemon=True)
            both.start()
            both.join(2)
            self.assertFalse(both.is_alive(), "it waits forever")
            self.assertTrue(robot._reply(started)["ok"])

    def test_a_harmless_command_survives_a_lost_connection(self):
        link = LossyLink()
        with Robot(link) as robot:
            link.lose = "lights.set"
            self.assertEqual(robot.call("lights.set", r=1), {})
            link.lose = "ir.send"  # twice could do something twice
            with self.assertRaisesRegex(RobotError, "connection lost"):
                robot.call("ir.send")

    def test_a_stalled_connection_is_replaced(self):
        with Robot.wifi(self.host, "secret") as robot:
            self.fake.silent = self.fake.sockets[0]  # still open, but nothing comes back
            self.assertTrue(wait(lambda: len(self.fake.sockets) == 2, 12), "it did not reconnect")
            self.assertEqual(robot.call("head.get"), {"cmd": "head.get"})
            time.sleep(3)
            self.assertEqual(len(self.fake.sockets), 2, "one stall must not cause two reconnects")

    def test_a_wrong_secret_is_refused(self):
        with self.assertRaises((RobotError, OSError)):
            Robot.wifi(self.host, "guess")


if __name__ == "__main__":
    unittest.main()
