"""Photos taken at known head angles, laid out by angle: what is above a number on the scale is at that yaw."""
import io

import numpy as np
from PIL import Image, ImageDraw

from screen import font

WIDE = 50  # degrees one photo covers
SCALE = 7  # pixels for a degree
EDGE = 105


def panorama(shots, edge=EDGE):
    """shots: (yaw, JPEG). Returns one JPEG from yaw -edge to edge."""
    pictures = [(yaw, np.asarray(Image.open(io.BytesIO(data)).convert("RGB").resize((320, 240)))) for yaw, data in shots]
    height, width = pictures[0][1].shape[:2]
    focal = width / 2 / np.tan(np.radians(WIDE / 2))
    out = np.zeros((height, 2 * edge * SCALE, 3), np.uint8)
    for x in range(out.shape[1]):
        yaw = x / SCALE - edge
        at, picture = min(pictures, key=lambda p: abs(p[0] - yaw))
        if abs(yaw - at) < WIDE / 2:
            out[:, x] = picture[:, min(width - 1, round(width / 2 + focal * np.tan(np.radians(yaw - at))))]
    image = Image.new("RGB", (out.shape[1], height + 34), "white")
    image.paste(Image.fromarray(out))
    d = ImageDraw.Draw(image)
    for yaw in range(-(edge // 10) * 10, edge + 1, 10):
        x = (yaw + edge) * SCALE
        d.line((x, height, x, height + 8), "black", 2)
        d.text((x, height + 21), str(yaw), "black", font(18, True), anchor="mm")
    data = io.BytesIO()
    image.save(data, "JPEG", quality=85)
    return data.getvalue()
