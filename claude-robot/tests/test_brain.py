"""The brain's parts, with a stand-in robot. No robot and no Claude needed."""
import asyncio
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain"))
try:
    from tools import INTERNAL, Tools
except ImportError as e:
    raise unittest.SkipTest(f"needs the mcp package: {e}")


class FakeRobot:
    def __init__(self):
        self.calls = []

    def call(self, command, /, **args):
        self.calls.append((command, args))
        return {}


class ToolList(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.robot, self.said = FakeRobot(), []
        self.tools = Tools(self.robot, self.home.name, self.said.append)

    def test_limits_reach_claude(self):
        listed = {t.name: t for t in asyncio.run(self.tools.server.list_tools())}
        self.assertEqual(set(listed), self.tools.names)
        yaw = listed["head_move"].input_schema["properties"]["yaw"]
        self.assertEqual((yaw["minimum"], yaw["maximum"]), (-180, 180))
        self.assertEqual(sorted(listed["head_move"].input_schema["required"]), ["pitch", "yaw"])

    def test_claude_is_told_why_a_tool_failed(self):
        from robot import RobotError
        from tv import TvOff

        class OffTv:
            def press(self, *_):
                raise TvOff("The house TV is off.")
        self.tools.tv_box = OffTv()

        def broken(command, /, **args):
            raise RobotError("the neck motors do not answer")
        self.robot.call = broken
        for tool, args, why in (("tv", {"action": "pause"}, "The house TV is off."), ("head_move", {"yaw": 0, "pitch": 30}, "neck motors do not"),
                                ("run_skill", {"name": "x"}, "no such skill")):
            with self.assertRaisesRegex(Exception, why):
                asyncio.run(self.tools.server.call_tool(tool, args))

    def test_private_commands_are_not_tools(self):
        self.assertIn("sys.token", INTERNAL)
        self.assertFalse({n.replace(".", "_") for n in INTERNAL} & self.tools.names)

    def test_a_skill_is_saved_and_run(self):
        self.tools.save_skill("nod", "Nod once", [{"cmd": "head.move", "args": {"yaw": 0, "pitch": 30}},
                                                  {"wait_ms": 1}, {"say": "Yes"}])
        self.tools.run_skill("nod")
        self.assertEqual(self.robot.calls, [("head.move", {"yaw": 0, "pitch": 30})])
        self.assertEqual(self.said, ["Yes"])

    def test_bad_skills_are_refused(self):
        for steps in ([], [{"cmd": "sys.token"}], [{"cmd": "sys.reboot"}], [{"python": "print()"}],
                      [{"wait_ms": 10001}], [{"wait_ms": 10000}] * 7, [{"say": "x"}] * 41):
            with self.assertRaises(ValueError, msg=str(steps)[:60]):
                self.tools.save_skill("bad", "", steps)
        with self.assertRaises(ValueError):
            self.tools.save_skill("../x", "", [{"say": "x"}])

    def test_a_touch_stops_a_skill(self):
        self.tools.save_skill("talk", "", [{"say": "one"}, {"say": "two"}])
        self.tools.stopped = lambda: len(self.said) == 1
        self.tools.run_skill("talk")
        self.assertEqual(self.said, ["one"])

    def test_memory(self):
        self.tools.remember("Likes tea")
        self.tools.remember("Has a cat")
        self.tools.forget("tea")
        self.assertEqual(self.tools.memory(), ["Has a cat"])


class Alive(unittest.TestCase):
    """The brain without its parts: only the loop, the lock and the wake word."""

    def setUp(self):
        import brain
        self.module, self.b = brain, brain.Brain.__new__(brain.Brain)
        self.b.stop, self.b.mode = False, "typed"

    def test_wake_word(self):
        for text, wakes in (("Claude, hello", 1), ("Hey cloud, hi", 1), ("Cloud what time is it", 1),
                            ("put it in the cloud", 0), ("the meeting moved", 0)):
            self.assertEqual(self.module.spoken_to(text), bool(wakes), text)

    def test_only_what_is_said_to_it(self):
        for text in ("Hey Claude", "Claude is it raining?", "Wait, hey Claude.", "Okay Claude, turn it up", "Turn it up, Claude.",
                     "Can you hey Claude stop", "Um, Claude, what's on?"):
            self.assertTrue(self.module.spoken_to(text), text)
        for text in ("Oh, it's checking it. We got it.", "Good view.", "Claude is working on it", "I think Claude can do that",
                     "No worries, but I'm not going to need to press them.", "Claude's doing it now", "Yes.", ""):
            self.assertFalse(self.module.spoken_to(text), text)

    def test_the_request_is_the_sentence_after_the_name(self):
        import brain
        for text, request in (("Dinner is ready. Hey Claude, put on CNN. Pass the salt.", "put on CNN."),
                              ("Hey, Claude. What is the capital of Australia? I don't know.", "What is the capital of Australia?"),
                              ("Yeah, watch this. Hey, Claude.", ""), ("Hey Claude, put", ""), ("Dinner is ready.", ""),
                              ("Hey Claude, what is the... capital of Portugal?", "what is the capital of Portugal?"),
                              ("Hey Claude, turn on...", "turn on...")):
            self.assertEqual(brain.request_in(text), request)

    def test_a_sentence_that_is_finished(self):
        import brain
        for a, b, same in (("play Thunderbolts on Disney Plus.", "play Thunderbolts on Disney+", True),
                           ("who won the game last night?", "you won the game last night.", True),
                           ("how tall is the Eiffel?", "how tall is the Eiffel Tower?", False),
                           ("turn it up", "turn it down", False), ("put on CNN", "put on ESPN", False)):
            self.assertEqual(brain.same_words(a, b), same, (a, b))

    def test_the_priming_words_are_never_a_request(self):
        import speech
        for text, left in ((speech.PROMPT, ""), ("Hey Claude, polish the trombone. Hey Claude, put on CNN.", "Hey Claude, put on CNN."),
                           ("Hey Claude, open Netflix.", "Hey Claude, open Netflix.")):
            self.assertEqual(speech.ECHO.sub("", text).strip(), left)

    def test_an_error_does_not_leave_it_deaf(self):
        import brain
        b, calls = brain.Brain.__new__(brain.Brain), []
        b.ears = type("E", (), {"repair": lambda *_: calls.append("repair")})()

        def follow():
            calls.append("follow")
            if calls.count("follow") > 1:
                raise SystemExit
            raise RuntimeError("CUDA failed")
        b.follow = follow
        with self.assertRaises(SystemExit):
            b.listen()
        self.assertEqual(calls, ["follow", "repair", "follow"])

    def test_silencing_the_voice_does_not_stop_a_job(self):
        import types
        import brain
        b = brain.Brain.__new__(brain.Brain)
        b.stop, b.laptop = True, types.SimpleNamespace(running=True)
        self.assertFalse(b.stopped())
        b.laptop.running = False
        self.assertTrue(b.stopped())

    def test_a_low_battery_is_said_once_per_step(self):
        import power
        b = power.Battery()
        told = [p for p, charging in ((21, 0), (20, 0), (20, 0), (15, 0), (8, 0), (7, 0), (6, 0), (5, 1), (60, 1), (60, 1), (19, 0), (19, 0), (18, 0))
                if b.low(p, charging)]
        self.assertEqual(told, [20, 7, 19])
        b = power.Battery()
        self.assertFalse(any(b.low(p, False) for p in (50, 5, 50, None, 5, 50)))  # a dip, or a reading that failed
        b = power.Battery()
        self.assertEqual([b.low(5, False) for _ in range(3)], [False, True, False])  # started when nearly empty: one warning

    def test_both_batteries_are_watched(self):
        import power
        real, said, states = power.laptop, [], [{"battery": 12, "charging": False}] * 3
        self.addCleanup(setattr, power, "laptop", real)
        power.laptop = lambda: (20, False)

        class R:
            def call(self, command):
                if len(states) == 1:
                    raise SystemExit
                return states.pop()
        with self.assertRaises(SystemExit):
            power.watch(R(), said.append, every=0)
        self.assertEqual(len(said), 2)
        self.assertIn("laptop is at 20 percent", said[0])
        self.assertIn("My battery is at 12 percent", said[1])

    def test_the_log_has_times(self):
        import io
        import brain
        out = io.StringIO()
        log = brain.Dated(out)
        print("one", "two", file=log)
        print("three", file=log, flush=True)
        self.assertRegex(out.getvalue(), r"^\d\d-\d\d \d\d:\d\d:\d\d one two\n\d\d-\d\d \d\d:\d\d:\d\d three\n$")

    def test_the_volume_is_always_set(self):
        import brain
        b, calls = brain.Brain.__new__(brain.Brain), {}
        b.screen, b.mode, b.robot = None, "voice", type("R", (), {"call": lambda self, c, **k: calls.update({c: k})})()
        b.senses_on()
        self.assertGreater(calls["sound.volume"]["level"], 50)

    def test_its_own_voice_is_taken_out(self):
        import numpy as np
        import speech
        rng, rate = np.random.default_rng(1), speech.RATE
        said = np.convolve(rng.normal(size=5 * rate), np.ones(8) / 8, "same") * 4000
        echo = np.convolve(said, [0, 0, 1.5, 0.5, -0.3])[:5 * rate]
        other = np.zeros(5 * rate)
        other[4 * rate:] = np.sin(np.arange(rate) / 9) * 600
        own, heard, left = speech.OwnVoice(), (echo + other).astype(np.int16), []
        for i in range(0, 5 * rate, 960):  # as it comes from the robot
            left.append(own.remove(heard[i:i + 960], said[i:i + 960].astype(np.int16)))
        left = np.concatenate(left).astype(float)
        self.assertLess(np.std(left[2 * rate:4 * rate]), np.std(echo[2 * rate:4 * rate]) / 10)
        self.assertGreater(np.corrcoef(left[4 * rate + 2400:], other[4 * rate + 2400:])[0, 1], 0.9)
        silent = own.remove(np.full(9600, 100, np.int16), np.zeros(9600, np.int16))
        self.assertTrue((silent[-960:] == 100).all())  # with the speaker quiet nothing is touched

    def test_a_misheard_name_gets_a_second_hearing(self):
        import brain
        for text in ("Hey Clark, what is on tonight?", "Play Quad, open Netflix.", "Claude, stop"):
            self.assertTrue(brain.MAYBE.search(text), text)
        for text in ("Dinner is ready.", "Can you pass the good plates?", "Hey, you made it!"):
            self.assertFalse(brain.MAYBE.search(text), text)

    def test_a_tv_that_talks_over_a_request_is_not_the_request(self):
        import queue
        import brain
        tv = "He has been great for this team all season."
        for so_far, sure, asked in ((["Hey Claude, open Netflix"], True, ["Hey Claude, open Netflix"]), ([], True, ["Say that again?"]), ([], False, [])):
            steps = iter(["call", *so_far, "end"])

            class Ears:
                now = None

                def feed(self, _):
                    self.now = next(steps, None)
                    if self.now is None:
                        raise EOFError
                    return b"x" * 24000 if self.now == "end" else None

                def peek(self):
                    return self.now if self.now == "call" else None

                def so_far(self):
                    return self.now
                text = staticmethod(lambda sound, quick=False: tv if isinstance(sound, bytes) else sound)
                start_here = reset = lambda self: None
            b = brain.Brain.__new__(brain.Brain)
            b.sound = type("Q", (), {"get": lambda _: b"", "empty": lambda _: True, "qsize": lambda _: 0})()
            b.inbox, b.ears, b.speaking, b.question, b.laptop = queue.Queue(), Ears(), False, None, None
            b.called = b.last_spoke = 0.0
            b.last_said, b.choices, b.with_person = "", (), False
            b.named_in, b.show_listening = (lambda sound: sound == "call"), (lambda on: None)
            Ears.sure = lambda self, _, answer=sure: answer
            with self.assertRaises(EOFError):
                b.follow()
            got = [b.inbox.get() for _ in range(b.inbox.qsize())]
            self.assertEqual(len(got), len(asked))
            for g, want in zip(got, asked):
                self.assertIn(want, g)

    def test_a_request_with_a_second_call_behind_it_is_not_lost(self):
        import brain
        self.assertFalse(brain.only_called("Hey Claude, play Thunderbolts on Disney Plus. Hey, Claude."))
        self.assertTrue(brain.only_called("Yeah, watch this. Hey, Claude."))
        self.assertTrue(brain.only_called("Hey Claude. Hey Claude."))

    def test_a_call_waits_for_the_rest(self):
        for text in ("Hey Claude", "Claude?", "Yeah, watch this. Hey, Claude.", "Okay, now mine. Hey, Claude!", "Hey Clyde."):
            self.assertTrue(self.module.spoken_to(text) and self.module.only_called(text), text)
        for text in ("Turn it up, Claude.", "Hey Claude, what time is it?", "Hey Claude. Put on CNN.", "Watch this."):
            self.assertFalse(self.module.only_called(text), text)

    def test_yes_needs_no_name_only_after_a_question(self):
        import time
        b = self.b
        b.with_person, b.last_spoke, b.last_said = True, time.time(), "I can put on the news. Shall I?"
        for text, counts in (("Yes.", 1), ("Yeah, go ahead", 1), ("No thanks", 1), ("Good view.", 0), ("yes that was a great game last night", 0)):
            self.assertEqual(b.is_answer(text), bool(counts), text)
        b.last_said = "The news is on."
        self.assertFalse(b.is_answer("Yes."))
        b.last_said, b.last_spoke = "Shall I?", time.time() - 60
        self.assertFalse(b.is_answer("Yes."))

    def test_an_error_does_not_end_it(self):
        import queue
        done = []

        def think(text):
            done.append(text)
            if text == "bad":
                raise RuntimeError("rate limit")

        b = self.b
        b.inbox, b.robot, b.think, b.senses_on = queue.Queue(), FakeRobot(), think, lambda: None
        b.claude, b.line = object(), type("Line", (), {"serve": lambda self: None})()
        b.read_keys, b.recover = lambda: None, lambda: done.append("recovered")
        for text in ("bad", "good", None):
            b.inbox.put(text)
        b.run()
        self.assertEqual(done, ["bad", "recovered", "good"])

    def test_one_voice_at_a_time(self):
        import threading
        import time
        now, most = [0], [0]

        def speak(text):
            now[0] += 1
            most[0] = max(most[0], now[0])
            time.sleep(0.02)
            now[0] -= 1

        self.b.mouth, self.b._say = threading.Lock(), speak
        threads = [threading.Thread(target=self.b.say, args=("x",)) for _ in range(5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(most, [1])


if __name__ == "__main__":
    unittest.main()
