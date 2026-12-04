"""Python syntax highlighting for the code sidebar, with colors the user can edit.

A QSyntaxHighlighter colors one line ("block") at a time. Strings and comments are found
with a small hand scan (so a # inside a string isn't treated as a comment), and triple-quoted
strings carry over between lines using the block state.
"""

import builtins
import keyword

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

# Every color the user can edit, with a friendly label for the color panel
SYNTAX_COLOR_LABELS = {
    "text": "Plain text",
    "background": "Editor background",
    "keyword": "Keywords (def, if, for…)",
    "builtin": "Built-ins (print, range…)",
    "constant": "SETTINGS (UPPER_CASE)",
    "definition": "Function & class names",
    "self": "self",
    "number": "Numbers",
    "string": "Strings",
    "comment": "Comments",
    "decorator": "Decorators (@…)",
    "lineNumbers": "Line numbers",
}

DEFAULT_SYNTAX_COLORS = {
    "text": "#fff1e9",
    "background": "#1c1216",
    "keyword": "#ff9e7a",
    "builtin": "#ffd38a",
    "constant": "#9fe6bf",
    "definition": "#8fd0ff",
    "self": "#f0a3c8",
    "number": "#c8b0ff",
    "string": "#d8e39a",
    "comment": "#9c8a90",
    "decorator": "#ffb4e0",
    "lineNumbers": "#7a666c",
}

# Lowercase callable built-ins (print, len, range...), not exceptions or private names
BUILTIN_NAMES = sorted(name for name in dir(builtins) if name.islower() and not name.startswith("_"))

# Triple-quote states carried from one line to the next
OUTSIDE_STRING = 0
INSIDE_SINGLE_TRIPLE = 1   # inside '''...
INSIDE_DOUBLE_TRIPLE = 2   # inside """...


class PythonHighlighter(QSyntaxHighlighter):
    """Colors Python code in a QTextDocument."""

    def __init__(self, document, colors):
        super().__init__(document)
        self.formats = {}
        self.rules = []
        self.set_colors(colors)

    def set_colors(self, colors):
        """Rebuild the formats from a {category: '#hex'} map and recolor the whole document."""
        merged_colors = {**DEFAULT_SYNTAX_COLORS, **colors}
        self.formats = {}
        for category, color_text in merged_colors.items():
            text_format = QTextCharFormat()
            text_format.setForeground(QColor(color_text))
            if category in ("keyword", "definition"):
                text_format.setFontWeight(QFont.Weight.DemiBold)
            if category == "comment":
                text_format.setFontItalic(True)
            self.formats[category] = text_format

        # (pattern, category, capture group to color)
        keyword_pattern = r"\b(" + "|".join(keyword.kwlist + keyword.softkwlist) + r")\b"
        builtin_pattern = r"\b(" + "|".join(BUILTIN_NAMES) + r")\b"
        self.rules = [
            (QRegularExpression(builtin_pattern), "builtin", 0),
            (QRegularExpression(keyword_pattern), "keyword", 0),
            (QRegularExpression(r"\bself\b"), "self", 0),
            (QRegularExpression(r"\b[A-Z][A-Z0-9_]+\b"), "constant", 0),
            (QRegularExpression(r"\b\d+(\.\d*)?([eE][+-]?\d+)?\b"), "number", 0),
            (QRegularExpression(r"\b(?:def|class)\s+(\w+)"), "definition", 1),
            (QRegularExpression(r"^\s*@[\w.]+"), "decorator", 0),
        ]
        self.rehighlight()

    def color_span(self, start, length, category):
        if length > 0:
            self.setFormat(start, length, self.formats[category])

    def highlightBlock(self, text):
        """Color one line: word rules first, then strings and comments on top."""
        for pattern, category, group in self.rules:
            match_iterator = pattern.globalMatch(text)
            while match_iterator.hasNext():
                found = match_iterator.next()
                self.color_span(found.capturedStart(group), found.capturedLength(group), category)
        self.highlight_strings_and_comments(text)

    def highlight_strings_and_comments(self, text):
        """Walk the line by hand so quotes and # are understood in the right order."""
        position = 0
        self.setCurrentBlockState(OUTSIDE_STRING)
        previous_state = self.previousBlockState()

        # Still inside a triple-quoted string from an earlier line?
        if previous_state in (INSIDE_SINGLE_TRIPLE, INSIDE_DOUBLE_TRIPLE):
            delimiter = "'''" if previous_state == INSIDE_SINGLE_TRIPLE else '"""'
            closing_index = text.find(delimiter)
            if closing_index == -1:
                self.color_span(0, len(text), "string")
                self.setCurrentBlockState(previous_state)
                return
            self.color_span(0, closing_index + 3, "string")
            position = closing_index + 3

        while position < len(text):
            character = text[position]
            if character == "#":
                self.color_span(position, len(text) - position, "comment")
                return
            if character in "'\"":
                opening = text[position:position + 3]
                if opening in ("'''", '"""'):
                    closing_index = text.find(opening, position + 3)
                    if closing_index == -1:
                        self.color_span(position, len(text) - position, "string")
                        self.setCurrentBlockState(INSIDE_SINGLE_TRIPLE if opening == "'''" else INSIDE_DOUBLE_TRIPLE)
                        return
                    self.color_span(position, closing_index + 3 - position, "string")
                    position = closing_index + 3
                    continue
                # Ordinary one-line string: skip escaped characters like \"
                scan_index = position + 1
                while scan_index < len(text) and text[scan_index] != character:
                    scan_index += 2 if text[scan_index] == "\\" else 1
                self.color_span(position, min(len(text), scan_index + 1) - position, "string")
                position = scan_index + 1
                continue
            position += 1


NEW_VISUALIZER_TEMPLATE = '''"""My visualizer: a starting point for a new Prizmathic pygame visualizer."""

import math

import pygame

# ---- Settings: each UPPER_CASE number here can become a slider ----
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 540
CIRCLE_COUNT = 12        # how many circles orbit
ORBIT_RADIUS = 180       # how far they travel from the middle
SPIN_SPEED = 0.2         # turns per second
CIRCLE_SIZE = 14         # circle radius
PULSE = 0.0              # route a frequency slice here to make it beat


def draw_frame(screen, elapsed_seconds):
    """Clear the screen and draw every circle at its place on the orbit."""
    screen.fill((12, 8, 16))
    center_x, center_y = screen.get_width() / 2, screen.get_height() / 2
    for circle_index in range(int(CIRCLE_COUNT)):
        angle = elapsed_seconds * SPIN_SPEED * 2 * math.pi + circle_index * 2 * math.pi / max(1, int(CIRCLE_COUNT))
        circle_x = center_x + math.cos(angle) * ORBIT_RADIUS
        circle_y = center_y + math.sin(angle) * ORBIT_RADIUS
        pygame.draw.circle(screen, (240, 180, 160), (circle_x, circle_y), CIRCLE_SIZE * (1 + PULSE))


def main():
    """Open the window and run the animation loop."""
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    clock = pygame.time.Clock()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        draw_frame(screen, pygame.time.get_ticks() / 1000)
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()


if __name__ == "__main__":
    main()
'''

# Starting point for a new GPU visualizer (the code sidebar's "New GPU" button)
NEW_GPU_VISUALIZER_TEMPLATE = '''"""My GPU visualizer: a starting point for a Prizmathic shader visualizer.

Settings at the top become sliders. The PRISMATIC_SHADER code runs once per pixel, every frame:
  point       the pixel's position: (0, 0) in the middle, y up, 1.0 = the canvas height
  time        seconds of motion (follows pause / slow / fast)
  aspect      canvas width / height        resolution   canvas size in pixels
  spectrum(x) the song's level (0-1), low (0) to high (1) frequencies
Return the pixel's color as vec3(red, green, blue), each 0-1.
"""

RING_COUNT = 6       # rings from the middle out
SPEED = 1.0          # how fast they travel
HUE = 300            # color (degrees)
PULSE = 0.0          # route Kick hits here in the Audio Visualizer Editor

PRISMATIC_SHADER = """
// Hue in degrees, saturation and brightness 0-1, to a color
vec3 hsv(float hue_degrees, float saturation, float brightness) {
    vec3 channels = clamp(abs(mod(hue_degrees / 60.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
    return brightness * mix(vec3(1.0), channels, saturation);
}

vec3 visualize(vec2 point) {
    float distance_from_middle = length(point);
    float rings = 0.5 + 0.5 * sin(distance_from_middle * RING_COUNT * TAU - time * SPEED * 3.0);
    float brightness = rings * (0.4 + PULSE * 0.6) * exp(-distance_from_middle * 1.5);
    float bass = spectrum(0.1);
    return hsv(HUE + distance_from_middle * 120.0, 0.7, brightness + bass * 0.3);
}
"""
'''
