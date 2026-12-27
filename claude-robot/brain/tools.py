"""What Claude can do with the robot, offered over MCP on this PC only.

Every robot command in protocol/commands.json becomes a tool by itself, except those in INTERNAL.
On top of that come the functions in EXTRA: seeing, memory, skills, the screen and the TV.
A skill is a list of robot commands, never code, so the robot's limits also apply to skills.
"""
import functools
import inspect
import json
import os
import re
import secrets
import socket
import threading
import time
from typing import Annotated, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from assistant import Assistant
from guide import Guide
from panorama import panorama
from remotes import MOST as PRESSES, Remotes
from robot import RobotError
from tv import ACTIONS, APPS, BUTTONS, HOLDS, LINKS, LONGEST, MOST, ROW, TVS, TvError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INTERNAL = {"sys.hello", "sys.beat", "sys.token", "sys.reboot", "sys.off", "face.mouth", "face.snapshot", "sound.write",
            "screen.draw", "screen.show", "mic.start", "mic.stop", "camera.photo", "ir.send", "ir.raw", "ir.listen", "nfc.listen"}
FAR = ("If the screen didn't change as asked, your light didn't arrive. It is weak: it reached a cable box when the TV filled two thirds of a "
       "photo's width, not when it filled half. Does it fill half of this photo or less? Then don't try again: say now that you must be put closer, "
       "about 2 metres from the TV. Otherwise stop after two misses and ask the same. A change you didn't ask for is a person with the real remote.")
NECK = 180  # degrees to each side: a full circle, always turned by way of the front

EXTRA = ("look", "remember", "forget", "save_skill", "run_skill", "show_text", "show_list", "show_photo", "start_timer",
         "stop_timer", "ask", "show_remote", "clear_screen", "tv", "tv_open", "tv_status", "tv_press", "tv_hold", "tv_type", "tv_spell", "tv_link", "group_photo", "look_around",
         "whats_on", "save_channels", "remotes", "remote_press", "remote_aim", "remote_learn", "remote_save",
         "laptop", "laptop_stop")
TV_HANDS = {"tv", "tv_open", "tv_press", "tv_hold", "tv_type", "tv_spell", "tv_link", "remote_press", "cable_channel"}  # these change what the TV does
MAX_STEPS, MAX_SECONDS = 40, 60
Yaw = Annotated[int | None, Field(ge=-NECK, le=NECK)]
Pitch = Annotated[int | None, Field(ge=5, le=85)]
Side = Annotated[int, Field(ge=-60, le=60)]
Tilt = Annotated[int, Field(ge=40, le=85)]
Seconds = Annotated[int, Field(ge=5, le=600)]


def load_commands():
    with open(os.path.join(ROOT, "protocol", "commands.json"), encoding="utf-8") as f:
        return {c["name"]: c for c in json.load(f)["commands"]}


def saying_why(tool):
    """The MCP library keeps the text of any error but its own from Claude, who then only knows that it failed, not why."""
    @functools.wraps(tool)
    def run(*args, **given):
        try:
            return tool(*args, **given)
        except (RobotError, TvError, ValueError, OSError) as e:
            raise ToolError(str(e)) from e
    return run


def _parameter(arg):
    kind = arg["type"]
    if kind == "enum":
        hint = Literal[tuple(arg["options"])]
    elif kind == "int":
        hint = Annotated[int, Field(ge=arg["min"], le=arg["max"])]
    else:
        hint = {"bool": bool, "string": str}[kind]
    default = arg.get("default", inspect.Parameter.empty)
    return inspect.Parameter(arg["name"], inspect.Parameter.KEYWORD_ONLY, default=default, annotation=hint)


class Tools:
    def __init__(self, robot, home, say, stopped=lambda: False, screen=None, tv=None, show=None):
        self.robot, self.home, self.say, self.stopped = robot, home, say, stopped
        self.screen, self.tv_box, self.show = screen, tv, show
        self.worker = self.ask_person = None  # set by the brain
        self.guide, self.infrared = Guide(home), Remotes(robot, home)
        self.commands = load_commands()
        self.public = [n for n in self.commands if n not in INTERNAL]
        self._memory = os.path.join(home, "memory.json")
        self._tv_place = os.path.join(home, "tv_place.json")
        self._skills = os.path.join(home, "skills.json")
        self.server = MCPServer("robot", log_level="WARNING")
        for name in self.public:
            self._add(name)
        self.google = Assistant(home)
        extra = EXTRA + (("cable_channel",) if self.google.ready() else ())
        for name in extra:
            self.server.add_tool(saying_why(getattr(self, name)), structured_output=False)
        self.names = {n.replace(".", "_") for n in self.public} | set(extra)

    def _add(self, name):
        spec = self.commands[name]

        def run(**args):
            return json.dumps(self.robot.call(name, **args))

        run.__name__ = name.replace(".", "_")
        run.__signature__ = inspect.Signature([_parameter(a) for a in spec["args"]], return_annotation=str)
        run.__annotations__ = {p.name: p.annotation for p in run.__signature__.parameters.values()} | {"return": str}
        self.server.add_tool(saying_why(run), description=spec["doc"], structured_output=False)

    # ---- extra tools ----

    def look(self, yaw: Yaw = None, pitch: Pitch = None) -> list:
        """See through the camera in your head: one photo. Give yaw and pitch to turn the head there first; without them you
        see where it points now. A photo is about 50 degrees wide and 37 high. To bring something from the right edge to the
        middle, add 25 to yaw; from the top edge to the middle, add 18 to pitch. Look again until what matters is whole and in
        the middle. Small print can't be read."""
        at = self.aim(yaw, pitch)
        return [Image(data=self.robot.photo(quality=90), format="jpeg"), f"Head at yaw {at['yaw']:.0f}, pitch {at['pitch']:.0f}."]

    def look_around(self, pitch: Annotated[int, Field(ge=5, le=85)] = 18, behind: bool = False) -> list:
        """Find something, such as the TV or people, when you don't know where it is: one wide picture of everything from your left
        to your right, with the yaw written along the bottom. Read the yaw under the middle of the thing and use it. Takes about 15 seconds,
        far less than several looks. Pitch 18 suits a TV, 35 people. behind: the whole circle, in about 30
        seconds, when it isn't in the first picture."""
        stops, shots = list(range(-160, 161, 40)) if behind else [-80, -40, 0, 40, 80], []
        if self.robot.call("head.get")["yaw"] > 0:
            stops.reverse()  # start at the nearer end
        for yaw in stops:
            if self.stopped():
                break
            at = self.aim(yaw, pitch)
            shots.append((at["yaw"], self.robot.photo(quality=80)))
        if not shots:
            return ["Stopped."]
        return [Image(data=panorama(shots, 180) if behind else panorama(shots), format="jpeg"), f"Pitch {pitch}."]

    def aim(self, yaw=None, pitch=None):
        """Turn the head if asked, wait until it is still, and return where it really is."""
        at = self.robot.call("head.get")
        asked = yaw is not None or pitch is not None
        if asked:
            yaw, pitch = (round(at["yaw"]) if yaw is None else yaw, round(at["pitch"]) if pitch is None else pitch)
            if abs(at["yaw"] - yaw) > 4 or abs(at["pitch"] - pitch) > 4:
                self.robot.call("head.move", yaw=max(-NECK, min(NECK, yaw)), pitch=max(5, min(85, pitch)), speed=120)
                time.sleep(0.3)
        end = time.time() + 14  # half a turn takes 5 seconds, from one end to the other 10
        last = None
        while time.time() < end:  # "moving" alone goes out for a moment on the way, so it must also be there or have stopped
            now = self.robot.call("head.get")
            there = not asked or abs(now["yaw"] - yaw) <= 5 and abs(now["pitch"] - pitch) <= 5
            if not now["moving"] and (there or last and time.time() > end - 4 and abs(now["yaw"] - last["yaw"]) + abs(now["pitch"] - last["pitch"]) < 0.5):
                break
            last = now
            time.sleep(0.15)
        if asked and now.get("blocked"):  # without a turn it can see as well as ever
            raise ValueError("Something is in the way of your head, so it stopped. Ask the person to free it, or the cable.")
        return now

    def light_to(self, yaw, tilt=68, side=0):
        """Point the infrared light, in the back of the head, at what is seen at this yaw."""
        self.aim((yaw + 180 + side + 180) % 360 - 180, tilt)
        time.sleep(0.4)  # the beam is narrow and the head still settles

    def remember(self, fact: str) -> str:
        """Keep one short fact for later days. Never keep passwords, card numbers or other secrets."""
        facts = self.memory()
        facts.append(fact[:600])
        self._save(self._memory, facts[-200:])
        return "Remembered."

    def forget(self, containing: str) -> str:
        """Delete every remembered fact that contains this text."""
        facts = self.memory()
        keep = [f for f in facts if containing.lower() not in f.lower()]
        self._save(self._memory, keep)
        return f"Forgot {len(facts) - len(keep)}."

    def save_skill(self, name: str, description: str, steps: list[dict]) -> str:
        """Teach yourself a new skill: a routine you can run by name from now on.

        Each step is {"cmd": "head.move", "args": {...}}, {"wait_ms": 500} or {"say": "text"}.
        Commands are the robot tools, written with a dot. Saving an existing name replaces it.
        """
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", name):
            raise ValueError("name: lowercase letters, digits and _ only")
        self.check(steps)
        skills = self.skills()
        skills[name] = {"description": description[:200], "steps": steps}
        self._save(self._skills, skills)
        return f"Saved {name}. Run it with run_skill."

    def run_skill(self, name: str) -> str:
        """Run a skill you saved."""
        skill = self.skills().get(name)
        if not skill:
            raise ValueError("no such skill; you have: " + (", ".join(self.skills()) or "none"))
        self.check(skill["steps"])
        for step in skill["steps"]:
            if self.stopped():
                return "It was stopped."
            if "cmd" in step:
                self.robot.call(step["cmd"], **step.get("args", {}))
            elif "wait_ms" in step:
                time.sleep(step["wait_ms"] / 1000)
            else:
                self.say(step["say"])
        return "Done."

    # ---- the screen: each of these covers the face until the time is up or someone taps it ----

    def show_text(self, text: Annotated[str, Field(max_length=300)], title: str = "", seconds: Seconds = 30) -> str:
        """Show words on your screen, as big as fits: an address, a number, a recipe step. No emoji."""
        return self.screen.text(text, title, seconds)

    def show_list(self, items: Annotated[list[str], Field(min_length=1, max_length=6)], title: str = "",
                  seconds: Seconds = 60) -> str:
        """Show a short list on your screen, a few words each."""
        return self.screen.list(items, title, seconds)

    def show_photo(self, seconds: Seconds = 30) -> str:
        """Take a photo and show it on your screen."""
        return self.screen.picture(self.robot.photo(), seconds)

    def start_timer(self, seconds: Annotated[int, Field(ge=1, le=86400)], label: str = "Timer") -> str:
        """Start a countdown on your screen. There is one timer; you are told when it ends."""
        return self.screen.start_timer(seconds, label)

    def stop_timer(self) -> str:
        """Cancel the countdown."""
        return self.screen.stop_timer()

    def ask(self, question: Annotated[str, Field(max_length=160)],
            choices: Annotated[list[str], Field(min_length=2, max_length=3)] = ["Yes", "No"],
            seconds: Annotated[int, Field(ge=30, le=80)] = 60) -> str:
        """Ask the person in front of you: spoken, and shown with one big button per choice. They tap or say one. Look first
        that somebody is there and leave your face turned to them. Returns their choice, or "no answer"."""
        return self.ask_person(question, choices, seconds)

    def show_remote(self) -> str:
        """Show TV remote buttons on your screen for someone to tap."""
        return self.screen.remote()

    def clear_screen(self) -> str:
        """Put your face back on the screen now."""
        return self.screen.clear()

    # ---- the TV ----

    def tv(self, action: Literal[ACTIONS], times: Annotated[int, Field(ge=1, le=MOST)] = 1,
           tv: Literal[TVS] = "house") -> str:
        """Press a TV button. "The TV" is the house TV; choose the projector only if they name it. For volume, once is a
        small step and 3 is clearly louder or quieter. mute switches between silent and not."""
        return self.tv_box.press(action, times, tv)

    def tv_open(self, app: Literal[APPS], tv: Literal[TVS] = "house") -> str:
        """Open an app on the TV, only the app. For a certain film, show or video, hand the request to laptop."""
        return self.tv_box.open(app, tv)

    def tv_status(self, tv: Literal[TVS] = "house") -> str:
        """The house TV's volume, or what is playing on the projector. The house TV
        says which apps it has and which is in front, not what is on in it: look at it for that."""
        place = f" You last watched the TV at yaw {p['yaw']}, pitch {p['pitch']}: look there first." if tv == "house" and (p := self.tv_place()) else ""
        return json.dumps(self.tv_box.status(tv)) + place

    def tv_place(self):
        try:
            with open(self._tv_place, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def tv_press(self, buttons: Annotated[list[Literal[BUTTONS]], Field(min_length=1, max_length=ROW)],
                 yaw: Yaw = None, pitch: Pitch = None) -> list:
        """Press house TV buttons one after another, then see what happened: you get a photo taken a moment later. Give the
        yaw and pitch at which you see the TV. Press few when unsure where the highlight is, more when you are sure.
        Outside Netflix, Disney+ and Tubi ok can only be the last one."""
        self.tv_box.press_row(buttons)
        return self._seen(1.2, yaw, pitch)

    def tv_hold(self, button: Literal[HOLDS], seconds: Annotated[float, Field(ge=0.3, le=LONGEST)],
                yaw: Yaw = None, pitch: Pitch = None) -> list:
        """Hold a house TV button down, then see a photo. For going far: along a film's time bar or down a long list. In Netflix,
        pause first; left or right then moves about 80 seconds of film per second held, one press moves 10 seconds,
        and ok plays from there. Hold once, read the time on the bar, correct with a short hold or single presses, then ok."""
        self.tv_box.hold(button, seconds)
        return self._seen(1.2, yaw, pitch)

    def tv_type(self, text: Annotated[str, Field(max_length=60)], yaw: Yaw = None, pitch: Pitch = None) -> list:
        """Type into the house TV, then see a photo. Works only where the TV's own keyboard is open. Many apps draw their own;
        if no letters appear, use tv_spell."""
        self.tv_box.type(text)
        return self._seen(1.2, yaw, pitch)

    def tv_spell(self, text: Annotated[str, Field(min_length=1, max_length=14)], rows: list[str], at: str,
                 yaw: Yaw = None, pitch: Pitch = None) -> list:
        """Type on the letter grid that an app draws itself, all letters in one go, then see a photo. Works in Netflix, Disney+ and
        Tubi. rows: the grid as you see it, such as ["abcdef", "ghijkl", "mnopqr", "stuvwx", "yz1234", "567890"], with . for
        keys that aren't letters. at: the letter that is highlighted now; press an arrow first if none is. The first 5 to 8 letters of
        the rarest word are usually enough; no spaces."""
        self.tv_box.spell(text, rows, at)
        return self._seen(1.5, yaw, pitch)

    def tv_link(self, app: Literal[tuple(LINKS)], number: str, yaw: Yaw = None, pitch: Pitch = None,
                start: Annotated[int, Field(ge=0, lt=86400)] = 0) -> list:
        """Ask the house TV to go straight to one title, then see a photo after 8 seconds. number: for Netflix the digits in
        netflix.com/title/..., for YouTube the video's id. Find it with a web search. This is the quickest way
        to a known title. It may stop at a choice of profile: pick the owner's, and the title follows.
        start: seconds into the video, YouTube only. That is how to go to a time there; for other apps use tv_hold.
        Other apps take no links (Disney+ was tried): open the app and use its own search."""
        self.tv_box.link(app, number, start)
        return self._seen(8, yaw, pitch)

    def _seen(self, wait, yaw, pitch):
        """A photo of the TV after pressing something. Where it was looked for is kept: the one note of where the TV is."""
        if yaw is not None and pitch is not None:
            self._save(self._tv_place, {"yaw": yaw, "pitch": pitch})
        time.sleep(wait)
        try:
            return self.look(yaw, pitch)
        except (RobotError, ValueError) as e:  # it was sent all the same, so an error would make it be sent twice
            return [f"It was sent. Don't send it again. Only the look at the TV failed: {e} If you can't see the TV, go by tv_status, "
                    "finish, and say that it was sent but not seen."]

    # ---- made to be seen (show.py) ----

    def group_photo(self, yaw: Yaw = None, pitch: Pitch = None) -> list:
        """Someone wants a picture taken of them. They are waiting, so be fast: if you don't see them where
        you look now, one look_around at pitch 35 gives their yaw. Then call this at once with that yaw and pitch, also
        if it isn't perfect. It counts down, flashes, takes the photo, and shows it on your screen and the laptop. Say nothing after it, or if
        a face is cut off, which way to move. If something is to be
        made with the picture, take it first, then hand it to laptop, also when nobody is in it."""
        return [Image(data=self.show.take_photo(yaw, pitch), format="jpeg"), f"Taken and shown. If the laptop should do something with it, give it this file: {self.show.path}"]

    # ---- live TV and infrared: nothing here knows a brand (guide.py, remotes.py) ----

    def whats_on(self, find: Annotated[str, Field(max_length=60)] = "", hours: Annotated[int, Field(ge=0, le=48)] = 3) -> str:
        """What is on live TV: channel number, name, times and title, on now first. find: words from a title, team, kind (news,
        movie, basketball) or channel; every word must match, so give one or two. Without it, everything on now. A channel
        without listings still has its number. Being listed doesn't prove the owner's plan includes it."""
        found = self.guide.find(find, hours if find else 0)
        out = found[:60 if find else 200] or ["Nothing found."]
        if find and (named := self.guide.channels(find)):
            out.append("Channels with that name: " + "; ".join(named[:12]))
        return "\n".join(out + ([self.guide.error + " These are older ones."] if self.guide.error else []))

    def save_channels(self, lineup: str, channels: dict[str, dict]) -> str:
        """Add or correct channel numbers once seen on a screen, such as local ones. lineup: the provider, like verizon-fios.
        channels: {"505": {"name": "WCVB ABC", "id": "WCVB-DT.us_locals1"}}. id links the listings: a US local station is its call
        sign + "-DT.us_locals1"; leave it out if unsure."""
        self.guide.save(lineup, channels)
        return "Saved."

    def remotes(self) -> str:
        """The remotes you know, infrared and Bluetooth, and their buttons."""
        return "\n".join(f"{n}: {r.get('about', '')} Buttons: {', '.join(r['buttons'])}" for n, r in self.infrared.all().items()) or "None yet."

    def cable_channel(self, channel: Annotated[int, Field(ge=1, le=9999)]) -> list:
        """Change the cable box to this channel through Google Home, then see a photo. Use this for a cable channel, before remote_press: it
        needs no aim and no Bluetooth. Trust only what you see change; if it didn't, use remote_press, once."""
        said, place = self.google.tune(channel), self.tv_place()
        note = [f"Sent. Google answered: {said or 'nothing'}"]
        if not place:
            return note + ["You don't know where the TV is, so nobody has seen it work: find it with look_around and check."]
        return note + self._seen(3, round(place["yaw"]), round(place["pitch"]))

    def remote_press(self, device: str, buttons: Annotated[list[str], Field(min_length=1, max_length=PRESSES)],
                     yaw: Yaw = None, pitch: Pitch = None, tilt: Tilt = 68, side: Side = 0) -> list:
        """Press buttons of a remote you know, one after another, then see a photo. Leave yaw and pitch out to use the place where you last
        watched the TV; give them if you see it somewhere else. A Bluetooth remote needs no aim: press first,
        whether or not you know where the TV is, and look afterwards. Your infrared light is in the back of your head: this turns your back to the screen by
        itself, sends, then turns round to look. The light is weak: it needs to be near. Channel digits go in one call. ok can only be the last. Trust only what you see change.
        The beam is narrow: tilt and side are how it was found to reach
        this device; if nothing changes, somebody may have moved you: use remote_aim."""
        if "ok" in buttons[:-1]:
            raise ValueError("ok can only be the last button: look before you confirm")
        before, asked = self.tv_place(), device
        device = self.infrared.best(device, buttons)
        note = [] if device == asked else [f"Bluetooth isn't connected, so {device} was used, by infrared."]
        aimed = self.infrared.needs_aim(device)
        if not aimed and not before and (yaw is None or pitch is None):
            self.infrared.press(device, buttons)
            return ["Sent. You don't know where the TV is, so nobody has seen it work: find it with look_around and check."]
        if not before and (yaw is None or pitch is None):  # where the head happens to point is not where the TV is
            raise ValueError(" ".join([*note, "Nothing was sent: you don't know where the TV is. Find it with look, then give that yaw and pitch."]).replace("was used", "is needed"))
        yaw, pitch = (round(before["yaw"]) if yaw is None else yaw), (round(before["pitch"]) if pitch is None else pitch)
        if aimed:
            self.light_to(yaw, tilt, side)
        self.infrared.press(device, buttons)
        return note + self._seen(0.5, yaw, pitch) + ([FAR] if aimed else [])

    def remote_aim(self, device: str, button: str, yaw: Annotated[int, Field(ge=-NECK, le=NECK)],
                   pitch: Annotated[int, Field(ge=5, le=85)],
                   aims: Annotated[list[tuple[Side, Tilt]] | None, Field(min_length=1, max_length=6)] = None) -> list:
        """Find how to hold your head so that your infrared reaches a device, after you or it were moved. First look around until you
        have the screen, and give the yaw and pitch at which you see it. This presses the button once from each of several aims
        and shows the screen after each. Choose a button whose effect is plain and harmless, such as guide or menu, with that not
        open yet. The first picture that differs in that way is an aim that works: use its side and tilt in remote_press, and
        remember them with the yaw and pitch. Nothing changed: call again with other aims, as [side, tilt]. Takes 8 seconds an aim."""
        if button in ("ok", "power"):
            raise ValueError("choose a harmless button")
        if not self.infrared.needs_aim(device):
            raise ValueError("that is a Bluetooth remote: it needs no aim, use remote_press")
        aims, tried, out = aims or [(0, 68), (0, 60), (0, 76), (-15, 68), (15, 68)], set(), []
        out += ["Before:", *self._seen(0.3, yaw, pitch)[:1]]
        for side, tilt in aims:
            self.light_to(yaw, tilt, side)
            at = self.robot.call("head.get")
            here = round(at["yaw"] / 4), round(at["pitch"] / 4)
            if self.stopped():
                break
            if here in tried:  # the neck ends, so two aims can be the same
                continue
            tried.add(here)
            self.infrared.press(device, [button])
            out += [f"After side {side}, tilt {tilt}:",
                    *self._seen(0.8, yaw, pitch)[:1]]
        return out + [FAR]

    def remote_learn(self, device: str, button: str) -> str:
        """Learn one button from a real infrared remote. First tell the person which button to press, with the remote pointed at the
        back of your head from a hand away; then call this. It waits 15 seconds. Works for any infrared remote, not for Bluetooth ones."""
        times = self.infrared.learn()
        if not times:
            return "Nothing heard. Either it wasn't pointed at the back of my head, or that remote doesn't use infrared."
        self.infrared.save(device, {button: times})
        return f"Learned {button}."

    def remote_save(self, device: str, buttons: dict[str, str], hz: Annotated[int, Field(ge=30000, le=60000)] = 38000, about: str = "") -> str:
        """Keep a remote you worked out from published codes. buttons: name to times in microseconds, on first, like
        {"ok": "9000,4500,560,..."}. Work the times out with a small program, from the code's documented format."""
        self.infrared.save(device, buttons, hz, about)
        return "Saved."

    # ---- everything else: a real Claude Code agent on the laptop (laptop.py) ----

    def laptop(self, request: str) -> str:
        """Hand anything your body can't do to Claude Code on the laptop. It has a shell, files, the web, a browser, mail and
        other apps, and can build what is missing. Give the whole request in the person's own words, plus what it needs from
        the conversation. It works while you go on talking. Also use this to add to or correct what it is doing."""
        return self.worker.ask(request)

    def laptop_stop(self) -> str:
        """Stop what the laptop is doing now."""
        return self.worker.stop()

    # ---- checks ----

    def check(self, steps):
        if not 1 <= len(steps) <= MAX_STEPS:
            raise ValueError(f"1 to {MAX_STEPS} steps")
        waited = 0
        for i, s in enumerate(steps, 1):
            if set(s) <= {"cmd", "args"} and s.get("cmd") in self.public and isinstance(s.get("args", {}), dict):
                continue
            if set(s) == {"wait_ms"} and type(s["wait_ms"]) is int and 0 <= s["wait_ms"] <= 10000:
                waited += s["wait_ms"]
                continue
            if set(s) == {"say"} and isinstance(s["say"], str) and len(s["say"]) <= 300:
                continue
            raise ValueError(f"step {i} is not a robot command, wait_ms (0 to 10000) or say")
        if waited > MAX_SECONDS * 1000:
            raise ValueError(f"waits add up to more than {MAX_SECONDS} s")

    # ---- storage, outside the repo ----

    def memory(self):
        return self._load(self._memory, [])

    def skills(self):
        return self._load(self._skills, {})

    @staticmethod
    def _load(path, empty):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return empty

    @staticmethod
    def _save(path, value):
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=1)
        os.replace(path + ".new", path)

    def serve(self):
        return serve(self.server)


def serve(server):
    """Start on a free local port under a secret path, and return the address."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    path = "/" + secrets.token_urlsafe(24)
    threading.Thread(daemon=True, target=lambda: server.run(
        "streamable-http", host="127.0.0.1", port=port, streamable_http_path=path)).start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return f"http://127.0.0.1:{port}{path}"
        except OSError:
            time.sleep(0.05)
    raise RobotError("the tool server did not start")
