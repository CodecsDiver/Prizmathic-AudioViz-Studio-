"""Pulse Rings: a spinning spectrum flower with four parts the music drives separately.

Parts and their default audio:
  CORE_PULSE  - the glowing core swells and brightens      (Kick hits)
  RING_FIRE   - shock rings fire outward when this jumps   (Bass hits)
  BAR_COLOR   - the spectrum bars slide through colors     (Mids level)
  SPARKLE     - points twinkle at the tips of the bars     (Highs hits)
The bars themselves show the full spectrum (PRISMATIC_SPECTRUM).
Runs on its own too, with a gentle fake spectrum.
"""

import colorsys
import math
import random

import pygame

# ---- Shape and look ----
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 540
CORE_RADIUS = 70         # size of the middle
BAR_LENGTH = 140         # how far the spectrum bars reach at full volume
ROTATION_SPEED = 0.05    # turns per second
HUE = 285                # main color (degrees)
RING_SPEED = 260         # how fast rings travel outward (pixels per second)
RING_THRESHOLD = 0.35    # how high RING_FIRE must jump to fire a ring
TRAIL_FADE = 55          # how quickly old frames fade

# ---- Parts the music drives (0 = still) ----
CORE_PULSE = 0.0
RING_FIRE = 0.0
BAR_COLOR = 0.0
SPARKLE = 0.0

# 32 levels from low to high, filled by Prizmathic while a baked song plays
PRISMATIC_SPECTRUM = [0.0] * 32

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["CORE_RADIUS", "BAR_LENGTH", "HUE", "RING_SPEED"],
    "ranges": {
        "RING_THRESHOLD": [0.05, 1.0], "TRAIL_FADE": [5, 120], "ROTATION_SPEED": [-0.5, 0.5],
        "CORE_PULSE": [0.0, 1.0], "RING_FIRE": [0.0, 1.0], "BAR_COLOR": [0.0, 1.0], "SPARKLE": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "CORE_PULSE", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "RING_FIRE", "amount": 1.0, "smoothing": 0.0, "mode": "hits"},
        {"slice": "Mids", "target": "BAR_COLOR", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "SPARKLE", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}


def color_from_hue(hue_degrees, saturation, brightness):
    """HSV (hue in degrees) to a pygame RGB tuple."""
    red, green, blue = colorsys.hsv_to_rgb((hue_degrees / 360) % 1, saturation, max(0.0, min(1.0, brightness)))
    return int(red * 255), int(green * 255), int(blue * 255)


def current_spectrum(elapsed_seconds):
    """The real spectrum when Prizmathic sends one, otherwise a soft idle wave so the file runs alone."""
    if any(level > 0.001 for level in PRISMATIC_SPECTRUM):
        return PRISMATIC_SPECTRUM
    return [0.25 + 0.2 * math.sin(elapsed_seconds * 2 + band_index * 0.4) for band_index in range(32)]


def draw_frame(screen, fade_layer, elapsed_seconds, ring_state):
    """Fade, then draw the rings, the spectrum bars, the sparkles, and the core."""
    fade_layer.fill((10, 6, 18, int(max(1, min(255, TRAIL_FADE)))))
    screen.blit(fade_layer, (0, 0))
    screen_width, screen_height = screen.get_size()
    center = (screen_width / 2, screen_height / 2)
    frame_seconds = max(0.0, elapsed_seconds - ring_state["last_time"])
    ring_state["last_time"] = elapsed_seconds

    # Rings (Bass): fire one when RING_FIRE jumps above the threshold
    above_threshold = RING_FIRE >= RING_THRESHOLD
    if above_threshold and not ring_state["was_above"]:
        ring_state["rings"].append([CORE_RADIUS, min(1.0, RING_FIRE)])
    ring_state["was_above"] = above_threshold
    farthest = math.hypot(screen_width, screen_height) / 2
    ring_state["rings"] = [[radius + RING_SPEED * frame_seconds, strength] for radius, strength in ring_state["rings"] if radius < farthest]
    for radius, strength in ring_state["rings"]:
        fade = max(0.0, 1 - radius / farthest)
        pygame.draw.circle(screen, color_from_hue(HUE + 40, 0.45, fade * (0.5 + strength * 0.5)), center, int(radius), 3 + int(strength * 6))

    # Spectrum bars (all frequencies), recolored by BAR_COLOR (Mids)
    spectrum = current_spectrum(elapsed_seconds)
    rotation = elapsed_seconds * ROTATION_SPEED * 2 * math.pi
    core = CORE_RADIUS * (1 + CORE_PULSE * 0.35)
    bar_total = len(spectrum) * 2
    bar_tips = []
    for bar_index in range(bar_total):
        band_index = bar_index if bar_index < len(spectrum) else bar_total - 1 - bar_index
        level = max(0.0, min(1.0, spectrum[band_index]))
        angle = rotation + 2 * math.pi * bar_index / bar_total
        inner_point = (center[0] + math.cos(angle) * core, center[1] + math.sin(angle) * core)
        tip_distance = core + 6 + level * BAR_LENGTH
        outer_point = (center[0] + math.cos(angle) * tip_distance, center[1] + math.sin(angle) * tip_distance)
        bar_hue = HUE + BAR_COLOR * 140 + band_index * 3
        pygame.draw.line(screen, color_from_hue(bar_hue, 0.65, 0.55 + level * 0.45), inner_point, outer_point, 4)
        bar_tips.append(outer_point)

    # Sparkles (Highs): a changing handful of bar tips twinkle white
    if SPARKLE > 0.03:
        twinkle_random = random.Random(int(elapsed_seconds * 12))
        for tip_x, tip_y in twinkle_random.sample(bar_tips, k=min(len(bar_tips), 6 + int(SPARKLE * 18))):
            brightness = int(140 + SPARKLE * 115)
            pygame.draw.circle(screen, (brightness, brightness, brightness), (tip_x, tip_y), 2 + SPARKLE * 6)

    # Core (Kick): swells and brightens on every hit
    pygame.draw.circle(screen, color_from_hue(HUE, 0.35, 0.35 + CORE_PULSE * 0.5), center, int(core * 0.8))
    pygame.draw.circle(screen, color_from_hue(HUE, 0.25, 0.8 + CORE_PULSE * 0.2), center, int(core * 0.8), 2 + int(CORE_PULSE * 4))


def main():
    """Open the window and run the animation loop."""
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Pulse Rings")
    clock = pygame.time.Clock()
    fade_layer = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    ring_state = {"rings": [], "was_above": False, "last_time": 0.0}
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        draw_frame(screen, fade_layer, pygame.time.get_ticks() / 1000, ring_state)
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()


if __name__ == "__main__":
    main()
