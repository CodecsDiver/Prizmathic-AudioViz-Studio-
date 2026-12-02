"""Spectrum Horizon: a retro sun over a scrolling grid, with four parts the music drives separately.

Parts and their default audio:
  SUN_PULSE  - the sun swells and brightens          (Kick hits)
  GRID_RUSH  - the floor grid surges forward and flashes (Bass hits)
  SKY_COLOR  - the sky slides through colors          (Mids level)
  STARS      - stars twinkle in the sky               (Highs hits)
The mountains show the full spectrum (PRISMATIC_SPECTRUM).
Runs on its own too, with gently rolling mountains.
"""

import colorsys
import math
import random

import pygame

# ---- Shape and look ----
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 540
SUN_SIZE = 110           # sun radius
GRID_SPEED = 0.6         # how fast the floor scrolls toward you
GRID_GLOW = 0.6          # brightness of the floor lines
MOUNTAIN_HEIGHT = 150    # how tall the mountains get at full volume
HUE_SHIFT = 300          # main color (degrees)
HORIZON = 0.58           # horizon height (0 = top, 1 = bottom)
STAR_COUNT = 70          # stars in the sky

# ---- Parts the music drives (0 = still) ----
SUN_PULSE = 0.0
GRID_RUSH = 0.0
SKY_COLOR = 0.0
STARS = 0.0

PRISMATIC_SPECTRUM = [0.0] * 32

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["SUN_SIZE", "GRID_SPEED", "MOUNTAIN_HEIGHT", "HUE_SHIFT"],
    "ranges": {
        "HORIZON": [0.3, 0.8], "GRID_GLOW": [0.0, 1.0],
        "SUN_PULSE": [0.0, 1.0], "GRID_RUSH": [0.0, 1.0], "SKY_COLOR": [0.0, 1.0], "STARS": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "SUN_PULSE", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "GRID_RUSH", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "SKY_COLOR", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "STARS", "amount": 1.0, "smoothing": 0.25, "mode": "hits"},
    ],
}


def hue_color(hue_degrees, saturation, brightness):
    """HSV (hue in degrees) to a pygame RGB tuple."""
    red, green, blue = colorsys.hsv_to_rgb((hue_degrees / 360) % 1, saturation, max(0.0, min(1.0, brightness)))
    return int(red * 255), int(green * 255), int(blue * 255)


def current_spectrum(elapsed_seconds):
    """The real spectrum when Prizmathic sends one, otherwise slow rolling hills."""
    if any(level > 0.001 for level in PRISMATIC_SPECTRUM):
        return PRISMATIC_SPECTRUM
    return [0.35 + 0.25 * math.sin(elapsed_seconds * 0.7 + band_index * 0.5) for band_index in range(32)]


def draw_frame(screen, elapsed_seconds, scene_state):
    """Draw sky, stars, sun, mountains, and the perspective grid floor."""
    screen_width, screen_height = screen.get_size()
    horizon_y = int(screen_height * HORIZON)
    sky_hue = HUE_SHIFT + SKY_COLOR * 90

    # Sky (Mids): vertical gradient in bands
    for band_index in range(24):
        band_top = int(horizon_y * band_index / 24)
        pygame.draw.rect(screen, hue_color(sky_hue - 40 + band_index * 2, 0.7, 0.08 + band_index / 24 * 0.35),
                         (0, band_top, screen_width, horizon_y // 24 + 2))

    # Stars (Highs): fixed positions, each twinkles at its own phase when STARS rises
    if len(scene_state["stars"]) != int(STAR_COUNT):
        star_random = random.Random(11)
        scene_state["stars"] = [(star_random.random(), star_random.random(), star_random.random() * 6.28) for _star in range(max(0, int(STAR_COUNT)))]
    for star_x, star_y, star_phase in scene_state["stars"]:
        twinkle = 0.25 + 0.75 * STARS * (0.5 + 0.5 * math.sin(elapsed_seconds * 9 + star_phase))
        brightness = int(60 + twinkle * 195)
        star_center = (star_x * screen_width, star_y * horizon_y * 0.7)
        pygame.draw.circle(screen, (brightness, brightness, brightness), star_center, 1 + twinkle * 2.5)
        if STARS > 0.2:  # bright cross flare on strong hits
            flare = twinkle * 9
            pygame.draw.line(screen, (brightness, brightness, brightness), (star_center[0] - flare, star_center[1]), (star_center[0] + flare, star_center[1]), 1)
            pygame.draw.line(screen, (brightness, brightness, brightness), (star_center[0], star_center[1] - flare), (star_center[0], star_center[1] + flare), 1)

    # Sun (Kick): swells and brightens, with horizontal cut-out stripes
    sun_radius = int(SUN_SIZE * (1 + SUN_PULSE * 0.35))
    sun_center = (screen_width // 2, horizon_y - int(sun_radius * 0.35))
    pygame.draw.circle(screen, hue_color(HUE_SHIFT + 60, 0.55 - SUN_PULSE * 0.25, 0.85 + SUN_PULSE * 0.15), sun_center, sun_radius)
    for stripe_index in range(6):
        stripe_y = sun_center[1] + stripe_index * sun_radius // 7
        pygame.draw.rect(screen, hue_color(sky_hue - 20, 0.7, 0.3), (0, stripe_y, screen_width, 2 + stripe_index))

    # Mountains: the full spectrum, mirrored around the center
    spectrum = current_spectrum(elapsed_seconds)
    mountain_points = [(0, horizon_y)]
    point_count = len(spectrum) * 2
    for point_index in range(point_count + 1):
        band_index = min(len(spectrum) - 1, abs(len(spectrum) - point_index))
        level = max(0.0, min(1.0, spectrum[band_index]))
        mountain_points.append((screen_width * point_index / point_count, horizon_y - level * MOUNTAIN_HEIGHT))
    mountain_points.append((screen_width, horizon_y))
    pygame.draw.polygon(screen, hue_color(HUE_SHIFT - 60, 0.6, 0.18), mountain_points)
    pygame.draw.lines(screen, hue_color(HUE_SHIFT, 0.5, 0.9), False, mountain_points[1:-1], 2)

    # Floor grid (Bass): surges forward and flashes brighter on each hit
    frame_seconds = max(0.0, elapsed_seconds - scene_state["last_time"])
    scene_state["last_time"] = elapsed_seconds
    scene_state["scroll"] = (scene_state["scroll"] + frame_seconds * GRID_SPEED * (1 + GRID_RUSH * 4)) % 1.0
    pygame.draw.rect(screen, (8, 4, 14), (0, horizon_y, screen_width, screen_height - horizon_y))
    grid_color = hue_color(HUE_SHIFT, 0.65 - GRID_RUSH * 0.3, GRID_GLOW + GRID_RUSH * 0.4)
    vanishing_x = screen_width / 2
    for column_index in range(-12, 13):
        pygame.draw.line(screen, grid_color, (vanishing_x + column_index * 8, horizon_y),
                         (vanishing_x + column_index * screen_width / 10, screen_height), 1 + int(GRID_RUSH * 2))
    for row_index in range(14):
        depth = (row_index + scene_state["scroll"]) / 14
        row_y = horizon_y + (screen_height - horizon_y) * depth * depth
        pygame.draw.line(screen, grid_color, (0, row_y), (screen_width, row_y), 1 + int(GRID_RUSH * 2))


def main():
    """Open the window and run the animation loop."""
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Spectrum Horizon")
    clock = pygame.time.Clock()
    scene_state = {"stars": [], "scroll": 0.0, "last_time": 0.0}
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        draw_frame(screen, pygame.time.get_ticks() / 1000, scene_state)
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()


if __name__ == "__main__":
    main()
