# Pillow rings that pulse: draw each frame with ImageDraw, then show() it
import math
import time
from PIL import Image, ImageDraw

RING_COUNT = 12
PULSE_SPEED = 2.0
HUE_SHIFT = 0.3

start_time = time.time()
while True:
    elapsed = time.time() - start_time
    picture = Image.new("RGB", (960, 540), (8, 6, 20))
    pen = ImageDraw.Draw(picture)
    for ring in range(RING_COUNT):
        radius = 20 + ring * 20 + 10 * math.sin(elapsed * PULSE_SPEED + ring * 0.5)
        shade = int(120 + 120 * math.sin(ring * HUE_SHIFT + elapsed))
        pen.ellipse((480 - radius, 270 - radius, 480 + radius, 270 + radius), outline=(255, shade, 255 - shade), width=4)
    picture.show()
    time.sleep(1 / 60)
