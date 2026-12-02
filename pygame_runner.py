"""pygame adapter: runs ONE pygame visualizer in its own hidden process and streams its frames to Prizmathic.

Prizmathic starts this file like:  python pygame_runner.py <visualizer.py> <frame_file> <overrides_json>

- pygame's window is hidden (SDL "dummy" driver), so the visualizer draws off-screen.
- pygame.display.flip()/update() are swapped for our hook, so every finished frame goes to Prizmathic.
- pygame's clock and timers follow the virtual clock (pause / slow / fast).
"""

import os

# These must be set BEFORE pygame is imported: hide the window and silence pygame audio.
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import pygame

from runner_common import (
    MAX_FRAME_HEIGHT, MAX_FRAME_WIDTH, FrameController, install_time_hooks,
    read_arguments, real_perf_counter, real_sleep, run_visualizer_code, virtual_clock,
)


class VirtualPygameClock:
    """Drop-in replacement for pygame.time.Clock that follows the virtual clock."""

    def __init__(self):
        self.last_real_tick = real_perf_counter()
        self.last_virtual_tick = virtual_clock.now()
        self.frame_milliseconds = 0.0
        self.recent_frame_lengths = []

    def tick(self, framerate=0):
        """Wait so frames come at framerate x speed, then return VIRTUAL milliseconds since the last tick."""
        if framerate and framerate > 0 and not virtual_clock.export_mode:
            real_frame_interval = (1.0 / framerate) / virtual_clock.speed
            time_left = real_frame_interval - (real_perf_counter() - self.last_real_tick)
            if time_left > 0:
                real_sleep(time_left)
        self.last_real_tick = real_perf_counter()
        virtual_now = virtual_clock.now()
        self.frame_milliseconds = (virtual_now - self.last_virtual_tick) * 1000.0
        self.last_virtual_tick = virtual_now
        self.recent_frame_lengths = (self.recent_frame_lengths + [self.frame_milliseconds])[-30:]
        return int(round(self.frame_milliseconds))

    tick_busy_loop = tick

    def get_time(self):
        return int(round(self.frame_milliseconds))

    get_rawtime = get_time

    def get_fps(self):
        average_length = sum(self.recent_frame_lengths) / max(1, len(self.recent_frame_lengths))
        return 1000.0 / average_length if average_length > 0 else 0.0


def install_pygame_time_hooks():
    """pygame's own timing functions follow the virtual clock too."""
    pygame.time.Clock = VirtualPygameClock
    pygame.time.get_ticks = lambda: int(virtual_clock.now() * 1000)
    pygame.time.delay = lambda milliseconds: virtual_clock.sleep(max(0, milliseconds) / 1000)
    pygame.time.wait = pygame.time.delay


def install_display_hooks(controller):
    """Swap pygame's flip/update so every finished frame passes through Prizmathic."""
    original_flip = pygame.display.flip
    original_update = pygame.display.update

    def send_screen():
        screen_surface = pygame.display.get_surface()
        if screen_surface is None:
            return
        width, height = screen_surface.get_size()
        if width > MAX_FRAME_WIDTH or height > MAX_FRAME_HEIGHT:
            shrink = min(MAX_FRAME_WIDTH / width, MAX_FRAME_HEIGHT / height)
            screen_surface = pygame.transform.smoothscale(screen_surface, (int(width * shrink), int(height * shrink)))
            width, height = screen_surface.get_size()
        controller.on_frame_finished(width, height, pygame.image.tobytes(screen_surface, "RGBX"))

    def hooked_flip():
        original_flip()
        send_screen()

    def hooked_update(*arguments, **keyword_arguments):
        original_update(*arguments, **keyword_arguments)
        send_screen()

    pygame.display.flip = hooked_flip
    pygame.display.update = hooked_update


if __name__ == "__main__":
    visualizer_path, frame_file_path, overrides = read_arguments()
    frame_controller = FrameController(frame_file_path)
    install_time_hooks()
    install_pygame_time_hooks()
    install_display_hooks(frame_controller)
    frame_controller.start_listening()
    run_visualizer_code(visualizer_path, overrides, frame_controller)
