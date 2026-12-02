"""Polar Petals: a matplotlib rose curve with four parts the music drives separately.

Parts and their default audio:
  PETAL_SWELL  - the outer flower swells           (Kick hits)
  INNER_BLOOM  - a second, inner flower blooms     (Bass hits)
  BAR_COLOR    - the outer bars slide through colors (Mids level)
  TIP_SPARKLE  - dots flash at the petal tips      (Highs hits)
The ring of bars shows the full spectrum (PRISMATIC_SPECTRUM).
The library's matplotlib example. Runs on its own too:  python polar_petals.py
"""

import colorsys
import math
import time

import matplotlib.pyplot as pyplot
import numpy
from matplotlib.animation import FuncAnimation

# ---- Shape and look (all read inside update, so all live) ----
PETALS = 5               # number of petals
PETAL_LENGTH = 1.0       # how far the petals reach
ROTATION_SPEED = 0.06    # turns per second
LINE_WIDTH = 2.5         # thickness of the flower line
HUE_SHIFT = 320          # main color (degrees)
SPECTRUM_HEIGHT = 0.6    # how tall the outer bars get at full volume

# ---- Parts the music drives (0 = still) ----
PETAL_SWELL = 0.0
INNER_BLOOM = 0.0
BAR_COLOR = 0.0
TIP_SPARKLE = 0.0

PRISMATIC_SPECTRUM = [0.0] * 32

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["PETALS", "PETAL_LENGTH", "ROTATION_SPEED", "HUE_SHIFT"],
    "ranges": {
        "PETALS": [1, 12], "PETAL_LENGTH": [0.3, 1.4], "ROTATION_SPEED": [-0.3, 0.3], "LINE_WIDTH": [0.5, 8.0],
        "PETAL_SWELL": [0.0, 1.0], "INNER_BLOOM": [0.0, 1.0], "BAR_COLOR": [0.0, 1.0], "TIP_SPARKLE": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "PETAL_SWELL", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "INNER_BLOOM", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "BAR_COLOR", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "TIP_SPARKLE", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}

curve_angles = numpy.linspace(0, 2 * numpy.pi, 1400)
bar_angles = numpy.linspace(0, 2 * numpy.pi, 64, endpoint=False)

# One polar plot on a dark background, no axes or labels
figure = pyplot.figure(figsize=(9.6, 5.4), dpi=100, facecolor="#0c0810")
axes = figure.add_subplot(projection="polar", facecolor="#0c0810")
axes.set_axis_off()
axes.set_ylim(0, 2.2)
(rose_line,) = axes.plot([], [])
(inner_line,) = axes.plot([], [])
tip_dots = axes.scatter([], [], c="white")
bars = axes.bar(bar_angles, numpy.zeros(64), width=2 * numpy.pi / 64 * 0.75, bottom=1.55, alpha=0.85)


def hue_color(hue_degrees, saturation=0.55, brightness=1.0):
    """HSV (hue in degrees) to a matplotlib RGB tuple."""
    return colorsys.hsv_to_rgb((hue_degrees / 360) % 1, saturation, max(0.0, min(1.0, brightness)))


def current_spectrum(seconds):
    """The real spectrum when Prizmathic sends one, otherwise a soft idle wave."""
    if any(level > 0.001 for level in PRISMATIC_SPECTRUM):
        return PRISMATIC_SPECTRUM
    return [0.3 + 0.2 * math.sin(seconds * 2 + band_index * 0.4) for band_index in range(32)]


def update(frame_number):
    """Draw one frame: both flowers, the tip sparkles, and every spectrum bar."""
    seconds = time.perf_counter()
    rotation = seconds * ROTATION_SPEED * 2 * math.pi
    petal_count = max(1, int(round(PETALS)))

    # Outer flower (Kick)
    outer_radius = PETAL_LENGTH * (1 + PETAL_SWELL * 0.35) * numpy.abs(numpy.cos(petal_count * curve_angles / 2))
    rose_line.set_data(curve_angles + rotation, outer_radius)
    rose_line.set_color(hue_color(HUE_SHIFT, 0.55, 0.75 + PETAL_SWELL * 0.25))
    rose_line.set_linewidth(LINE_WIDTH)

    # Inner flower (Bass): twice the petals, counter-rotating, blooms out of the middle
    inner_radius = PETAL_LENGTH * (0.25 + INNER_BLOOM * 0.45) * numpy.abs(numpy.cos(petal_count * curve_angles))
    inner_line.set_data(curve_angles - rotation * 1.5, inner_radius)
    inner_line.set_color(hue_color(HUE_SHIFT + 160, 0.6, 0.35 + INNER_BLOOM * 0.65))
    inner_line.set_linewidth(max(0.5, LINE_WIDTH * 0.7))

    # Tip sparkles (Highs): a dot on every petal tip
    tip_angles = numpy.arange(petal_count) * 2 * numpy.pi / petal_count + rotation
    tip_distance = PETAL_LENGTH * (1 + PETAL_SWELL * 0.35)
    tip_dots.set_offsets(numpy.column_stack([tip_angles, numpy.full(petal_count, tip_distance)]))
    tip_dots.set_sizes(numpy.full(petal_count, 4 + TIP_SPARKLE * 120))
    tip_dots.set_alpha(min(1.0, 0.1 + TIP_SPARKLE))

    # Spectrum bars (all frequencies), recolored by BAR_COLOR (Mids)
    spectrum = current_spectrum(seconds)
    mirrored = list(spectrum) + list(reversed(spectrum))
    for bar_index, (bar, level) in enumerate(zip(bars, mirrored)):
        bar.set_height(max(0.01, level) * SPECTRUM_HEIGHT)
        bar.set_color(hue_color(HUE_SHIFT + 40 + BAR_COLOR * 140 + bar_index * 0.8, 0.5, 0.5 + level * 0.5))
    return [rose_line, inner_line, tip_dots, *bars]


animation = FuncAnimation(figure, update, interval=33, cache_frame_data=False)
pyplot.show()
