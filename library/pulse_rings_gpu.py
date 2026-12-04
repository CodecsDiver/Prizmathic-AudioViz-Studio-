"""Pulse Rings · GPU: the spinning spectrum flower, drawn by the graphics card.

Same idea and parts as Pulse Rings, as a shader, so it stays smooth at any canvas size:
  CORE_PULSE  - the glowing core swells and brightens      (Kick hits)
  RING_FIRE   - the rings flowing outward flare up         (Bass hits)
  BAR_COLOR   - the spectrum bars slide through colors     (Mids level)
  SPARKLE     - points twinkle at the tips of the bars     (Highs hits)
Sizes are in pixels on a 1080-pixel-tall canvas. Open it in Prizmathic (it has no window of its own).
"""

# ---- Shape and look ----
CORE_RADIUS = 140        # size of the middle
BAR_LENGTH = 280         # how far the spectrum bars reach at full volume
BAR_COUNT = 64           # bars around the circle
ROTATION_SPEED = 0.05    # turns per second
HUE = 285                # main color (degrees)
RING_SPEED = 520         # how fast rings travel outward (pixels per second)
RING_COUNT = 4           # rings on screen at once
GLOW = 0.6               # soft light around the core

# ---- Parts the music drives (0 = still) ----
CORE_PULSE = 0.0
RING_FIRE = 0.0
BAR_COLOR = 0.0
SPARKLE = 0.0

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["CORE_RADIUS", "BAR_LENGTH", "HUE", "RING_SPEED"],
    "ranges": {
        "CORE_RADIUS": [20, 400], "BAR_LENGTH": [20, 600], "BAR_COUNT": [8, 128], "ROTATION_SPEED": [-0.5, 0.5],
        "HUE": [0, 360], "RING_SPEED": [0, 1500], "RING_COUNT": [0, 10], "GLOW": [0.0, 2.0],
        "CORE_PULSE": [0.0, 1.0], "RING_FIRE": [0.0, 1.0], "BAR_COLOR": [0.0, 1.0], "SPARKLE": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "CORE_PULSE", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "RING_FIRE", "amount": 1.0, "smoothing": 0.0, "mode": "hits"},
        {"slice": "Mids", "target": "BAR_COLOR", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "SPARKLE", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}

PRISMATIC_SHADER = """
// Hue in degrees, saturation and brightness 0-1, to a color
vec3 hsv(float hue_degrees, float saturation, float brightness) {
    vec3 channels = clamp(abs(mod(hue_degrees / 60.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
    return brightness * mix(vec3(1.0), channels, saturation);
}

// A repeatable 0-1 number for any seed
float random_number(float seed) {
    return fract(sin(seed * 12.9898) * 43758.5453);
}

// The real spectrum while a baked song plays, otherwise a soft idle wave
float bar_level(float band) {
    float level = spectrum(band / 31.0);
    float song_total = spectrum(0.1) + spectrum(0.3) + spectrum(0.5) + spectrum(0.7) + spectrum(0.9);
    return song_total > 0.001 ? level : 0.25 + 0.2 * sin(time * 2.0 + band * 0.4);
}

vec3 visualize(vec2 point) {
    float radius = length(point) * 1080.0;                  // distance from the middle, in pixels
    float angle = atan(point.y, point.x);
    float core = CORE_RADIUS * (1.0 + CORE_PULSE * 0.35);
    vec3 color = vec3(0.04, 0.024, 0.07);                   // background

    // Rings flowing outward; Bass hits make them flare
    float farthest = 0.5 * length(vec2(aspect, 1.0)) * 1080.0;
    for (int ring = 0; ring < 10; ring++) {
        if (float(ring) >= RING_COUNT) break;
        float travel = fract(time * RING_SPEED / max(farthest, 1.0) + float(ring) / max(RING_COUNT, 1.0));
        float ring_radius = core + travel * farthest;
        float width = 3.0 + RING_FIRE * 6.0;
        float line = smoothstep(width, 0.0, abs(radius - ring_radius));
        color += hsv(HUE + 40.0, 0.45, 1.0) * line * (1.0 - travel) * (0.12 + RING_FIRE * 0.88);
    }

    // Spectrum bars around the core, mirrored so low frequencies sit on both sides
    float bars = max(8.0, floor(BAR_COUNT));
    float turn = time * ROTATION_SPEED * TAU;
    float bar_position = fract((angle - turn) / TAU) * bars;
    float bar_number = floor(bar_position);
    float half_count = bars * 0.5;
    float band = (bar_number < half_count ? bar_number : bars - 1.0 - bar_number) / max(half_count - 1.0, 1.0) * 31.0;
    float level = clamp(bar_level(band), 0.0, 1.0);
    float tip = core + 6.0 + level * BAR_LENGTH;
    float across = abs(fract(bar_position) - 0.5) * TAU * radius / bars;       // pixels from the bar's middle
    float bar_shape = smoothstep(core - 1.0, core + 1.0, radius) * smoothstep(tip + 1.5, tip - 1.5, radius)
                    * smoothstep(2.6, 1.4, across);
    color = mix(color, hsv(HUE + BAR_COLOR * 140.0 + band * 3.0, 0.65, 0.55 + level * 0.45), bar_shape);

    // Sparkles (Highs): a changing handful of bar tips twinkle white
    float twinkle_seed = bar_number + floor(time * 12.0) * 131.0;
    if (SPARKLE > 0.03 && random_number(twinkle_seed) < (6.0 + SPARKLE * 18.0) / bars) {
        float dot_size = 2.0 + SPARKLE * 6.0;
        float tip_angle = turn + (bar_number + 0.5) / bars * TAU;
        vec2 tip_point = vec2(cos(tip_angle), sin(tip_angle)) * tip / 1080.0;
        float sparkle_shape = smoothstep(dot_size, dot_size * 0.4, length(point - tip_point) * 1080.0);
        color = mix(color, vec3(0.55 + SPARKLE * 0.45), sparkle_shape);
    }

    // Core (Kick): a soft glow, a filled disc, and a bright edge
    float core_edge = core * 0.8;
    color += hsv(HUE, 0.5, 1.0) * GLOW * 0.25 * exp(-max(radius - core_edge, 0.0) / (core * 0.6)) * (0.5 + CORE_PULSE);
    color = mix(color, hsv(HUE, 0.35, 0.35 + CORE_PULSE * 0.5), smoothstep(core_edge + 1.0, core_edge - 1.0, radius));
    float edge_width = 2.0 + CORE_PULSE * 4.0;
    color = mix(color, hsv(HUE, 0.25, 0.8 + CORE_PULSE * 0.2), smoothstep(edge_width, edge_width - 1.5, abs(radius - core_edge)));
    return color;
}
"""

if __name__ == "__main__":
    print("Pulse Rings · GPU is drawn by Prizmathic's graphics card. Open it in Prizmathic to see it.")
