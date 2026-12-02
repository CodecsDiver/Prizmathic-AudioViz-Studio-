// Prismatic layer effects: every distortion and color effect in ONE pass (each one off at 0).
// Order: kaleidoscope -> pixelate -> wave -> ripple (these bend WHERE we sample)
//        -> chromatic split -> hue shift (these change the COLOR we sample)
//        -> blend mode (how this layer combines with the layers under it).
// Compiled to layer_effects.frag.qsb with:  pyside6-qsb --glsl "100 es,120,150" --hlsl 50 --msl 12 -o layer_effects.frag.qsb layer_effects.frag
#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float kaleidoscope;   // 0-1: blend into a 6-way mirrored kaleidoscope
    float pixelate;       // 0-1: block size from 1 to 40 pixels
    float wave;           // 0-1: wavy sideways/vertical bending
    float ripple;         // 0-1: rings spreading from the center
    float chroma;         // 0-1: red/blue split away from the center
    float hueShift;       // 0-1: rotate colors around the color wheel (1 = full turn)
    float time;           // seconds on the motion clock, animates wave and ripple
    vec2 resolution;      // layer size in pixels
    float blendMode;      // 0 normal, 1 add, 2 screen, 3 multiply
};

layout(binding = 1) uniform sampler2D source;

const float TWO_PI = 6.28318530718;

// Fold the picture into mirrored wedges around the center
vec2 kaleidoscope_coordinates(vec2 coordinates, float aspect) {
    vec2 centered = (coordinates - 0.5) * vec2(aspect, 1.0);
    float radius = length(centered);
    float angle = atan(centered.y, centered.x);
    float wedge = TWO_PI / 6.0;
    angle = mod(angle, wedge);
    angle = abs(angle - wedge * 0.5);
    vec2 folded = vec2(cos(angle), sin(angle)) * radius;
    return folded / vec2(aspect, 1.0) + 0.5;
}

// Rotate a color's hue (YIQ rotation keeps brightness steady)
vec3 rotate_hue(vec3 color, float turns) {
    float angle = turns * TWO_PI;
    mat3 to_yiq = mat3(0.299, 0.596, 0.211, 0.587, -0.274, -0.523, 0.114, -0.322, 0.312);
    mat3 from_yiq = mat3(1.0, 1.0, 1.0, 0.956, -0.272, -1.106, 0.621, -0.647, 1.703);
    vec3 yiq = to_yiq * color;
    float cosine = cos(angle);
    float sine = sin(angle);
    yiq.yz = vec2(yiq.y * cosine - yiq.z * sine, yiq.y * sine + yiq.z * cosine);
    return from_yiq * yiq;
}

void main() {
    float aspect = resolution.x / max(resolution.y, 1.0);
    vec2 coordinates = qt_TexCoord0;

    if (kaleidoscope > 0.001) {
        coordinates = mix(coordinates, kaleidoscope_coordinates(coordinates, aspect), clamp(kaleidoscope * 3.0, 0.0, 1.0));
    }
    if (pixelate > 0.001) {
        vec2 block = vec2(1.0 + pixelate * 39.0) / resolution;
        coordinates = (floor(coordinates / block) + 0.5) * block;
    }
    if (wave > 0.001) {
        coordinates.x += sin(coordinates.y * 18.0 + time * 3.0) * wave * 0.03;
        coordinates.y += sin(coordinates.x * 14.0 + time * 2.3) * wave * 0.02;
    }
    if (ripple > 0.001) {
        vec2 from_center = (coordinates - 0.5) * vec2(aspect, 1.0);
        float distance_from_center = length(from_center);
        vec2 direction = distance_from_center > 0.0001 ? from_center / distance_from_center : vec2(0.0);
        float rings = sin(distance_from_center * 45.0 - time * 9.0);
        coordinates += direction / vec2(aspect, 1.0) * rings * ripple * 0.018;
    }

    vec4 color;
    if (chroma > 0.001) {
        vec2 split = (coordinates - 0.5) * chroma * 0.04;
        vec4 middle = texture(source, coordinates);
        color = vec4(texture(source, coordinates + split).r, middle.g, texture(source, coordinates - split).b, middle.a);
        color.a = max(color.a, max(color.r, color.b));
    } else {
        color = texture(source, coordinates);
    }
    if (hueShift > 0.001) {
        color.rgb = rotate_hue(color.rgb, hueShift);
    }
    color *= qt_Opacity;

    // Blend modes, using Qt's premultiplied blending (result = layer + below x (1 - layer alpha)):
    if (blendMode > 0.5 && blendMode < 1.5) {
        // Add: alpha 0 means "below" is kept in full and this layer's light is added on top
        color.a = 0.0;
    } else if (blendMode > 1.5 && blendMode < 2.5) {
        // Screen (close match): below is darkened only by how bright this layer is
        color.a = max(color.r, max(color.g, color.b));
    } else if (blendMode > 2.5) {
        // Multiply (by brightness): no light added, below is scaled by this layer's brightness
        float coverage = color.a;
        float brightness = coverage > 0.0001 ? dot(color.rgb / coverage, vec3(0.299, 0.587, 0.114)) : 1.0;
        color = vec4(0.0, 0.0, 0.0, coverage * (1.0 - brightness));
    }
    fragColor = color;
}
