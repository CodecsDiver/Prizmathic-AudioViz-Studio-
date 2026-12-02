"""matplotlib adapter: runs ONE matplotlib visualizer in its own hidden process and streams its frames.

Prizmathic starts this file like:  python matplotlib_runner.py <visualizer.py> <frame_file> <overrides_json>

It understands the three common ways matplotlib art is written:
1. FuncAnimation + plt.show()  -> Prizmathic drives the animation frame by frame itself
2. a loop with plt.pause()      -> every pause() sends a frame
3. a still figure + plt.show() -> the picture is shown and kept on screen
Drawing happens off-screen (the "Agg" backend), so no matplotlib window ever opens.
"""

import os

# Must be set BEFORE matplotlib is imported: draw off-screen, never open a window.
os.environ["MPLBACKEND"] = "Agg"

import matplotlib

matplotlib.use("Agg", force=True)

import matplotlib.animation as animation_module
import matplotlib.pyplot as pyplot
import numpy
from matplotlib.backend_bases import FigureCanvasBase

from runner_common import (
    MAX_FRAME_HEIGHT, MAX_FRAME_WIDTH, FrameController, install_time_hooks,
    read_arguments, real_perf_counter, real_sleep, run_visualizer_code, virtual_clock,
)

STILL_FIGURE_REFRESH_SECONDS = 0.1   # how often a still picture is re-sent
created_animations = []              # every Animation the visualizer makes, newest last


def track_animations():
    """Remember every animation the visualizer creates, so plt.show() can drive it."""
    original_init = animation_module.Animation.__init__

    def tracking_init(animation, *arguments, **keyword_arguments):
        original_init(animation, *arguments, **keyword_arguments)
        created_animations.append(animation)

    animation_module.Animation.__init__ = tracking_init


def send_figure(controller, figure):
    """Render the figure and hand its pixels to Prizmathic."""
    canvas = figure.canvas
    canvas.draw()
    pixels = numpy.asarray(canvas.buffer_rgba())
    height, width = pixels.shape[0], pixels.shape[1]
    if width > MAX_FRAME_WIDTH or height > MAX_FRAME_HEIGHT:
        # Huge figures: keep every Nth pixel so it fits the frame file
        step = int(numpy.ceil(max(width / MAX_FRAME_WIDTH, height / MAX_FRAME_HEIGHT)))
        pixels = numpy.ascontiguousarray(pixels[::step, ::step])
        height, width = pixels.shape[0], pixels.shape[1]
    controller.on_frame_finished(width, height, pixels.tobytes())


def drive_animation(controller, animation):
    """Play a FuncAnimation ourselves: draw each frame, send it, wait its interval (scaled by speed)."""
    figure = animation._fig
    frame_interval = max(1, animation._interval) / 1000
    should_repeat = getattr(animation, "_repeat", True)
    animation._init_draw()
    while True:
        for frame_data in animation.new_frame_seq():
            frame_started = real_perf_counter()
            animation._draw_next_frame(frame_data, blit=False)
            send_figure(controller, figure)
            time_left = frame_interval / virtual_clock.speed - (real_perf_counter() - frame_started)
            if time_left > 0 and not virtual_clock.export_mode:
                real_sleep(time_left)
        if not should_repeat:
            hold_figure(controller, figure)


def hold_figure(controller, figure):
    """Keep showing a finished or still picture (never returns; Prizmathic stops the process)."""
    while True:
        send_figure(controller, figure)
        if not virtual_clock.export_mode:
            real_sleep(STILL_FIGURE_REFRESH_SECONDS)


def install_pyplot_hooks(controller):
    """Swap plt.show(), plt.pause(), and canvas.flush_events() so frames reach Prizmathic."""

    def hooked_show(*arguments, **keyword_arguments):
        if created_animations:
            drive_animation(controller, created_animations[-1])
        elif pyplot.get_fignums():
            hold_figure(controller, pyplot.gcf())

    def hooked_pause(interval):
        if pyplot.get_fignums():
            send_figure(controller, pyplot.gcf())
        virtual_clock.sleep(interval)

    def hooked_flush_events(canvas):
        send_figure(controller, canvas.figure)

    pyplot.show = hooked_show
    pyplot.pause = hooked_pause
    FigureCanvasBase.flush_events = hooked_flush_events


if __name__ == "__main__":
    visualizer_path, frame_file_path, overrides = read_arguments()
    frame_controller = FrameController(frame_file_path)
    install_time_hooks()
    track_animations()
    install_pyplot_hooks(frame_controller)
    frame_controller.start_listening()
    run_visualizer_code(visualizer_path, overrides, frame_controller)
