"""Reads a visualizer .py file WITHOUT running it and reports what Prizmathic can control.
Supported adapters: pygame and matplotlib.

It answers three questions about the file:
1. Which drawing library does it use? (that picks the adapter)
2. Which numbers can a slider change? (module-level constants the code really reads)
3. Does changing each number work instantly ("live") or need a restart?
"""

import ast
from dataclasses import dataclass, field, asdict
from pathlib import Path

import shader_visualizer
import studio_elements

# Adapters Prizmathic can run today. Key = library name found in the imports.
# Checked in this order, so a pygame file that also uses Pillow to load pictures runs as pygame.
SUPPORTED_ADAPTERS = {"pygame": "pygame", "matplotlib": "matplotlib", "turtle": "turtle", "PIL": "pillow"}

# Drawing libraries we recognise but cannot run yet (shown as "not supported yet").
KNOWN_DRAWING_LIBRARIES = {
    "tkinter", "arcade", "pyglet",
    "moderngl", "OpenGL", "kivy", "pyray", "raylib", "vispy",
}

# Calls that run a function once per frame for you: name -> (position of the function, its keyword name)
# matplotlib's FuncAnimation(figure, update, ...) and turtle's ontimer(update, milliseconds)
ANIMATION_CALL_NAMES = {"FuncAnimation": (1, "func"), "ontimer": (0, "fun")}

# Calls that put a frame on screen. A `for` loop that makes one of these calls is a frame loop.
FRAME_CALL_NAMES = {"flip", "update", "show", "save", "pause"}

# Names starting with this prefix belong to Prizmathic itself, never to sliders.
RESERVED_PREFIX = "PRISMATIC_"

# Words in a constant's name that hint it is an angle or hue (range 0-360).
ANGLE_WORDS = ("HUE", "ANGLE", "DEG", "ROTATION")


@dataclass
class Tunable:
    """One number in the visualizer file that a slider can control."""
    name: str
    default: float
    is_integer: bool
    minimum: float
    maximum: float
    is_live: bool
    line_number: int
    is_studio: bool = False   # made in the Studio tab: drawn by Prizmathic, always live


@dataclass
class ScanResult:
    """Everything the scanner learned about one visualizer file."""
    path: str
    adapter: str = ""
    libraries: list = field(default_factory=list)
    tunables: list = field(default_factory=list)
    uses_spectrum: bool = False
    preset: dict = field(default_factory=dict)
    studio_elements: list = field(default_factory=list)
    studio_canvas: dict = field(default_factory=dict)
    studio_looks: list = field(default_factory=list)
    studio_timeline: dict = field(default_factory=dict)
    shader_code: str = ""          # GPU visualizers: the PRISMATIC_SHADER code
    shader_line: int = 0           # the .py line that code starts on (for error messages)
    error: str = ""

    def to_dict(self):
        """Plain dictionary version, handy for JSON and QML."""
        return asdict(self)


def read_number(value_node):
    """Return the number inside a constant node (handles -5 too), or None if it is not a plain number."""
    if isinstance(value_node, ast.Constant):
        constant = value_node.value
        # bool is a subclass of int in Python, so rule it out on purpose
        if isinstance(constant, (int, float)) and not isinstance(constant, bool):
            return constant
    if isinstance(value_node, ast.UnaryOp) and isinstance(value_node.op, ast.USub):
        inner_number = read_number(value_node.operand)
        if inner_number is not None:
            return -inner_number
    return None


def suggest_range(name, default, is_integer):
    """Guess a sensible slider range from the constant's name and default value."""
    upper_name = name.upper()
    if any(word in upper_name for word in ANGLE_WORDS):
        return 0, 360
    if default == 0:
        return (0, 10) if is_integer else (0.0, 1.0)
    span = abs(default) * 2
    if default < 0:
        return -span, span
    if is_integer:
        # Counts and sizes below 1 usually crash or draw nothing
        return 1, max(int(span), default + 10)
    return 0.0, span


def find_imported_libraries(tree):
    """List the top-level library names the file imports (pygame, matplotlib, ...)."""
    library_names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                # The Studio block's own imports (import pygame as studio_pygame) don't decide the adapter
                if not (alias.asname or "").startswith("studio_"):
                    library_names.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            library_names.append(node.module.split(".")[0])
    # Keep the order but drop duplicates
    return list(dict.fromkeys(library_names))


def find_module_constants(tree):
    """Find module-level `NAME = number` lines. Returns {name: (number, line_number)}."""
    assignment_counts = {}
    constants = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target, value = statement.targets[0], statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            target, value = statement.target, statement.value
        else:
            continue
        if not isinstance(target, ast.Name):
            continue
        assignment_counts[target.id] = assignment_counts.get(target.id, 0) + 1
        number = read_number(value)
        if number is not None:
            constants[target.id] = (number, statement.lineno)
    # A name assigned twice at the top level is state, not a setting
    return {name: info for name, info in constants.items() if assignment_counts[name] == 1}


class ReassignmentFinder(ast.NodeVisitor):
    """Finds module-level names the program changes while it runs (angle += 1, or global angle inside a function)."""

    def __init__(self, first_assignment_ids):
        self.first_assignment_ids = first_assignment_ids
        self.global_names_stack = []  # one set of `global` names per function we are inside
        self.reassigned = set()

    def visit_FunctionDef(self, function_node):
        declared_global = set()
        for inner in ast.walk(function_node):
            if isinstance(inner, ast.Global):
                declared_global.update(inner.names)
        self.global_names_stack.append(declared_global)
        self.generic_visit(function_node)
        self.global_names_stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def visit_Name(self, name_node):
        if not isinstance(name_node.ctx, ast.Store) or id(name_node) in self.first_assignment_ids:
            return
        if not self.global_names_stack:
            self.reassigned.add(name_node.id)  # stored again at module level (often inside a top-level loop)
        elif name_node.id in self.global_names_stack[-1]:
            self.reassigned.add(name_node.id)  # stored inside a function that declared it global


def find_reassigned_names(tree):
    """Names the program changes while it runs. Sliders on these would be overwritten, so they are skipped."""
    first_assignment_ids = set()
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            first_assignment_ids.update(id(target) for target in statement.targets)
        elif isinstance(statement, ast.AnnAssign):
            first_assignment_ids.add(id(statement.target))
    finder = ReassignmentFinder(first_assignment_ids)
    finder.visit(tree)
    return finder.reassigned


def called_name(call_node):
    """The plain name a call uses: draw() -> 'draw', self.update() -> 'update'."""
    if isinstance(call_node.func, ast.Name):
        return call_node.func.id
    if isinstance(call_node.func, ast.Attribute):
        return call_node.func.attr
    return None


def find_per_frame_regions(tree):
    """Collect every code region that runs once per frame: while-loop bodies and the functions they call."""
    functions_by_name = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions_by_name.setdefault(node.name, []).append(node)
        elif isinstance(node, ast.ClassDef):
            # Calling a class name runs its __init__, so map the class name to it
            for class_item in node.body:
                if isinstance(class_item, ast.FunctionDef) and class_item.name == "__init__":
                    functions_by_name.setdefault(node.name, []).append(class_item)

    # while loops, and for loops that put frames on screen (Pillow/turtle art often counts frames with for)
    loop_bodies = [node for node in ast.walk(tree) if isinstance(node, ast.While)]
    loop_bodies += [node for node in ast.walk(tree) if isinstance(node, ast.For)
                    and any(isinstance(inner, ast.Call) and called_name(inner) in FRAME_CALL_NAMES for inner in ast.walk(node))]
    per_frame_functions = []
    pending_regions = list(loop_bodies)
    visited_function_ids = set()

    # Functions handed to FuncAnimation also run once per frame
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and called_name(node) in ANIMATION_CALL_NAMES:
            argument_position, keyword_name = ANIMATION_CALL_NAMES[called_name(node)]
            callbacks = list(node.args[argument_position:argument_position + 1]) + [keyword.value for keyword in node.keywords if keyword.arg == keyword_name]
            for callback in callbacks:
                if isinstance(callback, ast.Lambda):
                    per_frame_functions.append(callback)
                    pending_regions.append(callback)
                elif isinstance(callback, ast.Name):
                    for function_node in functions_by_name.get(callback.id, []):
                        if id(function_node) not in visited_function_ids:
                            visited_function_ids.add(id(function_node))
                            per_frame_functions.append(function_node)
                            pending_regions.append(function_node)
    # Follow calls outward until no new per-frame functions turn up
    while pending_regions:
        region = pending_regions.pop()
        for node in ast.walk(region):
            if isinstance(node, ast.Call):
                for function_node in functions_by_name.get(called_name(node), []):
                    if id(function_node) not in visited_function_ids:
                        visited_function_ids.add(id(function_node))
                        per_frame_functions.append(function_node)
                        pending_regions.append(function_node)
    return loop_bodies + per_frame_functions


def names_read_in(regions):
    """Every variable name that is READ inside the given code regions."""
    read_names = set()
    for region in regions:
        for node in ast.walk(region):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                read_names.add(node.id)
    return read_names


def names_read_outside(tree, regions):
    """Every variable name READ somewhere that is NOT inside the given regions (startup code)."""
    inside_node_ids = {id(node) for region in regions for node in ast.walk(region)}
    return {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and id(node) not in inside_node_ids
    }


def read_preset(tree):
    """Read the optional PRISMATIC_PRESET = {...} dictionary (default sliders and audio routes)."""
    for statement in tree.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
                and statement.targets[0].id == RESERVED_PREFIX + "PRESET"):
            try:
                preset = ast.literal_eval(statement.value)
                return preset if isinstance(preset, dict) else {}
            except ValueError:
                return {}
    return {}


def scan_source(source_text, path="<memory>"):
    """Scan Python source text and return a ScanResult."""
    result = ScanResult(path=str(path))
    try:
        tree = ast.parse(source_text, filename=str(path))
    except SyntaxError as syntax_problem:
        result.error = f"Syntax error on line {syntax_problem.lineno}: {syntax_problem.msg}"
        return result

    # 1. Which adapter? A PRISMATIC_SHADER string makes it a GPU visualizer, whatever it imports
    result.libraries = find_imported_libraries(tree)
    shader_code, shader_line = shader_visualizer.find_shader_code(source_text)
    if shader_code is not None:
        result.adapter, result.shader_code, result.shader_line = "shader", shader_code, shader_line
    for library_name, adapter_name in SUPPORTED_ADAPTERS.items():
        if result.adapter:
            break
        if library_name in result.libraries:
            result.adapter = adapter_name
            break
    if not result.adapter:
        unsupported = [name for name in result.libraries if name in KNOWN_DRAWING_LIBRARIES]
        if unsupported:
            result.error = f"'{unsupported[0]}' visualizers are not supported yet. Prizmathic runs pygame, matplotlib, turtle, and Pillow files today."
        else:
            result.error = "No supported drawing library found. Prizmathic runs pygame, matplotlib, turtle, and Pillow files today."

    # 2. Which numbers are real settings?
    constants = find_module_constants(tree)
    reassigned = find_reassigned_names(tree)
    all_read_names = names_read_in([tree])
    per_frame_regions = find_per_frame_regions(tree)
    live_read_names = names_read_in(per_frame_regions)
    setup_read_names = names_read_outside(tree, per_frame_regions)
    preset_ranges = read_preset(tree).get("ranges", {})

    # Studio settings (shapes and effects made in the Studio tab) come first, straight from their definitions
    result.studio_elements = studio_elements.read_elements(source_text)
    result.studio_canvas = studio_elements.read_canvas(source_text)
    result.studio_looks = studio_elements.read_looks(source_text)
    result.studio_timeline = studio_elements.read_timeline(source_text)
    studio_specs = studio_elements.setting_specs(result.studio_elements)
    for name, (number, line_number) in constants.items():
        if name in studio_specs:
            _suffix, _label, _default, minimum, maximum, is_integer, _group = studio_specs[name]
            result.tunables.append(Tunable(name=name, default=number, is_integer=is_integer, minimum=minimum,
                                           maximum=maximum, is_live=True, line_number=line_number, is_studio=True))

    # GPU visualizers: a setting is used when the shader code mentions it, and it's always live (a uniform)
    shader_settings = set(shader_visualizer.settings_used_by(shader_code, list(constants))) if shader_code is not None else set()
    for name, (number, line_number) in constants.items():
        if name in studio_specs:
            continue
        if shader_code is not None:
            if name not in shader_settings or name.startswith(RESERVED_PREFIX):
                continue
            minimum, maximum = preset_ranges.get(name, suggest_range(name, number, isinstance(number, int)))
            result.tunables.append(Tunable(name=name, default=number, is_integer=isinstance(number, int), minimum=minimum,
                                           maximum=maximum, is_live=True, line_number=line_number))
            continue
        if name.startswith(RESERVED_PREFIX) or name in reassigned or name not in all_read_names:
            continue  # Prizmathic's own names, state variables, and unused numbers never become sliders
        is_integer = isinstance(number, int)
        minimum, maximum = suggest_range(name, number, is_integer)
        if name in preset_ranges:
            minimum, maximum = preset_ranges[name]
        result.tunables.append(Tunable(
            name=name, default=number, is_integer=is_integer,
            minimum=minimum, maximum=maximum,
            # Live only when EVERY read happens per frame; a startup read means a restart is needed
            is_live=name in live_read_names and name not in setup_read_names,
            line_number=line_number,
        ))

    # Last: the visualizer-layer and stage settings exist for every file (so they can be routed to the music
    # before the Studio block is written); line 0 means "not in the file yet"
    for name, default in studio_elements.fixed_defaults().items():
        if name not in constants:
            _suffix, _label, _default, minimum, maximum, is_integer, _group = studio_specs[name]
            result.tunables.append(Tunable(name=name, default=default, is_integer=is_integer, minimum=minimum,
                                           maximum=maximum, is_live=True, line_number=0, is_studio=True))

    # 3. Extras: the spectrum feed and the file's own preset
    result.uses_spectrum = RESERVED_PREFIX + "SPECTRUM" in all_read_names or bool(shader_code and "spectrum" in shader_code)
    result.preset = read_preset(tree)
    return result


def scan_file(path):
    """Scan a visualizer file on disk."""
    file_path = Path(path)
    try:
        source_text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as read_problem:
        return ScanResult(path=str(file_path), error=f"Could not read file: {read_problem}")
    return scan_source(source_text, file_path)


class ConstantOverride(ast.NodeTransformer):
    """Rewrites module-level `NAME = number` lines so the program starts with our values."""

    def __init__(self, overrides):
        self.overrides = overrides

    def visit_Module(self, module_node):
        for statement in module_node.body:
            if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
                target = statement.targets[0]
            elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
                target = statement.target
            else:
                continue
            if isinstance(target, ast.Name) and target.id in self.overrides:
                statement.value = ast.copy_location(ast.Constant(self.overrides[target.id]), statement.value)
        return module_node


def apply_overrides(tree, overrides):
    """Return the syntax tree with the given constant values swapped in."""
    if not overrides:
        return tree
    return ast.fix_missing_locations(ConstantOverride(overrides).visit(tree))


if __name__ == "__main__":
    # Quick manual check: python scanner.py some_visualizer.py
    import json
    import sys
    for file_argument in sys.argv[1:]:
        print(json.dumps(scan_file(file_argument).to_dict(), indent=2))
