#!/usr/bin/env python3
"""One command to make the robot say, do or show something, from this PC only.

  python brain/tell.py say "Hi Mom"                 exactly these words
  python brain/tell.py ask "Tell Mom a joke"        Claude decides what to say and do
  python brain/tell.py show "Dinner at 6"           text on its screen
  python brain/tell.py list "To do" Milk Eggs       a title, then up to 6 items
  python brain/tell.py picture photo.jpg            a picture file from this PC
  python brain/tell.py timer 5m Tea                 also 90s or 1h
  python brain/tell.py remote                       TV buttons on its screen
  python brain/tell.py clear                        back to its face
  python brain/tell.py do head.move yaw=30 pitch=40 one command from docs/COMMANDS.md
  python brain/tell.py skill sunrise                a trick it knows
  python brain/tell.py tv volume_up 2               the house TV; an app: tv youtube
  python brain/tell.py projector pause              the same for the projector

If the brain is running, it does it. If not, this opens the robot's USB port itself and closes it afterwards.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(os.path.expanduser("~"), ".stackchan")


def seconds(text):
    m = re.fullmatch(r"(\d+)\s*(s|m|h)?", text)
    if not m:
        sys.exit("A time looks like 90s, 5m or 1h.")
    return int(m[1]) * {"s": 1, "m": 60, "h": 3600}[m[2] or "s"]


def value(text):
    return {"true": True, "false": False}.get(text, int(text) if re.fullmatch(r"-?\d+", text) else text)


def request(what, words):
    """Turn the command line into the message the brain understands."""
    need = {"say": 1, "ask": 1, "show": 1, "list": 2, "picture": 1, "timer": 1, "do": 1, "skill": 1, "tv": 1, "projector": 1}
    if len(words) < need.get(what, 0):
        sys.exit(f"{what} needs more. See python brain/tell.py --help")
    if what in ("say", "ask", "show"):
        return {"do": what, "text": " ".join(words)}
    if what == "list":
        return {"do": what, "title": words[0], "items": words[1:]}
    if what == "picture":
        return {"do": what, "path": os.path.abspath(words[0])}
    if what == "timer":
        return {"do": what, "seconds": seconds(words[0]), "label": " ".join(words[1:]) or "Timer"}
    if what == "do":
        if not all("=" in w for w in words[1:]):
            sys.exit("Arguments look like yaw=30")
        return {"do": what, "cmd": words[0], "args": {k: value(v) for k, v in (w.split("=", 1) for w in words[1:])}}
    if what == "skill":
        return {"do": what, "name": words[0]}
    if what in ("tv", "projector"):
        times = words.pop() if words[-1].isdigit() else 1
        return {"do": "tv", "tv": "house" if what == "tv" else what, "action": " ".join(words), "times": int(times)}
    return {"do": what}


def send(message):
    """Give it to the running brain. None if no brain is running."""
    try:
        with open(os.path.join(HOME, "line.json"), encoding="utf-8") as f:
            url = json.load(f)["url"]
        with urllib.request.urlopen(urllib.request.Request(url, json.dumps(message).encode()), timeout=90) as r:
            return json.load(r)
    except TimeoutError:
        return {"ok": False, "error": "the brain took too long"}
    except urllib.error.HTTPError:
        return {"ok": False, "error": "that was too long, or the brain restarted just now; try again"}
    except (OSError, ValueError, KeyError) as e:
        if isinstance(getattr(e, "reason", None), TimeoutError):
            return {"ok": False, "error": "the brain took too long"}
        return None


def alone(message, port):
    from line import Line
    from robot import RobotError
    if message["do"] == "tv":  # no robot needed
        from tv import Tv
        tv = Tv(HOME)
        line = Line(SimpleNamespace(home=HOME, tv=tv))
        news = []
        tv.house.news = news.append
        reply = line.act(message)
        if tv.house._waking:
            print(reply["result"], flush=True)
            while tv.house._waking:
                time.sleep(0.2)
            return {"ok": "was asked to open" in news[-1], "result": news[-1], "error": news[-1]}
        if not reply["ok"] and tv.house._talking and not tv.house._talking.is_set():
            print("If the TV shows an Allow question, press Allow with its remote. Waiting...", flush=True)
            if tv.house.wait_for_allow():
                reply = line.act(message)
        return reply
    from brain import Brain
    try:
        brain = Brain(port, "quiet")
    except (RobotError, OSError) as e:
        return {"ok": False, "error": f"can't reach the robot ({e}). If its brain is just starting, wait for \"ready\"."}
    try:
        threading.Thread(target=brain.run, daemon=True).start()
        reply = brain.line.act(message)
        if message["do"] == "ask":
            time.sleep(1)
        while brain.busy() or brain.screen.view or brain.screen.timer:  # leaving would put the face back
            time.sleep(0.2)
        return reply
    finally:
        brain.close()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["say", "ask", "show", "list", "picture", "timer", "remote", "clear", "do", "skill", "tv", "projector"])
    p.add_argument("words", nargs="*")
    p.add_argument("--port", help="USB port, if it can't be found by itself")
    a, extra = p.parse_known_args()
    message = request(a.what, a.words + extra)
    reply = send(message) or alone(message, a.port)
    if not reply["ok"]:
        sys.exit(f"Not done: {reply['error']}")
    print(reply["result"])


if __name__ == "__main__":
    main()
