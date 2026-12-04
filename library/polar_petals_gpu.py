"""Polar Petals · GPU: a rose curve with a ring of spectrum bars, drawn by the graphics card.

Parts and their default audio:
  PETAL_SWELL  - the outer flower swells             (Kick hits)
  INNER_BLOOM  - a second, inner flower blooms       (Bass hits)
  BAR_COLOR    - the outer bars slide through colors (Mids level)
  TIP_SPARKLE  - dots flash at the petal tips        (Highs hits)
The ring of bars shows the full spectrum. Open it in Prizmathic (it has no window of its own).
"""

# ---- Shape and look ----
PETALS = 5               # number of petals
PETAL_LENGTH = 1.0       # how far the petals reach
ROTATION_SPEED = 0.06    # turns per second
LINE_WIDTH = 5.0         # thickness of the flower line (pixels)
HUE_SHIFT = 320          # main color (degrees)
SPECTRUM_HEIGHT = 0.6    # how tall the outer bars get at full volume

# ---- Parts the music drives (0 = still) ----
PETAL_SWELL = 0.0
INNER_BLOOM = 0.0
BAR_COLOR = 0.0
TIP_SPARKLE = 0.0

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["PETALS", "PETAL_LENGTH", "ROTATION_SPEED", "HUE_SHIFT"],
    "ranges": {
        "PETALS": [1, 12], "PETAL_LENGTH": [0.3, 1.4], "ROTATION_SPEED": [-0.3, 0.3], "LINE_WIDTH": [1.0, 16.0],
        "HUE_SHIFT": [0, 360], "SPECTRUM_HEIGHT": [0.0, 1.0],
        "PETAL_SWELL": [0.0, 1.0], "INNER_BLOOM": [0.0, 1.0], "BAR_COLOR": [0.0, 1.0], "TIP_SPARKLE": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "PETAL_SWELL", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "INNER_BLOOM", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "BAR_COLOR", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "TIP_SPARKLE", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
    ],
}

PRISMATIC_SHADER = """
// Hue in degrees, saturation and brightness 0-1, to a color
vec3 hsv(float hue_degrees, float saturation, float brightness) {
    vec3 channels = clamp(abs(mod(hue_degrees / 60.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
    return brightness * mix(vec3(1.0), channels, saturation);
}

// How close a point is to a rose curve r = length * |cos(lobes * angle)| (in pixels), corrected for the curve's slope
float rose_distance(float radius, float angle, float curve_length, float lobes) {
    float curve_radius = curve_length * abs(cos(lobes * angle));
    float slope = curve_length * lobes * abs(sin(lobes * angle)) / max(radius, 1.0);   // how sideways the curve runs here
    return abs(radius - curve_radius) / sqrt(1.0 + slope * slope);
}

vec3 visualize(vec2 point) {
    float unit = 1080.0 * 0.2;                                        // one plot unit, in pixels
    float radius = length(point) * 1080.0;
    float angle = atan(point.y, point.x);
    float rotation = time * ROTATION_SPEED * TAU;
    float petal_count = max(1.0, floor(PETALS + 0.5));
    vec3 color = vec3(0.047, 0.031, 0.063);                           // background

    // Ring of spectrum bars (all frequencies, mirrored), recolored by BAR_COLOR (Mids)
    float bar_position = fract(angle / TAU) * 64.0;
    float bar_number = floor(bar_position);
    float band = bar_number < 32.0 ? bar_number : 63.0 - bar_number;
    float level = spectrum(band / 31.0);
    float song_total = spectrum(0.1) + spectrum(0.4) + spectrum(0.7);
    if (song_total < 0.001) level = 0.3 + 0.2 * sin(time * 2.0 + band * 0.4);
    float bar_bottom = 1.55 * unit;
    float bar_top = bar_bottom + max(0.01, level) * SPECTRUM_HEIGHT * unit;
    float in_bar = step(abs(fract(bar_position) - 0.5), 0.375) * smoothstep(bar_bottom - 1.0, bar_bottom + 1.0, radius)
                 * smoothstep(bar_top + 1.0, bar_top - 1.0, radius);
    color = mix(color, hsv(HUE_SHIFT + 40.0 + BAR_COLOR * 140.0 + bar_number * 0.8, 0.5, 0.5 + level * 0.5), in_bar * 0.85);

    // Outer flower (Kick)
    float outer_length = PETAL_LENGTH * (1.0 + PETAL_SWELL * 0.35) * unit;
    float outer_line = smoothstep(LINE_WIDTH * 0.5 + 1.0, LINE_WIDTH * 0.5 - 1.0, rose_distance(radius, angle - rotation, outer_length, petal_count * 0.5));
    color = mix(color, hsv(HUE_SHIFT, 0.55, 0.75 + PETAL_SWELL * 0.25), outer_line);

    // Inner flower (Bass): twice the petals, counter-rotating, blooms out of the middle
    float inner_length = PETAL_LENGTH * (0.25 + INNER_BLOOM * 0.45) * unit;
    float inner_width = max(1.0, LINE_WIDTH * 0.7);
    float inner_line = smoothstep(inner_width * 0.5 + 1.0, inner_width * 0.5 - 1.0, rose_distance(radius, angle + rotation * 1.5, inner_length, petal_count));
    color = mix(color, hsv(HUE_SHIFT + 160.0, 0.6, 0.35 + INNER_BLOOM * 0.65), inner_line);

    // Tip sparkles (Highs): a dot on every petal tip
    float nearest_tip = floor((angle - rotation) / TAU * petal_count + 0.5);
    float tip_angle = rotation + nearest_tip * TAU / petal_count;
    vec2 tip = vec2(cos(tip_angle), sin(tip_angle)) * outer_length / 1080.0;
    float dot_size = 2.0 + TIP_SPARKLE * 12.0;
    float tip_shape = smoothstep(dot_size + 1.0, dot_size - 1.0, length(point - tip) * 1080.0);
    color = mix(color, vec3(1.0), tip_shape * min(1.0, 0.1 + TIP_SPARKLE));
    return color;
}
"""

if __name__ == "__main__":
    print("Polar Petals · GPU is drawn by Prizmathic's graphics card. Open it in Prizmathic to see it.")
