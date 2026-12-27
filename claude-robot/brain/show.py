"""Taking a picture of people: a short countdown on the screen, the photo, and showing it.

It carries on if one step is lost on Wi-Fi.
"""
import io
import os
import threading
import time

from PIL import Image, ImageDraw, ImageOps

from robot import RobotError
from screen import H, INK, W, WARM, blank, draw_picture, font

PICTURES = os.path.join(os.path.expanduser("~"), "Pictures", "Claude robot")


def brighter(photo):
    """Stretch a dark photo to full range. Nothing in it is changed otherwise."""
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(photo))).convert("RGB")
    out = io.BytesIO()
    ImageOps.autocontrast(image, cutoff=1, preserve_tone=True).save(out, "JPEG", quality=95)
    return out.getvalue()


def number(n):
    image, d = blank()
    d.ellipse((60, 20, 260, 220), fill=WARM)
    d.text((W // 2, 116), str(n), INK, font(130, True), anchor="mm")
    return image


class Show:
    def __init__(self, brain):
        self.b = brain
        self.photo, self.path = None, ""

    def _try(self, command, **args):
        """A lost step must not end the act."""
        try:
            return self.b.robot.call(command, **args)
        except RobotError as e:
            print("show:", e, flush=True)

    def _aim(self, yaw, pitch):
        try:
            self.b.tools.aim(yaw, pitch)
        except RobotError as e:
            print("show:", e, flush=True)

    def _picture(self, image, seconds):
        try:
            self.b.screen._show("picture", image, seconds)
        except RobotError as e:
            print("show:", e, flush=True)  # the screen tries again by itself

    # ---- the photo ----

    def take_photo(self, yaw=None, pitch=None):
        self.b.in_show = True
        try:
            return self._take_photo(yaw, pitch)
        finally:
            threading.Timer(8, setattr, [self.b, "in_show", False]).start()  # its remark about the photo counts too
            self._try("lights.set", r=0, g=0, b=0, ms=1500)

    def _take_photo(self, yaw, pitch):
        b = self.b
        yaw, pitch = 0 if yaw is None else yaw, 35 if pitch is None else pitch  # about where people sit at a desk
        self._aim(yaw, pitch)
        self._try("lights.set", r=120, g=70, b=20, ms=300)
        for n in (3, 2, 1):
            self._picture(number(n), 10)
            time.sleep(0.7)
        self._aim(yaw, pitch)  # it may have moved meanwhile
        self._picture(Image.new("RGB", (W, H), "white"), 10)
        self._try("lights.set", r=168, g=168, b=168, ms=0)
        time.sleep(0.4)
        try:
            data = b.robot.photo(quality=95)
        except RobotError:
            data = b.robot.photo(quality=80)
        data = brighter(data)
        self._try("lights.set", r=0, g=120, b=30, ms=200)
        self.photo = data
        os.makedirs(PICTURES, exist_ok=True)
        self.path = path = os.path.join(PICTURES, time.strftime("%Y-%m-%d %H.%M.%S.jpg"))
        with open(path, "wb") as f:
            f.write(data)
        self._picture(draw_picture(data), 25)
        try:
            os.startfile(path)  # and on the laptop
        except OSError as e:
            print("show:", e, flush=True)
        return data
