"""Particle Bloom: a fountain of glowing sparks with four parts the music drives separately.

Parts and their default audio:
  BURST          - a burst of extra sparks             (Kick hits)
  FOUNTAIN_LIFT  - the fountain shoots higher          (Bass level)
  HUE_DRIFT      - the spark colors slide              (Mids level)
  GLITTER        - white glitter flashes in the air    (Highs hits)
Runs on its own too:  python particle_bloom.py
"""

import colorsys
import math
import random

import pygame

# ---- Shape and look ----
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 540
EMIT_RATE = 60           # sparks per second at rest
PARTICLE_SPEED = 220     # launch speed (pixels per second)
SPREAD = 0.6             # how wide the fountain opens (0 = straight up)
GRAVITY = 140            # pull back down (pixels per second squared)
PARTICLE_SIZE = 3        # spark radius
LIFETIME = 2.2           # seconds a spark lives
HUE_SHIFT = 25           # base color (degrees)
TRAIL_FADE = 30          # how quickly old frames fade

# ---- Parts the music drives (0 = still) ----
BURST = 0.0
FOUNTAIN_LIFT = 0.0
HUE_DRIFT = 0.0
GLITTER = 0.0

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["EMIT_RATE", "PARTICLE_SPEED", "GRAVITY", "HUE_SHIFT"],
    "ranges": {
        "SPREAD": [0.0, 1.5], "TRAIL_FADE": [5, 120], "PARTICLE_SIZE": [1, 10],
        "BURST": [0.0, 1.0], "FOUNTAIN_LIFT": [0.0, 1.0], "HUE_DRIFT": [0.0, 1.0], "GLITTER": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "BURST", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
        {"slice": "Bass", "target": "FOUNTAIN_LIFT", "amount": 0.8, "smoothing": 0.5, "mode": "level"},
        {"slice": "Mids", "target": "HUE_DRIFT", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "GLITTER", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}


class Spark:
    """One glowing particle with a position, velocity, and age."""

    def __init__(self, origin_x, origin_y, launch_speed, size_boost=1.0):
        launch_angle = -math.pi / 2 + random.uniform(-SPREAD, SPREAD)
        self.position_x, self.position_y = origin_x, origin_y
        self.velocity_x = math.cos(launch_angle) * launch_speed * random.uniform(0.6, 1.1)
        self.velocity_y = math.sin(launch_angle) * launch_speed * random.uniform(0.6, 1.1)
        self.age = 0.0
        self.hue_offset = random.uniform(-0.06, 0.06)
        self.size_boost = size_boost  # burst sparks are bigger

    def update(self, frame_seconds):
        """Move the spark and age it."""
        self.velocity_y += GRAVITY * frame_seconds
        self.position_x += self.velocity_x * frame_seconds
        self.position_y += self.velocity_y * frame_seconds
        self.age += frame_seconds


def draw_frame(screen, fade_layer, frame_seconds, fountain_state):
    """Fade, spawn new sparks, move them, draw them, then add glitter."""
    fade_layer.fill((8, 6, 14, int(max(1, min(255, TRAIL_FADE)))))
    screen.blit(fade_layer, (0, 0))
    screen_width, screen_height = screen.get_size()
    origin_x, origin_y = screen_width / 2, screen_height * 0.85

    # Spawn: a steady stream, plus a burst while BURST (Kick) is up; FOUNTAIN_LIFT (Bass) adds height
    fountain_state["spawn_credit"] += EMIT_RATE * frame_seconds
    fountain_state["burst_credit"] = fountain_state.get("burst_credit", 0.0) + BURST * 1500 * frame_seconds
    launch_speed = PARTICLE_SPEED * (1 + FOUNTAIN_LIFT * 1.2)
    while fountain_state["spawn_credit"] >= 1:
        fountain_state["spawn_credit"] -= 1
        fountain_state["sparks"].append(Spark(origin_x, origin_y, launch_speed))
    while fountain_state["burst_credit"] >= 1:
        fountain_state["burst_credit"] -= 1
        fountain_state["sparks"].append(Spark(origin_x, origin_y, launch_speed * 1.4, size_boost=2.2))
    fountain_state["sparks"] = fountain_state["sparks"][-3000:]

    surviving_sparks = []
    for spark in fountain_state["sparks"]:
        spark.update(frame_seconds)
        life_left = 1 - spark.age / max(0.1, LIFETIME)
        if life_left <= 0 or spark.position_y > screen_height + 20:
            continue
        surviving_sparks.append(spark)
        hue = (HUE_SHIFT / 360 + HUE_DRIFT * 0.6 + spark.hue_offset + spark.age * 0.05) % 1
        red, green, blue = colorsys.hsv_to_rgb(hue, 0.6, life_left)
        radius = max(1, int(PARTICLE_SIZE * spark.size_boost * (0.5 + life_left * 0.5)))
        pygame.draw.circle(screen, (int(red * 255), int(green * 255), int(blue * 255)), (spark.position_x, spark.position_y), radius)
    fountain_state["sparks"] = surviving_sparks

    # Glitter (Highs): white specks flash across the upper half, separate from the fountain
    if GLITTER > 0.03:
        for _glitter in range(int(GLITTER * 40)):
            glitter_x = random.uniform(0, screen_width)
            glitter_y = random.uniform(0, screen_height * 0.6)
            brightness = int(150 + GLITTER * 105)
            pygame.draw.circle(screen, (brightness, brightness, brightness), (glitter_x, glitter_y), 1 + GLITTER * 3)


def main():
    """Open the window and run the animation loop."""
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Particle Bloom")
    clock = pygame.time.Clock()
    fade_layer = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    fountain_state = {"sparks": [], "spawn_credit": 0.0}
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        frame_seconds = min(0.1, clock.tick(60) / 1000)
        draw_frame(screen, fade_layer, frame_seconds, fountain_state)
        pygame.display.flip()
    pygame.quit()


if __name__ == "__main__":
    main()
