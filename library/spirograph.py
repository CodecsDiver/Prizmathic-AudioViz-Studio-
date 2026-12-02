"""Prizmathic Spirograph: the original Prizmathic artwork, now with four parts the music drives separately.

A small wheel (radius r) rolls inside a big ring (radius R) while a pen sits d away
from the small wheel's center. The pen traces the looping flower (a hypotrochoid).

Parts and their default audio:
  OUTER_SWELL   - the big outer flower swells      (Kick hits)
  INNER_SWELL   - a smaller flower in the middle   (Bass hits)
  COLOR_DRIFT   - the colors slide around the wheel (Mids level)
  SPARKLE       - bright points flash along the line (Highs hits)
Runs on its own too:  python spirograph.py
"""

import colorsys
import math

import pygame

# ---- Shape and look ----
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 540
OUTER_RING_R = 96       # radius of the big ring
INNER_WHEEL_R = 35      # radius of the rolling wheel
PEN_OFFSET_D = 65       # how far the pen sits from the wheel's center
HUE_SHIFT = 20          # where on the color wheel the drawing starts (degrees)
SPIN_SPEED = 0.08       # full turns per second
LINE_WIDTH = 2          # thickness of the line
GLOW = 0.5              # strength of the soft halo behind the line
TRAIL_FADE = 45         # how quickly old frames fade (higher = shorter trails)

# ---- Parts the music drives (0 = still) ----
OUTER_SWELL = 0.0
INNER_SWELL = 0.0
COLOR_DRIFT = 0.0
SPARKLE = 0.0

SPARKLE_POINTS = 36     # how many points along the line can flash

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["OUTER_RING_R", "INNER_WHEEL_R", "PEN_OFFSET_D", "HUE_SHIFT"],
    "ranges": {
        "OUTER_RING_R": [20, 120], "INNER_WHEEL_R": [3, 90], "PEN_OFFSET_D": [5, 140],
        "TRAIL_FADE": [5, 120], "LINE_WIDTH": [1, 8], "SPIN_SPEED": [0.0, 0.5],
        "OUTER_SWELL": [0.0, 1.0], "INNER_SWELL": [0.0, 1.0], "COLOR_DRIFT": [0.0, 1.0], "SPARKLE": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "OUTER_SWELL", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "INNER_SWELL", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "COLOR_DRIFT", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "SPARKLE", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}


def trace_curve(ring_radius, wheel_radius, pen_offset):
    """Return the (x, y) points of one full spirograph pattern centered on zero, plus its size."""
    ring_radius = max(1, int(round(ring_radius)))
    wheel_radius = max(1, int(round(wheel_radius)))
    if wheel_radius == ring_radius:
        wheel_radius -= 1  # equal sizes draw nothing, nudge it
    wheel_radius = max(1, wheel_radius)
    # The pattern repeats after this many trips around the ring
    laps = wheel_radius // math.gcd(ring_radius, wheel_radius)
    point_count = min(6000, 240 * laps)
    radius_difference = ring_radius - wheel_radius
    points = []
    for step in range(point_count + 1):
        angle = 2 * math.pi * laps * step / point_count
        point_x = radius_difference * math.cos(angle) + pen_offset * math.cos(radius_difference / wheel_radius * angle)
        point_y = radius_difference * math.sin(angle) - pen_offset * math.sin(radius_difference / wheel_radius * angle)
        points.append((point_x, point_y))
    return points, max(1.0, abs(radius_difference) + abs(pen_offset))


def place_points(points, center, scale, rotation):
    """Scale, rotate, and move curve points onto the screen."""
    cosine, sine = math.cos(rotation), math.sin(rotation)
    return [(center[0] + (point_x * cosine - point_y * sine) * scale, center[1] + (point_x * sine + point_y * cosine) * scale)
            for point_x, point_y in points]


def draw_curve(screen, screen_points, base_hue, saturation, brightness, thickness, glow_strength):
    """Draw a curve in short color bands (glow first, bright line on top)."""
    band_length = 40
    color_bands = []
    for band_start in range(0, len(screen_points) - 1, band_length):
        hue = (base_hue + band_start / len(screen_points) * 0.35) % 1.0
        red, green, blue = colorsys.hsv_to_rgb(hue, saturation, brightness)
        color_bands.append((screen_points[band_start:band_start + band_length + 1], (red, green, blue)))
    if glow_strength > 0.02:
        for band_points, (red, green, blue) in color_bands:
            glow_color = (int(red * 255 * glow_strength), int(green * 255 * glow_strength), int(blue * 255 * glow_strength))
            pygame.draw.lines(screen, glow_color, False, band_points, thickness + 6)
    for band_points, (red, green, blue) in color_bands:
        pygame.draw.lines(screen, (int(red * 255), int(green * 255), int(blue * 255)), False, band_points, thickness)


def draw_frame(screen, fade_layer, elapsed_seconds, curve_cache):
    """Fade the last frame, then draw the outer flower, the inner flower, and the sparkles."""
    fade_layer.fill((12, 8, 16, int(max(1, min(255, TRAIL_FADE)))))
    screen.blit(fade_layer, (0, 0))

    # Re-trace the flowers only when R, r, or d actually changed
    shape_key = (round(OUTER_RING_R), round(INNER_WHEEL_R), round(PEN_OFFSET_D))
    if curve_cache.get("key") != shape_key:
        curve_cache["outer"] = trace_curve(*shape_key)
        curve_cache["inner"] = trace_curve(round(OUTER_RING_R * 0.6), max(2, round(INNER_WHEEL_R * 0.45)), PEN_OFFSET_D * 0.5)
        curve_cache["key"] = shape_key

    screen_width, screen_height = screen.get_size()
    center = (screen_width / 2, screen_height / 2)
    base_size = min(screen_width, screen_height) * 0.42
    rotation = elapsed_seconds * SPIN_SPEED * 2 * math.pi
    base_hue = HUE_SHIFT / 360 + elapsed_seconds * 0.02 + COLOR_DRIFT * 0.35
    thickness = max(1, int(round(LINE_WIDTH)))

    # Outer flower (Kick)
    outer_points, outer_extent = curve_cache["outer"]
    outer_screen = place_points(outer_points, center, base_size / outer_extent * (1 + OUTER_SWELL * 0.3), rotation)
    draw_curve(screen, outer_screen, base_hue, 0.55, 0.75 + OUTER_SWELL * 0.25, thickness, min(1.0, GLOW) * 0.35)

    # Inner flower (Bass): spins the other way, in the opposite color, and lights up when it swells
    inner_points, inner_extent = curve_cache["inner"]
    inner_screen = place_points(inner_points, center, base_size * 0.38 / inner_extent * (1 + INNER_SWELL * 0.6), -rotation * 1.6)
    draw_curve(screen, inner_screen, base_hue + 0.5, 0.6, 0.35 + INNER_SWELL * 0.65, max(1, thickness - 1), min(1.0, GLOW) * 0.25 * (0.4 + INNER_SWELL))

    # Sparkles (Highs): evenly spaced points along the outer line, flashing white
    if SPARKLE > 0.03:
        sparkle_count = max(1, int(SPARKLE_POINTS))
        for sparkle_index in range(sparkle_count):
            point_index = (sparkle_index * len(outer_screen) // sparkle_count + int(elapsed_seconds * 90)) % len(outer_screen)
            sparkle_x, sparkle_y = outer_screen[point_index]
            radius = 2 + SPARKLE * 7
            brightness = int(120 + SPARKLE * 135)
            pygame.draw.circle(screen, (brightness, brightness, brightness), (sparkle_x, sparkle_y), radius)


def main():
    """Open the window and run the animation loop."""
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Prizmathic Spirograph")
    clock = pygame.time.Clock()
    fade_layer = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    curve_cache = {}
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        draw_frame(screen, fade_layer, pygame.time.get_ticks() / 1000, curve_cache)
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()


if __name__ == "__main__":
    main()
