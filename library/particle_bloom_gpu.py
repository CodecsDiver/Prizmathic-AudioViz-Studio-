"""Particle Bloom · GPU: a fountain of glowing sparks, drawn by the graphics card.

Parts and their default audio:
  BURST          - sparks flare bigger and brighter    (Kick hits)
  FOUNTAIN_LIFT  - the fountain shoots higher          (Bass level)
  HUE_DRIFT      - the spark colors slide              (Mids level)
  GLITTER        - white glitter flashes in the air    (Highs hits)
Every spark's path is worked out from time alone, so exports match the preview exactly.
Sizes are in pixels on a 1080-pixel-tall canvas. Open it in Prizmathic (it has no window of its own).
"""

# ---- Shape and look ----
SPARK_COUNT = 180        # sparks in the air at once
TRAIL_LENGTH = 0.12      # streak behind each spark (seconds of travel)
PARTICLE_SPEED = 440     # launch speed (pixels per second)
SPREAD = 0.6             # how wide the fountain opens (0 = straight up)
GRAVITY = 280            # pull back down (pixels per second squared)
PARTICLE_SIZE = 6        # spark radius
LIFETIME = 2.2           # seconds a spark lives
HUE_SHIFT = 25           # base color (degrees)
ORIGIN_HEIGHT = 0.85     # where the fountain starts (0 = top, 1 = bottom)

# ---- Parts the music drives (0 = still) ----
BURST = 0.0
FOUNTAIN_LIFT = 0.0
HUE_DRIFT = 0.0
GLITTER = 0.0

PRISMATIC_PRESET = {
    "version": 2,
    "sliders": ["SPARK_COUNT", "PARTICLE_SPEED", "GRAVITY", "HUE_SHIFT"],
    "ranges": {
        "SPARK_COUNT": [10, 300], "PARTICLE_SPEED": [50, 1200], "SPREAD": [0.0, 1.5], "GRAVITY": [-400, 1000],
        "PARTICLE_SIZE": [1, 20], "LIFETIME": [0.3, 6.0], "TRAIL_LENGTH": [0.0, 0.5], "HUE_SHIFT": [0, 360], "ORIGIN_HEIGHT": [0.3, 1.0],
        "BURST": [0.0, 1.0], "FOUNTAIN_LIFT": [0.0, 1.0], "HUE_DRIFT": [0.0, 1.0], "GLITTER": [0.0, 1.0],
    },
    "routes": [
        {"slice": "Kick", "target": "BURST", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
        {"slice": "Bass", "target": "FOUNTAIN_LIFT", "amount": 0.8, "smoothing": 0.5, "mode": "level"},
        {"slice": "Mids", "target": "HUE_DRIFT", "amount": 0.7, "smoothing": 0.6, "mode": "level"},
        {"slice": "Highs", "target": "GLITTER", "amount": 1.0, "smoothing": 0.2, "mode": "hits"},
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

// Distance from a point to the line segment between two points
float segment_distance(vec2 point, vec2 segment_start, vec2 segment_end) {
    vec2 along = segment_end - segment_start;
    float amount = clamp(dot(point - segment_start, along) / max(dot(along, along), 0.0001), 0.0, 1.0);
    return length(point - segment_start - along * amount);
}

vec3 visualize(vec2 point) {
    vec2 pixel = point * 1080.0;                                    // pixels from the middle, y up
    vec2 origin = vec2(0.0, (0.5 - ORIGIN_HEIGHT) * 1080.0);
    vec3 color = vec3(0.03, 0.024, 0.055);                          // background
    float lifetime = max(0.1, LIFETIME);
    float launch_speed = PARTICLE_SPEED * (1.0 + FOUNTAIN_LIFT * 1.2);

    // Each spark loops through its life on its own schedule; a new cycle gets new random numbers
    for (int spark = 0; spark < 300; spark++) {
        if (float(spark) >= SPARK_COUNT) break;
        float cycle_position = time / lifetime + float(spark) / max(SPARK_COUNT, 1.0);
        float cycle = floor(cycle_position);
        float age = (cycle_position - cycle) * lifetime;
        float seed = float(spark) * 7.0 + cycle * 131.0;
        float launch_angle = PI * 0.5 + (random_number(seed) * 2.0 - 1.0) * SPREAD;
        float speed = launch_speed * (0.6 + 0.5 * random_number(seed + 3.0));
        vec2 launch = vec2(cos(launch_angle), sin(launch_angle)) * speed;
        vec2 position = origin + launch * age - vec2(0.0, 0.5 * GRAVITY * age * age);
        float trail_age = max(age - TRAIL_LENGTH, 0.0);
        vec2 trail_start = origin + launch * trail_age - vec2(0.0, 0.5 * GRAVITY * trail_age * trail_age);
        float life_left = 1.0 - age / lifetime;
        float size = PARTICLE_SIZE * (0.5 + life_left * 0.5) * (1.0 + BURST * 1.2);
        float distance_to_spark = segment_distance(pixel, trail_start, position);
        float glow = smoothstep(size, size * 0.3, distance_to_spark) + 0.35 * exp(-distance_to_spark / (size * 2.5));
        float hue = HUE_SHIFT + HUE_DRIFT * 216.0 + (random_number(seed + 5.0) - 0.5) * 43.0 + age * 18.0;
        color += hsv(hue, 0.6, life_left * (0.8 + BURST * 0.6)) * glow;
    }

    // Glitter (Highs): white specks flash across the upper part, in a few spots that change each beat of time
    if (GLITTER > 0.03) {
        vec2 cell = floor(pixel / 54.0);
        float flash_seed = cell.x * 17.0 + cell.y * 113.0 + floor(time * 10.0) * 7.0;
        if (pixel.y > -0.1 * 1080.0 && random_number(flash_seed) < GLITTER * 0.12) {
            vec2 speck = (cell + vec2(random_number(flash_seed + 1.0), random_number(flash_seed + 2.0))) * 54.0;
            float speck_size = 1.5 + GLITTER * 3.0;
            color += vec3(0.6 + GLITTER * 0.4) * smoothstep(speck_size, speck_size * 0.3, length(pixel - speck));
        }
    }
    return color;
}
"""

if __name__ == "__main__":
    print("Particle Bloom · GPU is drawn by Prizmathic's graphics card. Open it in Prizmathic to see it.")
