"""Orbit Field · GPU: glowing bodies on tilted orbits, drawn by the graphics card.

Parts and their default audio:
  CORE_FLASH     - the center star flashes and throws rays  (Kick hits)
  INNER_SWELL    - bodies on the inner orbits swell         (Bass hits)
  OUTER_SWELL    - bodies on the outer orbits swell & glow  (Mids level)
  GLINT          - every body glints white                  (Highs hits)
Unlike the Python version, BODY_COUNT changes live. Sizes are in pixels on a 1080-pixel-tall canvas.
Open it in Prizmathic (it has no window of its own).
"""

# ---- Shape and look ----
BODY_COUNT = 28          # number of orbiting bodies
ORBIT_SPEED = 0.35       # how fast bodies travel
ORBIT_SPREAD = 1.0       # how far out the orbits reach
BODY_SIZE = 10           # body radius
TILT = 0.45              # how flattened the orbits look (0 = flat line, 1 = circle)
HUE_SHIFT = 190          # main color (degrees)
INNER_ORBIT_LIMIT = 0.5  # bodies closer than this (0-1 of the reach) count as "inner"

# ---- Parts the music drives (0 = still) ----
CORE_FLASH = 0.0
INNER_SWELL = 0.0
OUTER_SWELL = 0.0
GLINT = 0.0

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["ORBIT_SPEED", "ORBIT_SPREAD", "TILT", "BODY_COUNT"],
    "ranges": {
        "BODY_COUNT": [1, 120], "ORBIT_SPEED": [-2.0, 2.0], "ORBIT_SPREAD": [0.2, 2.0], "BODY_SIZE": [2, 40],
        "TILT": [0.05, 1.0], "HUE_SHIFT": [0, 360], "INNER_ORBIT_LIMIT": [0.15, 0.9],
        "CORE_FLASH": [0.0, 1.0], "INNER_SWELL": [0.0, 1.0], "OUTER_SWELL": [0.0, 1.0], "GLINT": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "CORE_FLASH", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Bass", "target": "INNER_SWELL", "amount": 1.0, "smoothing": 0.35, "mode": "hits"},
        {"slice": "Mids", "target": "OUTER_SWELL", "amount": 0.8, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "GLINT", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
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

vec3 visualize(vec2 point) {
    vec2 pixel = point * 1080.0;
    vec3 color = vec3(0.024, 0.03, 0.063);                              // background
    float reach = 1080.0 * 0.45 * ORBIT_SPREAD;

    // Core (Kick): a hot star with rays that shoot out on hits
    float core_radius = 18.0 * (1.0 + CORE_FLASH * 2.2);
    float from_core = length(pixel);
    float ray_angle = atan(pixel.y / max(TILT * 1.4, 0.05), pixel.x) - time * 0.5;
    float rays = pow(abs(cos(ray_angle * 6.0)), 40.0) * smoothstep(core_radius + CORE_FLASH * 280.0, core_radius, from_core);
    color += vec3(1.0, 0.86, 0.75) * rays * CORE_FLASH;
    color += vec3(1.0, 0.86, 0.75) * 0.35 * exp(-from_core / (core_radius * 2.5));
    color = mix(color, vec3(1.0, 0.93, 0.82), smoothstep(core_radius + 1.5, core_radius - 1.5, from_core));

    // Bodies: each orbit's distance, phase, speed, and color come from its number
    for (int body = 0; body < 120; body++) {
        if (float(body) >= BODY_COUNT) break;
        float seed = float(body) * 3.7 + 1.0;
        float distance_fraction = 0.15 + 0.85 * random_number(seed);
        float start_angle = random_number(seed + 1.0) * TAU;
        float direction = random_number(seed + 2.0) < 0.5 ? -1.0 : 1.0;
        float speed = (0.4 + random_number(seed + 3.0)) * direction;
        float angle = start_angle + time * ORBIT_SPEED * speed / max(0.2, distance_fraction);
        vec2 position = vec2(cos(angle) * distance_fraction * reach * 1.6, sin(angle) * distance_fraction * reach * TILT);
        float near_side = (1.0 - sin(angle)) * 0.5;                    // 1 = near (lower), 0 = far
        bool is_inner = distance_fraction < INNER_ORBIT_LIMIT;
        float swell = is_inner ? INNER_SWELL : OUTER_SWELL;
        float hue = HUE_SHIFT + (random_number(seed + 4.0) - 0.5) * 72.0 + (is_inner ? 162.0 : 0.0);
        float radius = BODY_SIZE * (0.6 + near_side * 0.6) * (1.0 + swell * 2.5);
        vec2 offset = pixel - position;
        float body_shape = smoothstep(radius + 1.0, radius - 1.0, length(offset));
        vec3 body_color = hsv(hue, 0.55, min(1.0, 0.4 + near_side * 0.5 + swell * 0.3));
        color = mix(color, body_color, body_shape);
        color += body_color * 0.25 * exp(-length(offset) / (radius * 1.5)) * (0.4 + swell);
        // Glint (Highs): a white cross-flare on every body
        float flare = (radius + 6.0 + GLINT * 20.0) * step(0.05, GLINT);
        float cross_shape = step(abs(offset.y), 1.2) * step(abs(offset.x), flare) + step(abs(offset.x), 1.2) * step(abs(offset.y), flare);
        color += vec3(0.63 + GLINT * 0.37) * clamp(cross_shape, 0.0, 1.0) * GLINT;
    }
    return color;
}
"""

if __name__ == "__main__":
    print("Orbit Field · GPU is drawn by Prizmathic's graphics card. Open it in Prizmathic to see it.")
