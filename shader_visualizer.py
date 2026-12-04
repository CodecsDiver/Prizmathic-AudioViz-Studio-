"""GPU visualizers: .py files whose picture is drawn by a shader on the graphics card.

A GPU visualizer is a normal .py file with settings at the top (they become sliders, routes, looks...)
and a PRISMATIC_SHADER string holding GLSL code with one function:

    vec3 visualize(vec2 point)

`point` is the pixel's position: (0, 0) in the middle, y up, and 1.0 = the canvas height
(so the top edge is y = 0.5 on any canvas shape). Return the pixel's color (0-1 each).
Inside the code you can use:
    every setting by its name (RING_COUNT, PULSE, ...)   their live values, music routes included
    time                                                  seconds of motion (follows pause / slow / fast)
    resolution                                            canvas size in pixels
    aspect                                                canvas width / height
    spectrum(position)                                    the song's level (0-1) from low (0) to high (1)
                                                          frequencies, only inside your wheel slices
Prizmathic wraps this into a full shader, compiles it with qsb, and draws it as the visualizer layer.
"""

import ast
import hashlib
import re
import subprocess
import sys
from pathlib import Path

SHADER_NAME = "PRISMATIC_SHADER"
SETTING_SLOTS = 32           # settings a shader can use (8 vec4 uniforms)
SPECTRUM_BANDS = 32          # spectrum levels passed in (8 vec4 uniforms)


def find_shader_code(source_text):
    """(the GLSL code, the .py line it starts on) from a file's PRISMATIC_SHADER string, or (None, 0)."""
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return None, 0
    for statement in tree.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id == SHADER_NAME
                and isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str)):
            # Line 1 of the shader code is the line the string opens on
            return statement.value.value, statement.value.lineno
    return None, 0


def settings_used_by(shader_code, setting_names):
    """The settings the shader code actually mentions, in a fixed order (these become its uniforms)."""
    return [name for name in setting_names if re.search(rf"\b{re.escape(name)}\b", shader_code)][:SETTING_SLOTS]


def build_fragment_source(shader_code, setting_names):
    """The full GLSL file: Qt's uniform block, settings as names, helpers, the user's code, and main()."""
    setting_lines = [f"#define {name} (p{index // 4}.{'xyzw'[index % 4]})" for index, name in enumerate(setting_names)]
    header = "\n".join([
        "#version 440",
        "layout(location = 0) in vec2 qt_TexCoord0;",
        "layout(location = 0) out vec4 fragColor;",
        "layout(std140, binding = 0) uniform buf {",
        "    mat4 qt_Matrix;",
        "    float qt_Opacity;",
        "    float time;",
        "    vec2 resolution;",
        *[f"    vec4 p{index};" for index in range(SETTING_SLOTS // 4)],
        *[f"    vec4 s{index};" for index in range(SPECTRUM_BANDS // 4)],
        "};",
        *setting_lines,
        "#define aspect (resolution.x / resolution.y)",
        "#define PI 3.14159265",
        "#define TAU 6.28318531",
        # One spectrum band by number (GLSL can't index uniforms by a variable, so pick it out)
        "float spectrum_band(int band) {",
        "    band = clamp(band, 0, 31);",
        "    vec4 group = band < 4 ? s0 : band < 8 ? s1 : band < 12 ? s2 : band < 16 ? s3",
        "               : band < 20 ? s4 : band < 24 ? s5 : band < 28 ? s6 : s7;",
        "    int slot = band - (band / 4) * 4;",
        "    return slot == 0 ? group.x : slot == 1 ? group.y : slot == 2 ? group.z : group.w;",
        "}",
        # Smooth level at any position from 0 (lowest slice) to 1 (highest)
        "float spectrum(float position) {",
        "    float band_position = clamp(position, 0.0, 1.0) * 31.0;",
        "    int lower = int(floor(band_position));",
        "    return mix(spectrum_band(lower), spectrum_band(lower + 1), fract(band_position));",
        "}",
        "#line 1",
    ])
    footer = "\n".join([
        "",
        "void main() {",
        "    vec2 pixel = vec2(qt_TexCoord0.x, 1.0 - qt_TexCoord0.y) * resolution;",
        "    vec2 point = (pixel - 0.5 * resolution) / resolution.y;",
        "    vec3 color = clamp(visualize(point), 0.0, 1.0);",
        "    fragColor = vec4(color, 1.0) * qt_Opacity;",
        "}",
    ])
    return header + "\n" + shader_code + "\n" + footer


def qsb_tool():
    """Path to Qt's shader compiler that ships with PySide6."""
    beside_python = Path(sys.executable).parent / "pyside6-qsb"
    return str(beside_python) if beside_python.exists() else "pyside6-qsb"


def compile_shader(shader_code, setting_names, cache_folder, code_start_line):
    """Compile to a .qsb file (cached by content). Returns (qsb path, None) or (None, error message)."""
    fragment_source = build_fragment_source(shader_code, setting_names)
    content_key = hashlib.sha1(fragment_source.encode()).hexdigest()[:16]
    cache_folder = Path(cache_folder)
    cache_folder.mkdir(parents=True, exist_ok=True)
    compiled_path = cache_folder / f"{content_key}.frag.qsb"
    if compiled_path.exists():
        return str(compiled_path), None
    source_path = cache_folder / f"{content_key}.frag"
    source_path.write_text(fragment_source)
    try:
        finished = subprocess.run([qsb_tool(), "--glsl", "100 es,120,150", "--hlsl", "50", "--msl", "12",
                                   "-o", str(compiled_path), str(source_path)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as problem:
        return None, f"Couldn't run the shader compiler (pyside6-qsb): {problem}"
    if finished.returncode != 0 or not compiled_path.exists():
        return None, explain_errors(finished.stdout + finished.stderr, code_start_line)
    return str(compiled_path), None


def explain_errors(compiler_output, code_start_line):
    """Turn the compiler's line numbers (counted from the shader code, thanks to #line 1) into .py line numbers."""
    explained = []
    for line in compiler_output.splitlines():
        match = re.search(r"ERROR:\s*[^:\s]*:(\d+):\s*(.*)", line)
        if match and "compilation terminated" not in match.group(2):
            explained.append(f"Line {code_start_line + int(match.group(1)) - 1}: {match.group(2).strip()}")
    if not explained:
        explained = [line for line in compiler_output.splitlines() if line.strip()][-6:]
    return "The GPU code didn't compile:\n" + "\n".join(explained)
