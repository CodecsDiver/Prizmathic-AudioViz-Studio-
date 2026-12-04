"""Spectrum Horizon · GPU: a retro sun over a scrolling grid, drawn by the graphics card.

Parts and their default audio:
  SUN_PULSE  - the sun swells and brightens               (Kick hits)
  GRID_RUSH  - the floor grid surges and flashes          (Bass hits)
  SKY_COLOR  - the sky slides through colors              (Mids level)
  STARS      - stars twinkle in the sky                   (Highs hits)
The mountains show the full spectrum. Sizes are in pixels on a 1080-pixel-tall canvas.
Open it in Prizmathic (it has no window of its own).
"""

# ---- Shape and look ----
SUN_SIZE = 220           # sun radius
GRID_SPEED = 0.6         # how fast the floor scrolls toward you
GRID_GLOW = 0.6          # brightness of the floor lines
MOUNTAIN_HEIGHT = 300    # how tall the mountains get at full volume
HUE_SHIFT = 300          # main color (degrees)
HORIZON = 0.58           # horizon height (0 = top, 1 = bottom)
STAR_DENSITY = 0.5       # how many stars fill the sky

# ---- Parts the music drives (0 = still) ----
SUN_PULSE = 0.0
GRID_RUSH = 0.0
SKY_COLOR = 0.0
STARS = 0.0

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["SUN_SIZE", "GRID_SPEED", "MOUNTAIN_HEIGHT", "HUE_SHIFT"],
    "ranges": {
        "SUN_SIZE": [40, 500], "GRID_SPEED": [0.0, 3.0], "GRID_GLOW": [0.0, 1.0], "MOUNTAIN_HEIGHT": [0, 700],
        "HUE_SHIFT": [0, 360], "HORIZON": [0.3, 0.8], "STAR_DENSITY": [0.0, 1.0],
        "SUN_PULSE": [0.0, 1.0], "GRID_RUSH": [0.0, 1.0], "SKY_COLOR": [0.0, 1.0], "STARS": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "SUN_PULSE", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "GRID_RUSH", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "SKY_COLOR", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "STARS", "amount": 1.0, "smoothing": 0.25, "mode": "hits"},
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

// Mountain height (pixels) at a left-right position (0-1): the spectrum mirrored around the middle
float mountain_height(float across) {
    float band = abs(across - 0.5) * 2.0;
    float level = spectrum(band);
    float song_total = spectrum(0.1) + spectrum(0.4) + spectrum(0.7);
    if (song_total < 0.001) level = 0.35 + 0.25 * sin(time * 0.7 + band * 16.0);    // idle rolling hills
    return clamp(level, 0.0, 1.0) * MOUNTAIN_HEIGHT;
}

vec3 visualize(vec2 point) {
    float down = (0.5 - point.y) * 1080.0;                 // pixels from the top
    float across = point.x / aspect + 0.5;                  // 0 = left edge, 1 = right edge
    float horizon = HORIZON * 1080.0;
    float sky_hue = HUE_SHIFT + SKY_COLOR * 90.0;
    vec3 color;

    if (down < horizon) {
        // Sky (Mids): a gradient that brightens toward the horizon
        float height_fraction = down / horizon;
        color = hsv(sky_hue - 40.0 + height_fraction * 48.0, 0.7, 0.08 + height_fraction * 0.35);

        // Stars (Highs): one possible star per cell, twinkling at its own phase
        vec2 cell = floor(vec2(point.x * 1080.0, down) / 40.0);
        float star_seed = cell.x * 31.0 + cell.y * 197.0;
        if (random_number(star_seed) < STAR_DENSITY * 0.35 && down < horizon * 0.7) {
            vec2 star = (cell + vec2(random_number(star_seed + 1.0), random_number(star_seed + 2.0))) * 40.0;
            float twinkle = 0.25 + 0.75 * STARS * (0.5 + 0.5 * sin(time * 9.0 + random_number(star_seed + 3.0) * 6.28));
            vec2 offset = vec2(point.x * 1080.0, down) - star;
            float star_shape = smoothstep(1.0 + twinkle * 2.5, 0.3, length(offset));
            float flare = twinkle * 9.0 * step(0.2, STARS);
            star_shape += step(abs(offset.y), 0.6) * step(abs(offset.x), flare) + step(abs(offset.x), 0.6) * step(abs(offset.y), flare);
            color += vec3(0.25 + twinkle * 0.75) * clamp(star_shape, 0.0, 1.0);
        }

        // Sun (Kick): swells and brightens, with horizontal cut-out stripes on its lower half
        float sun_radius = SUN_SIZE * (1.0 + SUN_PULSE * 0.35);
        vec2 sun_center = vec2(0.0, horizon - sun_radius * 0.35);
        vec2 from_sun = vec2(point.x * 1080.0, down) - sun_center;
        float sun_shape = smoothstep(sun_radius + 1.5, sun_radius - 1.5, length(from_sun));
        float stripe_position = from_sun.y / (sun_radius / 7.0);
        float stripe_index = floor(stripe_position);
        float in_stripe = from_sun.y > 0.0 ? step(fract(stripe_position) * (sun_radius / 7.0), 2.0 + stripe_index) : 0.0;
        vec3 sun_color = hsv(HUE_SHIFT + 60.0, 0.55 - SUN_PULSE * 0.25, 0.85 + SUN_PULSE * 0.15);
        color = mix(color, mix(sun_color, hsv(sky_hue - 20.0, 0.7, 0.3), in_stripe), sun_shape);
        color += hsv(HUE_SHIFT + 40.0, 0.6, 1.0) * 0.18 * exp(-max(length(from_sun) - sun_radius, 0.0) / 120.0) * (0.6 + SUN_PULSE);

        // Mountains: the spectrum, with a bright ridge line
        float ridge = horizon - mountain_height(across);
        float mountain_shape = smoothstep(ridge - 1.0, ridge + 1.0, down);
        color = mix(color, hsv(HUE_SHIFT - 60.0, 0.6, 0.18), mountain_shape);
        color = mix(color, hsv(HUE_SHIFT, 0.5, 0.9), smoothstep(2.0, 0.5, abs(down - ridge)));
    } else {
        // Floor grid (Bass): a flat floor seen in perspective, scrolling toward you; hits brighten and thicken it
        color = vec3(0.03, 0.016, 0.055);
        float below = max(down - horizon, 0.5);                              // pixels below the horizon
        float floor_depth = (1080.0 - horizon) / below;                      // 1 at the bottom edge, larger far away
        vec2 floor_point = vec2(point.x * 1080.0 / (1080.0 - horizon) * 2.4 * floor_depth,
                                floor_depth * 6.0 - time * GRID_SPEED * 6.0 * (1.0 + GRID_RUSH * 0.6));
        vec2 to_line = abs(fract(floor_point + 0.5) - 0.5) / max(fwidth(floor_point), vec2(0.0001));
        float line_width = 1.0 + GRID_RUSH * 2.0;
        float grid_line = 1.0 - smoothstep(line_width * 0.5, line_width * 0.5 + 1.0, min(to_line.x, to_line.y));
        // Fade lines out where they'd be packed tighter than the screen can show (near the horizon)
        float lines_per_pixel = max(fwidth(floor_point.x), fwidth(floor_point.y));
        float far_fade = (1.0 - smoothstep(0.12, 0.45, lines_per_pixel)) * smoothstep(0.0, 0.08, (down - horizon) / (1080.0 - horizon));
        vec3 grid_color = hsv(HUE_SHIFT, 0.65 - GRID_RUSH * 0.3, GRID_GLOW + GRID_RUSH * 0.4);
        color += grid_color * grid_line * far_fade;
        color += hsv(HUE_SHIFT, 0.6, 1.0) * 0.18 * exp(-(down - horizon) / 90.0) * (0.5 + GRID_RUSH);   // haze at the horizon
    }
    return color;
}
"""

if __name__ == "__main__":
    print("Spectrum Horizon · GPU is drawn by Prizmathic's graphics card. Open it in Prizmathic to see it.")
