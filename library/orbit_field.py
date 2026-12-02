"""Orbit Field: glowing bodies on tilted orbits, with four parts the music drives separately.

Parts and their default audio:
  CORE_FLASH     - the center star flashes and throws rays  (Kick hits)
  INNER_SWELL    - bodies on the inner orbits swell         (Bass hits)
  OUTER_SWELL    - bodies on the outer orbits swell & glow  (Mids level)
  GLINT          - every body glints white                  (Highs hits)

BODY_COUNT is read once at startup, so Prizmathic marks it "restart".
Runs on its own too:  python orbit_field.py
"""

import colorsys
import math
import random

import pygame

# ---- Shape and look ----
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 540
BODY_COUNT = 28          # number of orbiting bodies (restart to apply)
ORBIT_SPEED = 0.35       # how fast bodies travel
ORBIT_SPREAD = 1.0       # how far out the orbits reach
BODY_SIZE = 5            # body radius
TILT = 0.45              # how flattened the orbits look (0 = flat line, 1 = circle)
HUE_SHIFT = 190          # main color (degrees)
TRAIL_FADE = 18          # how quickly old frames fade

# ---- Parts the music drives (0 = still) ----
CORE_FLASH = 0.0
INNER_SWELL = 0.0
OUTER_SWELL = 0.0
GLINT = 0.0

INNER_ORBIT_LIMIT = 0.5  # bodies closer than this (0-1 of the reach) count as "inner"

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["ORBIT_SPEED", "ORBIT_SPREAD", "TILT", "BODY_COUNT"],
    "ranges": {
        "BODY_COUNT": [1, 120], "TILT": [0.05, 1.0], "TRAIL_FADE": [3, 120], "INNER_ORBIT_LIMIT": [0.15, 0.9],
        "CORE_FLASH": [0.0, 1.0], "INNER_SWELL": [0.0, 1.0], "OUTER_SWELL": [0.0, 1.0], "GLINT": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "CORE_FLASH", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "INNER_SWELL", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "OUTER_SWELL", "amount": 0.8, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "GLINT", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}


def make_bodies(body_count):
    """Create each body's orbit: distance, starting angle, speed, and color offset."""
    body_random = random.Random(7)
    return [
        {
            "distance": body_random.uniform(0.15, 1.0),
            "angle": body_random.uniform(0, 2 * math.pi),
            "speed": body_random.uniform(0.4, 1.4) * body_random.choice((-1, 1)),
            "hue_offset": body_random.uniform(-0.1, 0.1),
        }
        for _body in range(max(1, int(body_count)))
    ]


def draw_frame(screen, fade_layer, elapsed_seconds, bodies):
    """Fade, draw the core, then every body; inner and outer bodies answer to different parts."""
    fade_layer.fill((6, 8, 16, int(max(1, min(255, TRAIL_FADE)))))
    screen.blit(fade_layer, (0, 0))
    screen_width, screen_height = screen.get_size()
    center_x, center_y = screen_width / 2, screen_height / 2
    reach = min(screen_width, screen_height) * 0.45 * ORBIT_SPREAD

    # Core (Kick): flash plus rays
    core_radius = 9 * (1 + CORE_FLASH * 2.2)
    if CORE_FLASH > 0.05:
        for ray_index in range(12):
            ray_angle = ray_index * math.pi / 6 + elapsed_seconds * 0.5
            ray_length = core_radius + CORE_FLASH * 140
            pygame.draw.line(screen, (255, 220, 190), (center_x, center_y),
                             (center_x + math.cos(ray_angle) * ray_length, center_y + math.sin(ray_angle) * ray_length * TILT * 1.4), 3)
    pygame.draw.circle(screen, (255, 236, 210), (center_x, center_y), int(core_radius))

    for body in bodies:
        angle = body["angle"] + elapsed_seconds * ORBIT_SPEED * body["speed"] / max(0.2, body["distance"])
        body_x = center_x + math.cos(angle) * body["distance"] * reach * 1.6
        body_y = center_y + math.sin(angle) * body["distance"] * reach * TILT
        depth = (math.sin(angle) + 1) / 2  # 0 = far side, 1 = near side
        is_inner = body["distance"] < INNER_ORBIT_LIMIT
        swell = INNER_SWELL if is_inner else OUTER_SWELL
        # Inner bodies lean warm, outer bodies cool, so the two groups read as separate parts
        hue = HUE_SHIFT / 360 + body["hue_offset"] + (0.45 if is_inner else 0.0)
        red, green, blue = colorsys.hsv_to_rgb(hue % 1, 0.55, min(1.0, 0.4 + depth * 0.5 + swell * 0.3))
        radius = max(1, int(BODY_SIZE * (0.6 + depth * 0.6) * (1 + swell * 2.5)))
        pygame.draw.circle(screen, (int(red * 255), int(green * 255), int(blue * 255)), (body_x, body_y), radius)
        # Glint (Highs): a white star-flare across every body
        if GLINT > 0.05:
            brightness = int(160 + GLINT * 95)
            flare = radius + 3 + GLINT * 10
            pygame.draw.line(screen, (brightness, brightness, brightness), (body_x - flare, body_y), (body_x + flare, body_y), 2)
            pygame.draw.line(screen, (brightness, brightness, brightness), (body_x, body_y - flare), (body_x, body_y + flare), 2)


def main():
    """Open the window and run the animation loop."""
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Orbit Field")
    clock = pygame.time.Clock()
    fade_layer = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    bodies = make_bodies(BODY_COUNT)
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        draw_frame(screen, fade_layer, pygame.time.get_ticks() / 1000, bodies)
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()


if __name__ == "__main__":
    main()
