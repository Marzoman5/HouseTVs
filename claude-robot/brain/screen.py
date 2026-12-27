"""Pictures on the robot's screen: text, lists, a timer, photos and a TV remote.

Everything is drawn here and sent as pixels, so a new kind of screen is one more function in this file.
A tap closes what is shown, except on the remote, where it presses a button.
"""
import base64
import bisect
import io
import os
import queue
import threading
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from robot import RobotError

W, H, ROWS = 320, 240, 9  # 9 rows fit in one command
BACK, INK, WARM, DIM, KEY = (0x21, 0x1C, 0x18), (0xFA, 0xF9, 0xF5), (0xD9, 0x77, 0x57), (0xA8, 0x9F, 0x94), (0x3A, 0x32, 0x2B)
FONTS = os.path.join(os.environ.get("WINDIR", ""), "Fonts")
REMOTES = [  # pages; "more" goes to the next one
    [[("Back", "back"), ("Up", "up"), ("Home", "home"), ("Vol +", "volume_up")],
     [("Left", "left"), ("OK", "ok"), ("Right", "right"), ("Vol –", "volume_down")],
     [("Play", "play"), ("Down", "down"), ("Pause", "pause"), ("More", "more")]],
    [[("Netflix", "netflix"), ("YouTube", "youtube"), ("Disney+", "disney+"), ("Hulu", "hulu")],
     [("Prime", "prime video"), ("HBO", "hbo max"), ("Spotify", "spotify"), ("Mute", "mute")],
     [("On", "on"), ("Off", "off"), ("Rewind", "rewind"), ("More", "more")]]]
REMOTE_TOP, REMOTE_ROW, REMOTE_COL = 33, 69, 80
GLANCE = 6  # seconds the time stays up after a stroke on the head


def font(size, bold=False):
    return ImageFont.truetype(os.path.join(FONTS, "segoeuib.ttf" if bold else "segoeui.ttf"), size)


def pixels(image):
    """240 rows of RGB565, low byte first."""
    a = np.asarray(image.convert("RGB"), np.uint16)
    return ((a[..., 0] >> 3 << 11) | (a[..., 1] >> 2 << 5) | (a[..., 2] >> 3)).astype("<u2")


def fitting(text, f, width):
    """How many letters of the text fit. No letter is so narrow that more than 160 would."""
    text = text[:160]
    return bisect.bisect_right(range(len(text)), width, key=lambda n: f.getlength(text[:n + 1]))


def cut(text, f, width):
    if f.getlength(text) <= width:
        return text
    return text[:fitting(text, f, width - f.getlength("…"))].rstrip() + "…"


def wrap(text, f, width):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            if line and f.getlength(f"{line} {word}") > width:
                lines.append(line)
                line = ""
            line = f"{line} {word}".strip()
            while f.getlength(line[:160]) > width:  # one word wider than the screen, such as a web address
                n = max(1, fitting(line, f, width))
                lines.append(line[:n])
                line = line[n:]
        lines.append(line)
    return lines


def blank(title=""):
    image = Image.new("RGB", (W, H), BACK)
    d = ImageDraw.Draw(image)
    if title:
        d.text((16, 8), cut(title, font(20, True), W - 32), WARM, font(20, True))
    return image, d


def draw_text(text, title=""):
    """The biggest type that fits. Returns the picture and whether everything can be read."""
    image, d = blank(title)
    top = 42 if title else 14
    for size in (44, 36, 30, 25, 21, 18):
        f, step = font(size), int(size * 1.28)
        lines, room = wrap(text, f, W - 32), (H - top - 10) // step
        if len(lines) <= room:
            break
    fits = len(lines) <= room
    if not fits:
        lines = lines[:room]
        lines[-1] = cut(lines[-1] + " …", f, W - 32)
    y = top + (H - top - 10 - len(lines) * step) // 2
    for i, line in enumerate(lines):
        d.text((W // 2, y + i * step), line, INK, f, anchor="ma")
    return image, fits


def draw_list(items, title=""):
    """Returns the picture and whether everything can be read."""
    image, d = blank(title)
    top = 44 if title else 14
    step = min(38, (H - top - 6) // len(items))
    f = font(min(22, step - 8))
    for i, item in enumerate(items):
        y = top + i * step + step // 2
        d.ellipse((18, y - 4, 26, y + 4), WARM)
        d.text((38, y), cut(item, f, W - 54), INK, f, anchor="lm")
    return image, all(f.getlength(item) <= W - 54 for item in items)


def draw_timer(left, total, label):
    image, d = blank()
    big = Image.new("L", (W * 2, H * 2))  # drawn double and shrunk, for a smooth ring
    b = ImageDraw.Draw(big)
    box = (W - 212, H - 212, W + 212, H + 212)
    b.arc(box, 0, 360, 60, 16)
    b.arc(box, -90, -90 + 360 * left / max(1, total), 255, 16)
    image.paste(Image.new("RGB", (W, H), WARM), mask=big.resize((W, H)))
    m, s = divmod(left, 60)
    clock = f"{m // 60}:{m % 60:02d}:{s:02d}" if m >= 60 else f"{m}:{s:02d}"
    d.text((W // 2, 112), clock, INK, font(40 if m >= 60 else 56, True), anchor="mm")
    d.text((W // 2, 160), cut(label, font(18), 150), DIM, font(18), anchor="mm")
    return image


def draw_clock(now, timer=None):
    """The time and date, and the timer if one is running. timer is (seconds left, label)."""
    image, d = blank()
    d.text((W // 2, 92), time.strftime("%I:%M", now).lstrip("0"), INK, font(88, True), anchor="mm")
    d.text((W // 2, 166), f"{time.strftime('%A, %B', now)} {now.tm_mday}", DIM, font(22), anchor="mm")
    if timer:
        m, s = divmod(max(0, timer[0]), 60)
        left = f"{m // 60}:{m % 60:02d}:{s:02d}" if m >= 60 else f"{m}:{s:02d}"
        d.text((W // 2, 206), cut(f"{left}  {timer[1]}", font(24, True), W - 32), WARM, font(24, True), anchor="mm")
    return image


def draw_remote(note="TV remote", pressed=None, page=0):
    image, d = blank()
    d.text((8, 5), cut(note, font(18, True), 230), WARM, font(18, True))
    d.text((W - 10, 5), "Close", DIM, font(18, True), anchor="ra")
    for r, row in enumerate(REMOTES[page]):
        for c, (name, action) in enumerate(row):
            x, y = c * REMOTE_COL, REMOTE_TOP + r * REMOTE_ROW
            d.rounded_rectangle((x + 3, y + 4, x + 76, y + 65), 12, WARM if name == pressed else KEY)
            d.text((x + 40, y + 34), name, INK, font(16, True), anchor="mm")
    return image


def question_buttons(choices):
    """Where each choice's button is: (choice, box)."""
    wide = (W - 10) / len(choices)
    return [(c, (round(10 + i * wide), 152, round(i * wide + wide), 230)) for i, c in enumerate(choices)]


def draw_question(question, choices):
    """Returns the picture and whether everything can be read."""
    image, d = blank()
    for size in range(30, 13, -2):
        f = font(size, True)
        lines, high = wrap(question, f, W - 24), size * 1.25
        if len(lines) * high <= 138:
            break
    kept = lines[:int(138 // high)]
    top = 6 + (138 - len(kept) * high) / 2
    for i, line in enumerate(kept):
        d.text((W // 2, top + i * high), line, INK, f, anchor="ma")
    fits = len(kept) == len(lines)
    for i, (choice, box) in enumerate(question_buttons(choices)):
        d.rounded_rectangle(box, 14, KEY if i else WARM)
        size = next((n for n in range(30, 13, -1) if font(n, True).getlength(choice) <= box[2] - box[0] - 12), 14)
        name = cut(choice, font(size, True), box[2] - box[0] - 12)
        fits = fits and name == choice
        d.text(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), name, INK, font(size, True), anchor="mm")
    return image, fits


def draw_picture(data):
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    return ImageOps.pad(image, (W, H), color=BACK)


def button_at(x, y, page=0):
    """The button there: (name, action). The strip along the top closes the remote."""
    if y < REMOTE_TOP:
        return "Close", None
    return REMOTES[page][min(2, (y - REMOTE_TOP) // REMOTE_ROW)][min(3, x // REMOTE_COL)]


class Screen:
    def __init__(self, robot, on_timer=lambda label: None, press=lambda action: "no TV"):
        """on_timer(label) is called when a timer ends; press(action) presses a TV button and says how it went."""
        self.robot, self.on_timer, self.press = robot, on_timer, press
        self.view = None      # text, list, picture, timer, remote, question or clock; None is the face
        self.timer = None     # (when it ends, total seconds, label); runs on even when something else is shown
        self._until, self._image, self._sent, self._resets = 0.0, None, None, 0
        self._pressing, self._note, self._page = False, None, 0
        self._choices, self._answer = [], None  # of the question being shown
        self._lock, self._taps, self._open = threading.RLock(), queue.Queue(), True
        threading.Thread(target=self._run, daemon=True).start()

    # ---- what can be shown ----

    def text(self, text, title="", seconds=30):
        image, fits = draw_text(text, title)
        self._show("text", image, seconds)
        return "Shown." if fits else "Shown, but it was too long and the end is cut off."

    def list(self, items, title="", seconds=60):
        if not 1 <= len(items) <= 6:
            raise ValueError("1 to 6 items")
        image, fits = draw_list(items, title)
        self._show("list", image, seconds)
        return "Shown." if fits else "Shown, but some lines were too long and are cut off."

    def picture(self, data, seconds=30):
        self._show("picture", draw_picture(data), seconds)
        return "Shown."

    def start_timer(self, seconds, label="Timer"):
        with self._lock:
            self.timer = (time.time() + seconds, seconds, label)
            self._show("timer", draw_timer(seconds, seconds, label), seconds + 5)
        return "Started."

    def stop_timer(self):
        with self._lock:
            had, self.timer = self.timer, None
            if self.view == "timer":
                self.clear()
        return "Stopped." if had else "No timer was running."

    def remote(self, seconds=60):
        self._page = 0
        self._show("remote", draw_remote(), seconds)
        return "Shown."

    def question(self, question, choices, answer, seconds=60):
        """Big buttons under a question. answer(choice) is called when one is tapped; anywhere else does nothing."""
        with self._lock:
            self._choices, self._answer = list(choices), answer
            self._show("question", draw_question(question, choices)[0], seconds)

    def question_over(self):
        with self._lock:
            if self.view == "question":
                self.clear()

    def clear(self):
        """Back to the face. A running timer keeps counting."""
        with self._lock:
            self.view = self._image = None
            self.robot.call("screen.show", on=False)
        return "The face is back."

    # ---- called by the brain ----

    def tap(self, x, y):  # from the link's reader, so only note it
        self._taps.put((x, y))

    def glance(self):
        """The time for a few seconds, if the face is showing. Also from the link's reader, so only note it."""
        self._taps.put(None)

    def reset(self):
        """The robot restarted or put its face back: send everything again."""
        self._resets += 1

    def close(self):
        self._open = False

    # ---- inside ----

    def _show(self, view, image, seconds):
        with self._lock:
            self.view, self._image, self._until = view, image, time.time() + seconds
            self._send()

    def _send(self):
        resets, new = self._resets, pixels(self._image)
        old = self._sent if self._sent and self._sent[0] == resets else None
        self._sent = None  # unknown until all of it has arrived
        changed = np.flatnonzero((new != old[1]).any(axis=1)) if old else np.arange(H)
        i = 0
        while i < len(changed):
            y = int(changed[i])
            end = min(H, y + ROWS)
            self.robot.call("screen.draw", y=y, rows=base64.b64encode(new[y:end].tobytes()).decode())
            i = int(np.searchsorted(changed, end))
        self.robot.call("screen.show", on=True)
        self._sent = (resets, new)  # if a reset came meanwhile, the number is old and all is sent again

    def _run(self):
        while self._open:
            try:
                try:
                    tap = self._taps.get(timeout=0.2)
                    self._tapped(*tap) if tap else self._glance()
                except queue.Empty:
                    pass
                self._tick()
            except RobotError:
                time.sleep(1)  # the link reconnects by itself
            except Exception as e:
                print(f"screen: {type(e).__name__}: {e}", flush=True)

    def _clock(self):
        return draw_clock(time.localtime(), self.timer and (round(self.timer[0] - time.time()), self.timer[2]))

    def _glance(self):
        with self._lock:
            if self.view in (None, "clock"):  # a stray touch must not take away what somebody is reading
                self._show("clock", self._clock(), GLANCE)

    def _tapped(self, x, y):
        with self._lock:
            if self.view == "question":
                for choice, (left, top, right, bottom) in question_buttons(self._choices):
                    if left <= x <= right and top <= y <= bottom:
                        self.clear()
                        self._answer(choice)
                return
        if self.view != "remote":
            return self.clear()
        name, action = button_at(x, y, self._page)
        if not action:
            return self.clear()
        if action == "more":
            self._page = (self._page + 1) % len(REMOTES)
            return self._show("remote", draw_remote(page=self._page), 60)
        if self._pressing:
            return  # the TV is still busy with the last one; pressing it all later would surprise people
        self._pressing = True
        threading.Thread(target=self._press, args=(action,), daemon=True).start()
        self._show("remote", draw_remote(pressed=name, page=self._page), 60)

    def _press(self, action):
        try:
            note = self.press(action)
        finally:
            self._pressing = False
        with self._lock:
            if self.view == "remote":
                self._note = note

    def _tick(self):
        with self._lock:
            if self.timer and time.time() >= self.timer[0]:
                ended, self.timer = self.timer[2], None
                try:
                    self._show("text", draw_text("Time's up!", ended)[0], 15)
                finally:  # say it even if the screen can't be reached
                    self.on_timer(ended)
            elif self._note is not None:
                note, self._note = self._note, None
                if self.view == "remote":
                    self._show("remote", draw_remote(note, page=self._page), 60)
            elif self.view == "timer" and self.timer:
                end, total, label = self.timer
                self._image = draw_timer(round(end - time.time()), total, label)
                if not self._sent or self._sent[0] != self._resets or (pixels(self._image) != self._sent[1]).any():
                    self._send()
            elif self.view and time.time() > self._until:
                self.clear()
            elif self.view == "clock" and self.timer:
                self._image = self._clock()
                if not self._sent or (pixels(self._image) != self._sent[1]).any():
                    self._send()
            elif self.view and (not self._sent or self._sent[0] != self._resets):  # it restarted, or sending failed
                self._send()
