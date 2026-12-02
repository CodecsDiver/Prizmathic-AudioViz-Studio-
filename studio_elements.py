"""Studio elements: the shapes you add in the Studio tab, and the code Prizmathic writes into your .py for them.

Every element is stored IN your visualizer file, between two marker lines:
    # >>> PRISMATIC STUDIO ...
    # <<< PRISMATIC STUDIO
Inside that block:
- each element setting is a normal UPPER_CASE number (RING_1_SIZE = 200), so it becomes a slider
  and can be driven by the music like any other setting
- PRISMATIC_ELEMENTS lists the elements in drawing order (bottom to top), plus their text/font/image/mask
- PRISMATIC_CANVAS holds the canvas shape (16:9, 9:16, 1:1) and how the visualizer fits it
- PRISMATIC_LOOKS (named snapshots of settings) and PRISMATIC_TIMELINE (markers that switch looks)
- plain pygame drawing code, so the file still shows its elements when run on its own
  (GPU effects, blend modes, masks, and layers behind the visualizer only appear inside Prizmathic)
"""

import ast
import re

BLOCK_START = "# >>> PRISMATIC STUDIO (made in Prizmathic's Studio tab; the numbers are safe to edit) >>>"
# Marker lines written by earlier versions (still found and replaced when the block is rewritten)
LEGACY_BLOCK_STARTS = ["# >>> PRISMATIC STUDIO (made in Prismatic's Studio tab; the numbers are safe to edit) >>>"]
BLOCK_END = "# <<< PRISMATIC STUDIO <<<"

# Canvas shapes: name -> (width, height). Positions are fractions of the canvas, sizes are canvas pixels.
CANVAS_SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
DEFAULT_CANVAS = {"aspect": "16:9", "fit": "fill"}   # fit = whole picture visible, fill = cover the canvas

ELEMENT_TYPES = {
    "circle": "Circle",
    "ring": "Ring",
    "polygon": "Polygon",
    "star": "Star",
    "line": "Line",
    "wave_line": "Wave line",
    "spectrum_bars": "Spectrum bars",
    "text": "Text",
    "image": "Image",
    "gradient": "Gradient",
    "particles": "Particles",
}

BLEND_MODES = ["Normal", "Add", "Screen", "Multiply"]

# Each setting: (suffix, label, default, minimum, maximum, is_integer, group)
POSITION = [("X", "Position X", 0.5, 0.0, 1.0, False, "shape"), ("Y", "Position Y", 0.5, 0.0, 1.0, False, "shape")]
SIZE = [("SIZE", "Size", 220.0, 5.0, 1000.0, False, "shape")]
THICKNESS = [("THICKNESS", "Thickness", 6.0, 1.0, 60.0, False, "shape")]
ROTATION = [("ROTATION", "Rotation", 0.0, 0.0, 360.0, False, "shape")]
SPIN = [("SPIN", "Spin speed", 0.0, -2.0, 2.0, False, "animation")]
ANIMATION_SCALE = [("ANIMATION_SCALE", "Animation scale", 1.0, 0.0, 4.0, False, "animation")]
COLOR = [("HUE", "Hue", 300.0, 0.0, 360.0, False, "color"), ("SATURATION", "Saturation", 0.6, 0.0, 1.0, False, "color"),
         ("BRIGHTNESS", "Brightness", 1.0, 0.0, 1.0, False, "color")]
SECOND_COLOR = [("HUE_2", "Hue (end)", 200.0, 0.0, 360.0, False, "color"), ("SATURATION_2", "Saturation (end)", 0.7, 0.0, 1.0, False, "color"),
                ("BRIGHTNESS_2", "Brightness (end)", 0.5, 0.0, 1.0, False, "color")]
LAYER = [("OPACITY", "Opacity", 1.0, 0.0, 1.0, False, "layer"), ("BLEND", "Blend mode", 0, 0, 3, True, "layer"),
         ("BEHIND", "Behind the visualizer", 0, 0, 1, True, "layer")]

TYPE_SETTINGS = {
    "circle": POSITION + SIZE + COLOR,
    "ring": POSITION + SIZE + THICKNESS + COLOR,
    "polygon": POSITION + SIZE + THICKNESS + ROTATION + COLOR + SPIN + ANIMATION_SCALE
               + [("SIDES", "Sides", 6, 3, 12, True, "shape"), ("FILLED", "Filled", 0, 0, 1, True, "shape")],
    "star": POSITION + SIZE + THICKNESS + ROTATION + COLOR + SPIN + ANIMATION_SCALE
            + [("POINTS", "Points", 5, 3, 12, True, "shape"), ("INNER", "Inner depth", 0.45, 0.1, 0.9, False, "shape"),
               ("FILLED", "Filled", 0, 0, 1, True, "shape")],
    "line": POSITION + SIZE + THICKNESS + ROTATION + COLOR + SPIN + ANIMATION_SCALE,
    "wave_line": POSITION + SIZE + THICKNESS + COLOR + ANIMATION_SCALE
                 + [("AMPLITUDE", "Wave height", 60.0, 0.0, 400.0, False, "shape"),
                    ("FREQUENCY", "Waves across", 3.0, 0.5, 20.0, False, "shape"),
                    ("WAVE_SPEED", "Wave speed", 1.0, -5.0, 5.0, False, "animation")],
    "spectrum_bars": POSITION + SIZE + ROTATION + COLOR + ANIMATION_SCALE
                     + [("BAR_COUNT", "Bars", 32, 4, 64, True, "shape"), ("BAR_HEIGHT", "Bar height", 240.0, 10.0, 800.0, False, "shape")],
    "text": POSITION + [("SIZE", "Font size", 96.0, 8.0, 600.0, False, "shape"), ("LETTER_SPACING", "Letter spacing", 0.0, -10.0, 60.0, False, "shape")]
            + ROTATION + COLOR + SPIN + ANIMATION_SCALE,
    "image": POSITION + [("SIZE", "Width", 400.0, 10.0, 2000.0, False, "shape")] + ROTATION + SPIN + ANIMATION_SCALE,
    "gradient": POSITION + [("SIZE", "Width", 1920.0, 10.0, 4000.0, False, "shape"), ("HEIGHT", "Height", 1080.0, 10.0, 4000.0, False, "shape")]
                + ROTATION + COLOR + SECOND_COLOR,
    "particles": POSITION + ROTATION + COLOR + ANIMATION_SCALE
                 + [("COUNT", "Particles", 120, 1, 400, True, "shape"), ("SPEED", "Speed", 300.0, 0.0, 1500.0, False, "animation"),
                    ("SPREAD", "Spread", 0.4, 0.0, 1.0, False, "shape"), ("GRAVITY", "Gravity", 200.0, -1000.0, 1000.0, False, "animation"),
                    ("PARTICLE_SIZE", "Particle size", 6.0, 1.0, 40.0, False, "shape"), ("LIFETIME", "Lifetime (s)", 2.0, 0.2, 8.0, False, "animation")],
}

# Starting values that differ by type (everything else uses the setting's own default)
TYPE_DEFAULTS = {
    "gradient": {"BEHIND": 1, "Y": 0.5, "X": 0.5},
    "text": {"HUE": 20.0, "SATURATION": 0.15},
    "particles": {"Y": 0.8, "HUE": 30.0},
}

# GPU effects (0 = off). Elements and the visualizer layer both have these.
EFFECT_SETTINGS = [
    ("BLUR", "Blur", 0.0, 0.0, 1.0, False, "effect"),
    ("GLOW", "Glow", 0.0, 0.0, 1.0, False, "effect"),
    ("WAVE", "Wavy", 0.0, 0.0, 1.0, False, "effect"),
    ("RIPPLE", "Ripple", 0.0, 0.0, 1.0, False, "effect"),
    ("CHROMA", "Chromatic split", 0.0, 0.0, 1.0, False, "effect"),
    ("KALEIDOSCOPE", "Kaleidoscope", 0.0, 0.0, 1.0, False, "effect"),
    ("HUE_SHIFT", "Hue shift", 0.0, 0.0, 1.0, False, "effect"),
    ("PIXELATE", "Pixelate", 0.0, 0.0, 1.0, False, "effect"),
]

VISUALIZER_PREFIX = "VISUALIZER_"   # the visualizer's own picture
VISUALIZER_SETTINGS = [("OPACITY", "Opacity", 1.0, 0.0, 1.0, False, "layer"), ("BLEND", "Blend mode", 0, 0, 3, True, "layer")] + EFFECT_SETTINGS

STAGE_PREFIX = "STAGE_"             # effects on the whole finished picture
STAGE_SETTINGS = [
    ("SHAKE", "Camera shake", 0.0, 0.0, 1.0, False, "stage"),
    ("ZOOM", "Zoom punch", 0.0, 0.0, 1.0, False, "stage"),
    ("FLASH", "Flash", 0.0, 0.0, 1.0, False, "stage"),
]

NON_NUMERIC_FIELDS = {"text": "abs0lute zer0", "font": "Sans Serif", "source": "", "mask": ""}


def settings_for(element_type):
    """All settings an element of this type has, in display order."""
    return TYPE_SETTINGS.get(element_type, []) + LAYER + EFFECT_SETTINGS


def setting_specs(elements):
    """Every Studio setting name -> its spec: the visualizer layer, the stage, and every element."""
    specs = {VISUALIZER_PREFIX + spec[0]: spec for spec in VISUALIZER_SETTINGS}
    specs.update({STAGE_PREFIX + spec[0]: spec for spec in STAGE_SETTINGS})
    for element in elements:
        for spec in settings_for(element["type"]):
            specs[f"{element['id']}_{spec[0]}"] = spec
    return specs


def default_for(element_type, spec):
    """A setting's starting value for this element type."""
    return TYPE_DEFAULTS.get(element_type, {}).get(spec[0], spec[2])


def default_values(element):
    """Starting values for a new element's settings."""
    return {f"{element['id']}_{spec[0]}": default_for(element["type"], spec) for spec in settings_for(element["type"])}


def fixed_defaults():
    """Starting values for the visualizer-layer and stage settings."""
    values = {VISUALIZER_PREFIX + spec[0]: spec[2] for spec in VISUALIZER_SETTINGS}
    values.update({STAGE_PREFIX + spec[0]: spec[2] for spec in STAGE_SETTINGS})
    return values


def new_element_id(element_type, elements):
    """RING_1, RING_2, ... the first unused number for this type."""
    used_ids = {element["id"] for element in elements}
    number = 1
    while f"{element_type.upper()}_{number}" in used_ids:
        number += 1
    return f"{element_type.upper()}_{number}"


# ---------------- Reading the block back out of a file ----------------

def find_block(source_text):
    """(start_index, end_index) of the Studio block in the text, or None."""
    start_index = source_text.find(BLOCK_START)
    for legacy_marker in LEGACY_BLOCK_STARTS:
        if start_index == -1:
            start_index = source_text.find(legacy_marker)
    if start_index == -1:
        return None
    end_marker_index = source_text.find(BLOCK_END, start_index)
    if end_marker_index == -1:
        return None
    end_index = end_marker_index + len(BLOCK_END)
    if source_text[end_index:end_index + 1] == "\n":
        end_index += 1
    return start_index, end_index


def read_literal(source_text, name):
    """The value of a top-level NAME = <literal> line, or None."""
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return None
    for statement in tree.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id == name):
            try:
                return ast.literal_eval(statement.value)
            except ValueError:
                return None
    return None


def read_elements(source_text):
    """The element list (PRISMATIC_ELEMENTS) from a file's text; [] if it has none."""
    elements = read_literal(source_text, "PRISMATIC_ELEMENTS") or []
    cleaned = []
    for element in elements:
        if isinstance(element, dict) and element.get("type") in ELEMENT_TYPES:
            cleaned.append({**{field: default for field, default in NON_NUMERIC_FIELDS.items()}, **element})
    return cleaned


def read_looks(source_text):
    """Saved looks (PRISMATIC_LOOKS): [{"name": ..., "values": {...}}]."""
    looks = read_literal(source_text, "PRISMATIC_LOOKS") or []
    return [look for look in looks if isinstance(look, dict) and isinstance(look.get("name"), str) and isinstance(look.get("values"), dict)]


def read_timeline(source_text):
    """The timeline (PRISMATIC_TIMELINE): {"enabled": bool, "markers": [...]}."""
    timeline = read_literal(source_text, "PRISMATIC_TIMELINE")
    if not isinstance(timeline, dict):
        return {"enabled": True, "markers": []}
    markers = [marker for marker in timeline.get("markers", []) if isinstance(marker, dict) and isinstance(marker.get("time"), (int, float))]
    return {"enabled": bool(timeline.get("enabled", True)), "markers": markers}


def read_canvas(source_text):
    """The canvas shape and fit (PRISMATIC_CANVAS), or the default."""
    canvas = read_literal(source_text, "PRISMATIC_CANVAS")
    if not isinstance(canvas, dict):
        return dict(DEFAULT_CANVAS)
    merged = {**DEFAULT_CANVAS, **canvas}
    if merged["aspect"] not in CANVAS_SIZES:
        merged["aspect"] = DEFAULT_CANVAS["aspect"]
    return merged


# ---------------- Writing the block into a file ----------------

def format_number(value, is_integer):
    """How a setting is written: whole numbers for integer settings, up to 4 decimals otherwise."""
    if is_integer:
        return str(int(round(value)))
    text = f"{float(value):.4f}".rstrip("0")
    return text + "0" if text.endswith(".") else text


def build_block(elements, values, canvas, looks=(), timeline=None):
    """The full text of the Studio block for these elements, current values, canvas, looks, and timeline."""
    lines = [BLOCK_START, "import colorsys as studio_colorsys", "import math as studio_math", ""]
    lines.append("# The visualizer's own picture: opacity, blend mode, and GPU effects (0 = off)")
    for spec in VISUALIZER_SETTINGS:
        name = VISUALIZER_PREFIX + spec[0]
        lines.append(f"{name} = {format_number(values.get(name, spec[2]), spec[5])}")
    lines.append("")
    lines.append("# Whole-picture effects (camera shake, zoom punch, flash)")
    for spec in STAGE_SETTINGS:
        name = STAGE_PREFIX + spec[0]
        lines.append(f"{name} = {format_number(values.get(name, spec[2]), spec[5])}")
    for element in elements:
        lines.append("")
        lines.append(f"# {element.get('name', element['id'])} ({ELEMENT_TYPES[element['type']]})")
        for spec in settings_for(element["type"]):
            name = f"{element['id']}_{spec[0]}"
            lines.append(f"{name} = {format_number(values.get(name, default_for(element['type'], spec)), spec[5])}")
    lines.append("")
    lines.append("# Drawing order, bottom to top (plus text, fonts, images, and masks)")
    stored_elements = []
    for element in elements:
        stored = {"id": element["id"], "type": element["type"], "name": str(element.get("name", element["id"])),
                  "visible": bool(element.get("visible", True))}
        for field, default in NON_NUMERIC_FIELDS.items():
            if element.get(field, default) != default:
                stored[field] = str(element[field])
        stored_elements.append(stored)
    lines.append("PRISMATIC_ELEMENTS = " + repr(stored_elements))
    lines.append("PRISMATIC_CANVAS = " + repr({"aspect": canvas.get("aspect", "16:9"), "fit": canvas.get("fit", "fill")}))
    if looks:
        lines.append("# Saved looks (named snapshots) and the timeline that switches between them")
        lines.append("PRISMATIC_LOOKS = " + repr([{"name": look["name"], "values": {name: round(float(value), 4) for name, value in look["values"].items()}}
                                                 for look in looks]))
    if timeline and timeline.get("markers"):
        lines.append("PRISMATIC_TIMELINE = " + repr({"enabled": bool(timeline.get("enabled", True)), "markers": [
            {"time": round(float(marker["time"]), 3), "look": str(marker.get("look", "")), "transition": str(marker.get("transition", "fade")),
             "length": round(float(marker.get("length", 0.5)), 3)} for marker in sorted(timeline["markers"], key=lambda marker: marker["time"])]}))
    lines.append("")
    lines.append(STANDALONE_DRAWING_CODE.strip("\n"))
    lines.append(BLOCK_END)
    return "\n".join(lines) + "\n"


def insertion_index(source_text):
    """Where a NEW block goes: right after the file's top imports (so pygame is already imported)."""
    tree = ast.parse(source_text)
    last_import_line = 0
    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            last_import_line = statement.end_lineno
        elif isinstance(statement, ast.Expr) and isinstance(getattr(statement, "value", None), ast.Constant) and last_import_line == 0:
            last_import_line = statement.end_lineno  # keep the file's docstring first
        elif last_import_line:
            break
    lines = source_text.splitlines(keepends=True)
    return sum(len(line) for line in lines[:last_import_line])


def block_is_empty(elements, values, canvas, looks=(), timeline=None):
    """True when there's nothing worth writing (no elements, looks, or markers; fixed settings at defaults; default canvas)."""
    if elements or looks or (timeline and timeline.get("markers")):
        return False
    for name, default in fixed_defaults().items():
        if abs(values.get(name, default) - default) > 1e-9:
            return False
    return {"aspect": canvas.get("aspect", "16:9"), "fit": canvas.get("fit", "fill")} == DEFAULT_CANVAS


def write_block(source_text, elements, values, canvas=None, looks=(), timeline=None):
    """Return the file text with the Studio block replaced (or added). Removes it when there's nothing in it."""
    canvas = canvas or dict(DEFAULT_CANVAS)
    existing = find_block(source_text)
    if block_is_empty(elements, values, canvas, looks, timeline):
        if existing:
            return source_text[:existing[0]] + source_text[existing[1]:].lstrip("\n")
        return source_text
    block_text = build_block(elements, values, canvas, looks, timeline)
    if existing:
        return source_text[:existing[0]] + block_text + source_text[existing[1]:]
    insert_at = insertion_index(source_text)
    before = source_text[:insert_at]
    after = source_text[insert_at:]
    return before + ("" if before.endswith("\n\n") else "\n") + block_text + "\n" + after.lstrip("\n")


# ---------------- The drawing code that goes INTO the .py ----------------
# Used only when the .py runs on its own. Inside Prizmathic the GPU draws the elements instead.
# Standalone limits: no GPU effects, no masks, and layers marked "behind" are skipped.

STANDALONE_DRAWING_CODE = r'''
# When Prizmathic hosts this file it draws these elements itself (with GPU effects), so this is skipped.
PRISMATIC_HOSTED = globals().get("PRISMATIC_HOSTED", False)
studio_layer_cache = {}   # reusable transparent layer, loaded images, fonts


def studio_setting(element_id, suffix, fallback=0.0):
    """Read one element setting, like RING_1_SIZE."""
    return globals().get(f"{element_id}_{suffix}", fallback)


def studio_color(element_id, suffix_end=""):
    """The element's color from its hue, saturation, and brightness settings."""
    red, green, blue = studio_colorsys.hsv_to_rgb((studio_setting(element_id, "HUE" + suffix_end) / 360) % 1,
                                                  studio_setting(element_id, "SATURATION" + suffix_end),
                                                  studio_setting(element_id, "BRIGHTNESS" + suffix_end))
    return int(red * 255), int(green * 255), int(blue * 255)


def studio_random(seed):
    """A repeatable 0-1 number for a seed (same formula Prizmathic's GPU drawing uses)."""
    value = studio_math.sin(seed * 12.9898) * 43758.5453
    return value - studio_math.floor(value)


def studio_shape_points(element, center_x, center_y, scale, turn_degrees):
    """Outline points for polygons, stars, and lines (already rotated and scaled to the screen)."""
    element_id, element_type = element["id"], element["type"]
    size = studio_setting(element_id, "SIZE") * scale
    turn = studio_math.radians(turn_degrees)
    if element_type == "polygon":
        sides = max(3, int(studio_setting(element_id, "SIDES")))
        corners = [(size, index * 2 * studio_math.pi / sides) for index in range(sides)]
    elif element_type == "star":
        points = max(3, int(studio_setting(element_id, "POINTS")))
        inner = size * studio_setting(element_id, "INNER")
        corners = [((size if index % 2 == 0 else inner), index * studio_math.pi / points) for index in range(points * 2)]
    else:  # line
        return [(center_x - studio_math.cos(turn) * size, center_y - studio_math.sin(turn) * size),
                (center_x + studio_math.cos(turn) * size, center_y + studio_math.sin(turn) * size)]
    return [(center_x + studio_math.cos(angle - studio_math.pi / 2 + turn) * radius,
             center_y + studio_math.sin(angle - studio_math.pi / 2 + turn) * radius) for radius, angle in corners]


def studio_blit_rotated(layer, picture, center_x, center_y, turn_degrees):
    """Rotate a picture around its middle and place it centered on a point."""
    if abs(turn_degrees) > 0.01:
        picture = studio_pygame.transform.rotate(picture, -turn_degrees)
    layer.blit(picture, picture.get_rect(center=(center_x, center_y)))


def studio_draw_element(layer, element, elapsed_seconds):
    """Draw one element onto a transparent layer the size of the screen."""
    element_id, element_type = element["id"], element["type"]
    layer_width, layer_height = layer.get_size()
    scale = layer_height / 1080
    center_x = studio_setting(element_id, "X", 0.5) * layer_width
    center_y = studio_setting(element_id, "Y", 0.5) * layer_height
    thickness = max(1, int(studio_setting(element_id, "THICKNESS", 6) * scale))
    motion = elapsed_seconds * studio_setting(element_id, "ANIMATION_SCALE", 1.0)
    turn_degrees = studio_setting(element_id, "ROTATION") + motion * studio_setting(element_id, "SPIN") * 360
    color = studio_color(element_id) if element_type != "image" else (255, 255, 255)
    size = studio_setting(element_id, "SIZE", 200) * scale
    if element_type == "circle":
        studio_pygame.draw.circle(layer, color, (center_x, center_y), size)
    elif element_type == "ring":
        studio_pygame.draw.circle(layer, color, (center_x, center_y), size, thickness)
    elif element_type in ("polygon", "star", "line"):
        points = studio_shape_points(element, center_x, center_y, scale, turn_degrees)
        filled = element_type != "line" and int(studio_setting(element_id, "FILLED")) == 1
        if filled:
            studio_pygame.draw.polygon(layer, color, points)
        else:
            studio_pygame.draw.lines(layer, color, element_type != "line", points, thickness)
    elif element_type == "wave_line":
        amplitude = studio_setting(element_id, "AMPLITUDE") * scale
        waves = studio_setting(element_id, "FREQUENCY")
        phase = motion * studio_setting(element_id, "WAVE_SPEED") * 2 * studio_math.pi
        points = []
        for step in range(121):
            position = step / 120
            points.append((center_x - size + position * size * 2,
                           center_y + studio_math.sin(position * waves * 2 * studio_math.pi + phase) * amplitude))
        studio_pygame.draw.lines(layer, color, False, points, thickness)
    elif element_type == "spectrum_bars":
        spectrum = globals().get("PRISMATIC_SPECTRUM") or []
        bar_count = max(1, int(studio_setting(element_id, "BAR_COUNT")))
        bar_height = studio_setting(element_id, "BAR_HEIGHT") * scale
        slot_width = size * 2 / bar_count
        for bar_index in range(bar_count):
            if spectrum and any(level > 0.001 for level in spectrum):
                level = spectrum[int(bar_index / bar_count * len(spectrum))]
            else:
                level = 0.3 + 0.25 * studio_math.sin(motion * 2 + bar_index * 0.5)
            height = max(2, level * bar_height)
            left = center_x - size + bar_index * slot_width
            studio_pygame.draw.rect(layer, color, (left + slot_width * 0.15, center_y - height, slot_width * 0.7, height))
    elif element_type == "text":
        font_key = ("font", element.get("font", ""), int(size))
        if font_key not in studio_layer_cache:
            studio_pygame.font.init()
            studio_layer_cache[font_key] = studio_pygame.font.SysFont(element.get("font", "") or None, max(4, int(size)))
        picture = studio_layer_cache[font_key].render(element.get("text", ""), True, color)
        studio_blit_rotated(layer, picture, center_x, center_y, turn_degrees)
    elif element_type == "image" and element.get("source"):
        image_key = ("image", element["source"])
        if image_key not in studio_layer_cache:
            try:
                studio_layer_cache[image_key] = studio_pygame.image.load(element["source"]).convert_alpha()
            except Exception:  # missing or unreadable image: draw nothing
                studio_layer_cache[image_key] = None
        picture = studio_layer_cache[image_key]
        if picture is not None:
            width = max(1, int(size))
            height = max(1, int(picture.get_height() * width / picture.get_width()))
            studio_blit_rotated(layer, studio_pygame.transform.smoothscale(picture, (width, height)), center_x, center_y, turn_degrees)
    elif element_type == "gradient":
        strip = studio_pygame.Surface((64, 1))
        start_color, end_color = studio_color(element_id), studio_color(element_id, "_2")
        for column in range(64):
            blend = column / 63
            strip.set_at((column, 0), [int(start + (end - start) * blend) for start, end in zip(start_color, end_color)])
        width = max(1, int(size))
        height = max(1, int(studio_setting(element_id, "HEIGHT", 1080) * scale))
        studio_blit_rotated(layer, studio_pygame.transform.smoothscale(strip, (width, height)), center_x, center_y, turn_degrees)
    elif element_type == "particles":
        count = max(1, int(studio_setting(element_id, "COUNT", 120)))
        lifetime = max(0.05, studio_setting(element_id, "LIFETIME", 2.0))
        speed = studio_setting(element_id, "SPEED", 300) * scale
        spread = studio_setting(element_id, "SPREAD", 0.4)
        gravity = studio_setting(element_id, "GRAVITY", 200) * scale
        particle_size = studio_setting(element_id, "PARTICLE_SIZE", 6) * scale
        base_angle = studio_math.radians(studio_setting(element_id, "ROTATION")) - studio_math.pi / 2
        for particle_index in range(count):
            cycle_position = motion / lifetime + particle_index / count
            cycle = studio_math.floor(cycle_position)
            age = (cycle_position - cycle) * lifetime
            seed = particle_index * 7 + cycle * 131
            angle = base_angle + (studio_random(seed) - 0.5) * spread * studio_math.pi
            particle_speed = speed * (0.6 + 0.6 * studio_random(seed + 3))
            particle_x = center_x + studio_math.cos(angle) * particle_speed * age
            particle_y = center_y + studio_math.sin(angle) * particle_speed * age + 0.5 * gravity * age * age
            life_left = 1 - age / lifetime
            fade = [int(channel * life_left) for channel in color]
            studio_pygame.draw.circle(layer, fade, (particle_x, particle_y), max(1, particle_size * life_left))


def studio_draw_elements(screen, elapsed_seconds):
    """Draw every visible front element on top of the screen, each with its own opacity and blend mode."""
    if studio_layer_cache.get("size") != screen.get_size():
        studio_layer_cache["size"] = screen.get_size()
        studio_layer_cache["layer"] = studio_pygame.Surface(screen.get_size(), studio_pygame.SRCALPHA)
    layer = studio_layer_cache["layer"]
    blend_flags = {1: studio_pygame.BLEND_RGB_ADD, 2: studio_pygame.BLEND_RGB_MAX, 3: studio_pygame.BLEND_RGB_MULT}
    for element in PRISMATIC_ELEMENTS:
        element_id = element["id"]
        if not element.get("visible", True) or int(studio_setting(element_id, "BEHIND")) == 1:
            continue
        layer.fill((0, 0, 0, 0))
        studio_draw_element(layer, element, elapsed_seconds)
        layer.set_alpha(int(max(0.0, min(1.0, studio_setting(element_id, "OPACITY", 1.0))) * 255))
        blend_mode = int(studio_setting(element_id, "BLEND"))
        if blend_mode in blend_flags:
            flattened = studio_pygame.Surface(screen.get_size())
            flattened.fill((255, 255, 255) if blend_mode == 3 else (0, 0, 0))
            flattened.blit(layer, (0, 0))
            screen.blit(flattened, (0, 0), special_flags=blend_flags[blend_mode])
        else:
            screen.blit(layer, (0, 0))


# Running on its own: draw the elements right before every screen update
try:
    import pygame as studio_pygame
except ImportError:
    studio_pygame = None
if studio_pygame is not None and not PRISMATIC_HOSTED and not getattr(studio_pygame.display, "studio_elements_hooked", False):
    studio_original_flip = studio_pygame.display.flip
    studio_original_update = studio_pygame.display.update

    def studio_show_with_elements(show_screen):
        """Draw the elements, show the screen, then put back the clean picture so trails don't smear them."""
        screen = studio_pygame.display.get_surface()
        if screen is None:
            show_screen()
            return
        clean_picture = screen.copy()
        studio_draw_elements(screen, studio_pygame.time.get_ticks() / 1000)
        show_screen()
        screen.blit(clean_picture, (0, 0))

    def studio_flip_with_elements():
        studio_show_with_elements(studio_original_flip)

    def studio_update_with_elements(*arguments):
        studio_show_with_elements(studio_original_flip)

    studio_pygame.display.flip = studio_flip_with_elements
    studio_pygame.display.update = studio_update_with_elements
    studio_pygame.display.studio_elements_hooked = True
'''

# Names inside the block that are Prizmathic's own machinery, never sliders
STUDIO_NAME_PATTERN = re.compile(r"^(PRISMATIC_|studio_)")
