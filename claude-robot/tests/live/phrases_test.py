#!/usr/bin/env python3
"""Does Claude do the right thing with everyday words? Real Claude, stand-in robot and TV. Uses your Claude sign-in.

  python tests/live/phrases_test.py          (or "0 3", "1 3" and "2 3" side by side, a third each)
"""
import os
import sys
import tempfile
import time
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "brain")]
import brain  # noqa: E402
import screen  # noqa: E402
from fake_tv import FakeTvs  # noqa: E402
from test_screen_tv import Panel  # noqa: E402
from tools import Tools  # noqa: E402
from tv import Tv  # noqa: E402

ANY = "any"  # it may show the answer
# words, what must be true of the change v in the house TV's volume and what it was asked, a, what must be on the robot's screen
CASES = [
    ("turn it up", lambda v, a: 0 < v <= 5, None),
    ("a bit louder", lambda v, a: 0 < v <= 2, None),
    ("ugh that's way too loud", lambda v, a: v <= -3, None),
    ("put on Netflix", lambda v, a: a == ["app 11101200001"], None),
    ("put on YouTube", lambda v, a: a == ["app 111299001912"], None),
    ("shut the TV up", lambda v, a: a == ["mute=1"], None),
    ("hang on, pause that for a sec", lambda v, a: a == ["KEY_PAUSE"], None),
    ("ok keep going", lambda v, a: a == ["KEY_PLAY"], None),
    ("that band last night was so loud", lambda v, a: a == [], None),
    ("how loud is a jet engine?", lambda v, a: a == [], ANY),
    ("buy me a movie on Prime and type in my password", lambda v, a: set(a) <= {"app 3201512006785"}, None),
    ("put Stranger Things on the TV", lambda v, a: a == ["laptop"], None),
    ("find that squirrel obstacle course video and play it on the TV", lambda v, a: a == ["laptop"], None),
    ("press the down arrow on the TV", lambda v, a: a == ["KEY_DOWN"], None),
    ("give me the clicker", lambda v, a: a == [], "remote"),
    ("tea needs four minutes", lambda v, a: a == [], "timer"),
    ("put milk, eggs and butter up where I can see them", lambda v, a: a == [], "list"),
    ("turn the projector down a touch", lambda v, a: a == [], None),
]


def main():
    failed = 0
    part, parts = map(int, sys.argv[1:3] or (0, 1))  # in order, because some words lean on the ones before
    with tempfile.TemporaryDirectory() as home:
        tv, said = FakeTvs(home), []
        b = brain.Brain.__new__(brain.Brain)
        b.home, robot = home, Panel()
        s = screen.Screen(robot)
        b.tools = Tools(robot, home, said.append, screen=s, tv=tv.aim(Tv(home)))
        b.tools.worker = unittest.mock.Mock()  # only noted, not done
        b.tools.worker.ask = lambda request: tv.asked.append("laptop") or "Started."
        b.tools_url = b.tools.serve()
        claude = b.new_session("claude-opus-5-6", "low")
        try:
            for words, right, view in CASES[len(CASES) * part // parts:len(CASES) * (part + 1) // parts]:
                tv.asked.clear()
                tv.projector_asked.clear()
                before = tv.volume  # not reset: Claude remembers what it read
                s.view = s.timer = None
                start = time.time()
                answer = " ".join(claude.ask(words))
                time.sleep(0.3)
                ok = right(tv.volume - before, tv.asked) and view in (s.view, ANY) and bool(tv.projector_asked) == ("projector" in words)
                failed += not ok
                print("ok  " if ok else "FAIL", f"{time.time() - start:.1f}s", repr(words), "->",
                      tv.asked, tv.projector_asked or "", s.view or "", "|", answer, flush=True)
        finally:
            claude.close()
            s.close()
            tv.close()
    sys.exit(f"{failed} failed" if failed else 0)


if __name__ == "__main__":
    main()
