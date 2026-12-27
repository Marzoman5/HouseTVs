"""The wide picture must give the true angle of what is in it, and the advice to turn must come out right."""
import io
import os
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain"))
import panorama  # noqa: E402
from tools import Tools  # noqa: E402

F = 160 / np.tan(np.radians(25))


def camera(head, thing):
    """What the camera sees at this head angle of a red post 4 degrees wide."""
    yaw = head + np.degrees(np.arctan((np.arange(320) - 160) / F))
    picture = np.full((240, 320, 3), 90, np.uint8)
    picture[:, abs(yaw - thing) < 2] = (230, 20, 20)
    out = io.BytesIO()
    Image.fromarray(picture).save(out, "JPEG", quality=90)
    return out.getvalue()


def found(jpeg):
    p = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(int)[:200]
    x = np.nonzero(((p[..., 0] > 170) & (p[..., 1] < 90)).mean(0) > .5)[0]
    return x.mean() / panorama.SCALE - panorama.EDGE


class Panorama(unittest.TestCase):
    def test_the_scale_gives_the_true_angle(self):
        for thing in (-100, -71, -42, -20, 0, 13, 58, 97):
            shots = [(head + off, camera(head + off, thing)) for head, off in ((-80, 2), (-40, -3), (0, 1), (40, 3), (80, -2))]
            self.assertAlmostEqual(found(panorama.panorama(shots)), thing, delta=1)

    def test_one_sweep_from_the_nearer_end(self):
        t, at = Tools.__new__(Tools), []
        t.robot = type("R", (), {"call": lambda *_: {"yaw": 50}, "photo": lambda _, quality: camera(at[-1], -42)})()
        t.aim = lambda yaw, pitch: at.append(yaw) or {"yaw": yaw, "pitch": pitch}
        t.stopped = lambda: False
        picture, _ = t.look_around()
        self.assertEqual(at, [80, 40, 0, -40, -80])
        self.assertAlmostEqual(found(picture.data), -42, delta=1)

    def test_the_whole_circle(self):
        shots = [(head, camera(head, 165)) for head in range(-160, 161, 40)]
        picture = panorama.panorama(shots, 180)
        self.assertAlmostEqual(found(picture) + panorama.EDGE - 180, 165, delta=1)


if __name__ == "__main__":
    unittest.main()
