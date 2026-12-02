"""Pieces every adapter runner shares: the virtual clock, the frame file, and Prizmathic's messages.

An adapter (pygame_runner.py, matplotlib_runner.py, ...) only has to:
1. install its library's hooks,
2. hand each finished frame to FrameController.on_frame_finished(width, height, pixel_bytes),
3. call run_visualizer_code() to start the visualizer file.
"""

import ast
import builtins
import json
import mmap
import os
import struct
import sys
import threading
import time
from pathlib import Path

import scanner

# Keep the REAL time functions before anything replaces them. Prizmathic's own code uses these.
real_perf_counter = time.perf_counter
real_sleep = time.sleep
real_epoch_start = time.time()

# Frame file layout: a small header, then raw 4-byte pixels (RGBX or RGBA).
# Header = magic text, frame counter, width, height (all unsigned 32-bit numbers).
FRAME_HEADER_FORMAT = "<4sIII"
FRAME_HEADER_SIZE = 32
FRAME_MAGIC = b"PRSM"
MAX_FRAME_WIDTH = 3840
MAX_FRAME_HEIGHT = 2160
FRAME_FILE_SIZE = FRAME_HEADER_SIZE + MAX_FRAME_WIDTH * MAX_FRAME_HEIGHT * 4


class VirtualClock:
    """A clock that can pause and run at any speed. Everything time-related in the visualizer reads this."""

    def __init__(self):
        self.speed = 1.0
        self.paused = False
        self.real_anchor = real_perf_counter()
        self.virtual_anchor = 0.0
        # Export mode: time only moves when Prizmathic asks for the next frame (exact, never skips)
        self.export_mode = os.environ.get("PRISMATIC_EXPORT") == "1"
        self.export_time = 0.0

    def now(self):
        """Virtual seconds since the visualizer started."""
        if self.export_mode:
            return self.export_time
        if self.paused:
            return self.virtual_anchor
        return self.virtual_anchor + (real_perf_counter() - self.real_anchor) * self.speed

    def rebase(self):
        """Lock in the current virtual time so a speed or pause change starts from here."""
        self.virtual_anchor = self.now()
        self.real_anchor = real_perf_counter()

    def set_speed(self, new_speed):
        self.rebase()
        self.speed = max(0.01, float(new_speed))

    def set_paused(self, should_pause):
        self.rebase()
        self.paused = bool(should_pause)

    def sleep(self, virtual_seconds):
        """Sleep for an amount of VIRTUAL time (shorter when fast, longer when slow). Never sleeps while exporting."""
        if not self.export_mode:
            real_sleep(max(0.0, virtual_seconds) / self.speed)


virtual_clock = VirtualClock()


def install_time_hooks():
    """Swap Python's time functions for virtual-clock versions so pause/slow/fast reach the visualizer."""
    time.time = lambda: real_epoch_start + virtual_clock.now()
    time.perf_counter = virtual_clock.now
    time.monotonic = virtual_clock.now
    time.sleep = virtual_clock.sleep


class FrameController:
    """Receives Prizmathic's messages, applies them between frames, and publishes each finished frame."""

    def __init__(self, frame_file_path):
        frame_file = open(frame_file_path, "r+b")
        self.frame_memory = mmap.mmap(frame_file.fileno(), FRAME_FILE_SIZE)
        frame_file.close()
        self.frame_counter = 0
        self.message_lock = threading.Lock()
        self.pending_values = {}
        self.pending_spectrum = None
        self.namespace = None  # the visualizer's global variables, filled in before it runs
        self.step_ready = threading.Event()   # export mode: set when Prizmathic asks for the next frame
        self.next_step_time = 0.0

    def start_listening(self):
        threading.Thread(target=self.listen_for_messages, daemon=True).start()

    def listen_for_messages(self):
        """Background thread: read JSON lines from Prizmathic and store them until the next frame."""
        for line in sys.stdin:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            with self.message_lock:
                if "values" in message:
                    self.pending_values.update(message["values"])
                if "spectrum" in message:
                    self.pending_spectrum = message["spectrum"]
            # Speed and pause take effect immediately so the clock stays exact
            if "speed" in message:
                virtual_clock.set_speed(message["speed"])
            if "paused" in message:
                virtual_clock.set_paused(message["paused"])
            if "step_time" in message:
                self.next_step_time = float(message["step_time"])
                self.step_ready.set()
        # stdin closed means Prizmathic went away, so stop too
        os._exit(0)

    def apply_pending_messages(self):
        """Copy new slider values and spectrum into the visualizer's globals."""
        with self.message_lock:
            new_values, self.pending_values = self.pending_values, {}
            new_spectrum, self.pending_spectrum = self.pending_spectrum, None
        if self.namespace is None:
            return
        self.namespace.update(new_values)
        if new_spectrum is not None and scanner.RESERVED_PREFIX + "SPECTRUM" in self.namespace:
            self.namespace[scanner.RESERVED_PREFIX + "SPECTRUM"] = new_spectrum

    def write_header(self, width, height):
        header = struct.pack(FRAME_HEADER_FORMAT, FRAME_MAGIC, self.frame_counter, width, height)
        self.frame_memory[0:FRAME_HEADER_SIZE] = header.ljust(FRAME_HEADER_SIZE, b"\0")

    def publish_frame(self, width, height, pixel_bytes):
        """Copy 4-byte-per-pixel image data into the shared frame file."""
        if width * height * 4 > FRAME_FILE_SIZE - FRAME_HEADER_SIZE:
            return  # adapters shrink oversized frames before calling this
        # Odd counter = "being written", even = "ready". Prizmathic skips frames it catches mid-write.
        self.frame_counter += 1
        self.write_header(width, height)
        self.frame_memory[FRAME_HEADER_SIZE:FRAME_HEADER_SIZE + len(pixel_bytes)] = pixel_bytes
        self.frame_counter += 1
        self.write_header(width, height)

    def on_frame_finished(self, width, height, pixel_bytes):
        """Publish the frame, apply new messages, and hold here while paused (or until the next export step)."""
        self.publish_frame(width, height, pixel_bytes)
        if virtual_clock.export_mode:
            # Wait for Prizmathic to take this frame and ask for the next one at an exact time
            self.step_ready.wait()
            self.step_ready.clear()
            self.apply_pending_messages()
            virtual_clock.export_time = self.next_step_time
            return
        self.apply_pending_messages()
        while virtual_clock.paused:
            real_sleep(1 / 60)
            self.apply_pending_messages()


def run_visualizer_code(visualizer_path, overrides, controller):
    """Load the visualizer's code with our starting values and run it as if it were started directly."""
    source_path = Path(visualizer_path).resolve()
    source_text = source_path.read_text(encoding="utf-8")
    syntax_tree = scanner.apply_overrides(ast.parse(source_text, filename=str(source_path)), overrides)
    compiled_code = compile(syntax_tree, str(source_path), "exec")

    os.chdir(source_path.parent)
    sys.path.insert(1, str(source_path.parent))
    sys.argv = [str(source_path)]
    # PRISMATIC_HOSTED tells a Studio block that Prizmathic draws its elements (with GPU effects) instead
    visualizer_globals = {"__name__": "__main__", "__file__": str(source_path), "__builtins__": builtins, "PRISMATIC_HOSTED": True}
    controller.namespace = visualizer_globals
    exec(compiled_code, visualizer_globals)


def read_arguments():
    """Command line: <visualizer.py> <frame_file> [overrides_json]."""
    overrides = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
    return sys.argv[1], sys.argv[2], overrides
