"""turtle adapter: runs ONE turtle visualizer in its own hidden process and streams its frames.

Prizmathic starts this file like:  python turtle_runner.py <visualizer.py> <frame_file> <overrides_json>

Python's real turtle needs a Tk window. Here the visualizer gets a stand-in `turtle` module that
draws the same lines, circles, fills, dots, and text onto an off-screen pygame picture instead.
- tracer(0) + update():   every update() sends a frame (the usual way to animate turtle art)
- normal drawing:          the picture is sent up to 30 times a second while it draws
- ontimer(callback, ms):   callbacks run on the virtual clock (pause / slow / fast), a frame after each
- done() / mainloop():     keeps running timers, or keeps the finished picture on screen
Turtle's own animation speed is ignored: drawing is as fast as the code runs.
"""

import math
import os
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import pygame

from runner_common import (
    FrameController, install_time_hooks, read_arguments, real_perf_counter, real_sleep,
    run_visualizer_code, virtual_clock,
)

DEFAULT_WIDTH, DEFAULT_HEIGHT = 960, 720   # turtle's window size when the code doesn't call setup()
DRAWING_FRAME_SECONDS = 1 / 30             # while drawing (tracer on), send the picture this often
EXPORT_OPERATIONS_PER_FRAME = 200          # in export, while drawing, one frame per this many drawing steps
STILL_PICTURE_REFRESH_SECONDS = 0.1


class TurtleScreen:
    """The canvas every turtle draws on, plus turtle's screen functions (bgcolor, tracer, update, ontimer...)."""

    def __init__(self):
        pygame.init()
        self.controller = None
        self.width, self.height = DEFAULT_WIDTH, DEFAULT_HEIGHT
        self.background = pygame.Color("white")
        self.drawing = pygame.Surface((self.width, self.height))   # what's been drawn (no turtle arrows)
        self.drawing.fill(self.background)
        self.mode_255 = False          # colormode(255) means color numbers go 0-255 instead of 0-1
        self.tracer_every = 1          # tracer(0) = only show on update()
        self.timers = []               # [(due virtual time, callback)]
        self.last_sent_time = 0.0
        self.operations_since_frame = 0
        self.turtles = []
        self.fonts = {}

    # ---- turtle screen functions ----
    def setup(self, width=0.5, height=0.75, startx=None, starty=None):
        """Canvas size in pixels (or a fraction of a 1920x1080 screen, like real turtle)."""
        new_width = int(width * 1920) if isinstance(width, float) and width <= 1 else int(width)
        new_height = int(height * 1080) if isinstance(height, float) and height <= 1 else int(height)
        self.resize(max(16, new_width), max(16, new_height))

    def screensize(self, canvwidth=None, canvheight=None, bg=None):
        if canvwidth and canvheight:
            self.resize(int(canvwidth), int(canvheight))
        if bg is not None:
            self.bgcolor(bg)
        return self.width, self.height

    def resize(self, width, height):
        """Start a new canvas of this size, filled with the background."""
        self.width, self.height = width, height
        self.drawing = pygame.Surface((width, height))
        self.drawing.fill(self.background)

    def window_width(self):
        return self.width

    def window_height(self):
        return self.height

    def bgcolor(self, *color):
        """Change the background (repaints the canvas, like turtle does when nothing has been drawn on top)."""
        if not color:
            return tuple(self.background)[:3]
        new_background = self.to_color(*color)
        # Swap the old background color for the new one, keeping what's drawn
        pixels = pygame.PixelArray(self.drawing)
        pixels.replace(self.background, new_background)
        del pixels
        self.background = new_background

    def colormode(self, mode=None):
        if mode is None:
            return 255 if self.mode_255 else 1.0
        self.mode_255 = int(mode) == 255

    def tracer(self, every=None, delay=None):
        if every is None:
            return self.tracer_every
        self.tracer_every = int(every)

    def update(self):
        """tracer(0) style: show everything drawn so far as one frame."""
        self.send_frame()

    def ontimer(self, callback, milliseconds=0):
        """Run callback after this many milliseconds of (virtual) time."""
        self.timers.append((virtual_clock.now() + milliseconds / 1000, callback))

    def mainloop(self):
        """Run timers until there are none left, then keep the finished picture on screen (never returns)."""
        while self.timers:
            self.timers.sort(key=lambda timer: timer[0])
            due_time, callback = self.timers.pop(0)
            wait_seconds = due_time - virtual_clock.now()
            if virtual_clock.export_mode:
                # Export: keep sending the current picture until the video's clock reaches the timer
                while virtual_clock.now() < due_time - 1e-6:
                    self.send_frame(paced=False)
            elif wait_seconds > 0:
                virtual_clock.sleep(wait_seconds)
            callback()
            if self.tracer_every != 0:
                self.send_frame()
        while True:
            self.send_frame(paced=False)
            if not virtual_clock.export_mode:
                real_sleep(STILL_PICTURE_REFRESH_SECONDS)

    done = mainloop
    exitonclick = mainloop

    def title(self, *arguments):
        pass

    def delay(self, *arguments):
        return 0

    def listen(self, *arguments):
        pass

    def onkey(self, *arguments):
        pass

    onkeypress = onkey
    onkeyrelease = onkey
    onclick = onkey
    onscreenclick = onkey

    def bye(self):
        raise SystemExit

    def clear(self):
        """Wipe the canvas and forget the turtles' drawings."""
        self.drawing.fill(self.background)

    clearscreen = clear
    reset = clear
    resetscreen = clear

    def turtles_list(self):
        return list(self.turtles)

    # ---- helpers used by the turtles ----
    def to_color(self, *color):
        """Any turtle color ("red", "#ff8800", (1, 0.5, 0), (255, 128, 0)) -> pygame.Color."""
        if len(color) == 1:
            color = color[0]
        if isinstance(color, str):
            try:
                return pygame.Color(color.replace(" ", "").lower())
            except ValueError:
                return pygame.Color("black")
        red, green, blue = color[:3]
        if not self.mode_255:
            red, green, blue = red * 255, green * 255, blue * 255
        return pygame.Color(int(max(0, min(255, red))), int(max(0, min(255, green))), int(max(0, min(255, blue))))

    def to_screen(self, point):
        """Turtle coordinates (0,0 in the middle, y up) -> canvas pixels."""
        return self.width / 2 + point[0], self.height / 2 - point[1]

    def font(self, family, size, style):
        key = (family, size, style)
        if key not in self.fonts:
            pygame.font.init()
            self.fonts[key] = pygame.font.SysFont(family, size, bold="bold" in style, italic="italic" in style)
        return self.fonts[key]

    def after_drawing(self):
        """Called after each drawing step: with tracer on, send a frame now and then so the drawing shows."""
        if self.tracer_every == 0:
            return
        self.operations_since_frame += 1
        if virtual_clock.export_mode:
            if self.operations_since_frame >= EXPORT_OPERATIONS_PER_FRAME:
                self.send_frame()
        elif real_perf_counter() - self.last_sent_time >= DRAWING_FRAME_SECONDS:
            self.send_frame(paced=False)

    def send_frame(self, paced=True):
        """Send the canvas (with any visible turtle arrows) to Prizmathic; at most 60 frames a second."""
        if paced and not virtual_clock.export_mode:
            time_left = (1 / 60) / max(virtual_clock.speed, 0.01) - (real_perf_counter() - self.last_sent_time)
            if time_left > 0:
                real_sleep(time_left)
        picture = self.drawing.copy()
        for turtle_instance in self.turtles:
            turtle_instance.draw_arrow(picture)
        self.last_sent_time = real_perf_counter()
        self.operations_since_frame = 0
        self.controller.on_frame_finished(self.width, self.height, pygame.image.tobytes(picture, "RGBX"))


class Turtle:
    """One drawing turtle: position, heading, pen, and fill, drawing onto the shared screen."""

    def __init__(self, *arguments, **keyword_arguments):
        self.screen = screen
        self.position_now = (0.0, 0.0)
        self.heading_degrees = 0.0          # 0 = facing right (east), counter-clockwise like real turtle
        self.pen_is_down = True
        self.pen_width = 1
        self.pen_color = pygame.Color("black")
        self.fill_color = pygame.Color("black")
        self.is_visible = True
        self.fill_path = None               # points collected between begin_fill and end_fill
        self.fill_outline = []              # lines drawn while filling (redrawn on top of the fill)
        screen.turtles.append(self)

    # ---- moving ----
    def forward(self, distance):
        angle = math.radians(self.heading_degrees)
        self.goto(self.position_now[0] + math.cos(angle) * distance, self.position_now[1] + math.sin(angle) * distance)

    def backward(self, distance):
        self.forward(-distance)

    def right(self, degrees):
        self.heading_degrees = (self.heading_degrees - degrees) % 360

    def left(self, degrees):
        self.heading_degrees = (self.heading_degrees + degrees) % 360

    def goto(self, x, y=None):
        """Move to a point, drawing a line if the pen is down."""
        if y is None:
            x, y = x
        start, end = self.position_now, (float(x), float(y))
        if self.pen_is_down and start != end:
            self.draw_line(start, end)
            if self.fill_path is not None:
                self.fill_outline.append((start, end, self.pen_color, self.pen_width))
        if self.fill_path is not None:
            self.fill_path.append(end)
        self.position_now = end
        self.screen.after_drawing()

    def setx(self, x):
        self.goto(x, self.position_now[1])

    def sety(self, y):
        self.goto(self.position_now[0], y)

    def setheading(self, degrees):
        self.heading_degrees = degrees % 360

    def home(self):
        self.goto(0, 0)
        self.heading_degrees = 0.0

    def circle(self, radius, extent=None, steps=None):
        """A circle (or arc) whose center is `radius` to the turtle's left, drawn as short lines like real turtle."""
        extent = 360 if extent is None else extent
        if steps is None:
            fraction = abs(extent) / 360
            steps = 1 + int(min(11 + abs(radius) / 6.0, 59.0) * fraction)
        step_angle = extent / steps
        half_step = 0.5 * step_angle
        step_length = 2.0 * radius * math.sin(math.radians(half_step))
        if radius < 0:
            step_length, step_angle, half_step = -step_length, -step_angle, -half_step
        self.left(half_step)
        for _step in range(steps):
            self.forward(step_length)
            self.left(step_angle)
        self.right(half_step)

    def dot(self, size=None, *color):
        """A filled dot centered on the turtle."""
        size = max(self.pen_width + 4, self.pen_width * 2) if size is None else size
        dot_color = self.screen.to_color(*color) if color else self.pen_color
        pygame.draw.circle(self.screen.drawing, dot_color, self.screen.to_screen(self.position_now), max(1, size / 2))
        self.screen.after_drawing()

    def stamp(self):
        """A copy of the turtle arrow left on the canvas."""
        self.draw_arrow(self.screen.drawing)
        return 0

    def write(self, text, move=False, align="left", font=("Arial", 8, "normal")):
        """Text at the turtle's position (bottom-left by default, like turtle)."""
        family, size = font[0], int(font[1]) if len(font) > 1 else 8
        style = font[2] if len(font) > 2 else "normal"
        picture = self.screen.font(family, max(4, int(size * 1.33)), style).render(str(text), True, self.pen_color)
        screen_x, screen_y = self.screen.to_screen(self.position_now)
        offset = {"left": 0, "center": picture.get_width() / 2, "right": picture.get_width()}.get(align, 0)
        self.screen.drawing.blit(picture, (screen_x - offset, screen_y - picture.get_height()))
        if move:
            self.position_now = (self.position_now[0] + picture.get_width(), self.position_now[1])
        self.screen.after_drawing()

    # ---- pen and color ----
    def penup(self):
        self.pen_is_down = False

    def pendown(self):
        self.pen_is_down = True

    def isdown(self):
        return self.pen_is_down

    def pensize(self, width=None):
        if width is None:
            return self.pen_width
        self.pen_width = max(1, int(round(width)))

    def pencolor(self, *color):
        if not color:
            return tuple(self.pen_color)[:3]
        self.pen_color = self.screen.to_color(*color)

    def fillcolor(self, *color):
        if not color:
            return tuple(self.fill_color)[:3]
        self.fill_color = self.screen.to_color(*color)

    def color(self, *colors):
        """color("red"), color("red", "blue") for pen and fill, or color((r, g, b))."""
        if not colors:
            return tuple(self.pen_color)[:3], tuple(self.fill_color)[:3]
        if len(colors) == 2:
            self.pencolor(colors[0])
            self.fillcolor(colors[1])
        else:
            self.pencolor(*colors)
            self.fillcolor(*colors)

    def begin_fill(self):
        self.fill_path = [self.position_now]
        self.fill_outline = []

    def end_fill(self):
        """Fill the shape traced since begin_fill, then redraw its outline on top."""
        if self.fill_path and len(self.fill_path) >= 3:
            pygame.draw.polygon(self.screen.drawing, self.fill_color, [self.screen.to_screen(point) for point in self.fill_path])
            for start, end, line_color, line_width in self.fill_outline:
                self.draw_line(start, end, line_color, line_width)
        self.fill_path = None
        self.fill_outline = []
        self.screen.after_drawing()

    def filling(self):
        return self.fill_path is not None

    # ---- information ----
    def position(self):
        return self.position_now

    def xcor(self):
        return self.position_now[0]

    def ycor(self):
        return self.position_now[1]

    def heading(self):
        return self.heading_degrees

    def distance(self, x, y=None):
        if y is None:
            x, y = x.position() if isinstance(x, Turtle) else x
        return math.hypot(x - self.position_now[0], y - self.position_now[1])

    def towards(self, x, y=None):
        if y is None:
            x, y = x.position() if isinstance(x, Turtle) else x
        return math.degrees(math.atan2(y - self.position_now[1], x - self.position_now[0])) % 360

    # ---- showing the turtle ----
    def hideturtle(self):
        self.is_visible = False

    def showturtle(self):
        self.is_visible = True

    def isvisible(self):
        return self.is_visible

    def speed(self, *arguments):
        return 0

    def shape(self, *arguments):
        return "classic"

    def shapesize(self, *arguments, **keyword_arguments):
        pass

    turtlesize = shapesize

    def clear(self):
        self.screen.clear()

    def reset(self):
        self.screen.clear()
        self.position_now, self.heading_degrees = (0.0, 0.0), 0.0

    def getscreen(self):
        return self.screen

    # ---- drawing helpers ----
    def draw_line(self, start, end, line_color=None, line_width=None):
        """A line in turtle coordinates; thick lines get round ends so corners look joined."""
        line_color = self.pen_color if line_color is None else line_color
        line_width = self.pen_width if line_width is None else line_width
        start_point, end_point = self.screen.to_screen(start), self.screen.to_screen(end)
        if line_width <= 1:
            pygame.draw.aaline(self.screen.drawing, line_color, start_point, end_point)
        else:
            pygame.draw.line(self.screen.drawing, line_color, start_point, end_point, line_width)
            for point in (start_point, end_point):
                pygame.draw.circle(self.screen.drawing, line_color, point, line_width / 2)

    def draw_arrow(self, picture):
        """The classic turtle arrowhead at the turtle's position (only if it's showing)."""
        if not self.is_visible:
            return
        angle = math.radians(self.heading_degrees)
        tip_x, tip_y = self.position_now[0] + math.cos(angle) * 9, self.position_now[1] + math.sin(angle) * 9
        corners = [(tip_x, tip_y)]
        for side in (140, -140):
            corner_angle = angle + math.radians(side)
            corners.append((self.position_now[0] + math.cos(corner_angle) * 9, self.position_now[1] + math.sin(corner_angle) * 9))
        pygame.draw.polygon(picture, self.pen_color, [self.screen.to_screen(corner) for corner in corners])

    # Real turtle's short names
    fd = forward
    bk = back = backward
    rt = right
    lt = left
    setpos = setposition = goto
    seth = setheading
    pu = up = penup
    pd = down = pendown
    width = pensize
    pos = position
    ht = hideturtle
    st = showturtle


screen = TurtleScreen()


def build_turtle_module():
    """A stand-in `turtle` module: the Turtle class, Screen(), and module-level functions on a default turtle."""
    module = types.ModuleType("turtle")
    module.Turtle = module.Pen = module.RawTurtle = Turtle
    module.TurtleScreen = TurtleScreen
    module.Screen = lambda: screen
    module.Terminator = SystemExit
    default_turtle = {}

    def get_default_turtle():
        """Created on first use, like real turtle's anonymous turtle."""
        if "turtle" not in default_turtle:
            default_turtle["turtle"] = Turtle()
        return default_turtle["turtle"]

    module.getturtle = module.getpen = get_default_turtle

    turtle_method_names = [name for name in dir(Turtle) if not name.startswith("_") and name not in ("draw_line", "draw_arrow")]
    for method_name in turtle_method_names:
        # turtle.forward(10) -> the default turtle's forward(10)
        module.__dict__[method_name] = (lambda name: lambda *arguments, **keyword_arguments:
                                        getattr(get_default_turtle(), name)(*arguments, **keyword_arguments))(method_name)
    screen_method_names = ["setup", "screensize", "window_width", "window_height", "bgcolor", "colormode", "tracer", "update",
                           "ontimer", "mainloop", "done", "exitonclick", "title", "delay", "listen", "onkey", "onkeypress",
                           "onkeyrelease", "onclick", "onscreenclick", "bye", "clearscreen", "resetscreen"]
    for method_name in screen_method_names:
        module.__dict__[method_name] = getattr(screen, method_name)
    module.turtles = screen.turtles_list
    return module


if __name__ == "__main__":
    visualizer_path, frame_file_path, overrides = read_arguments()
    frame_controller = FrameController(frame_file_path)
    screen.controller = frame_controller
    install_time_hooks()
    sys.modules["turtle"] = build_turtle_module()
    frame_controller.start_listening()
    try:
        run_visualizer_code(visualizer_path, overrides, frame_controller)
    except SystemExit:
        pass
    # The code ended without done(): keep its picture on screen
    screen.mainloop()
