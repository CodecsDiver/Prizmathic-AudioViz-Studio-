"""The bridge between the QML interface and everything else.

QML only ever talks to this object. It:
- starts/stops the visualizer process and pulls its frames into the FrameViews
- keeps the slider layout, applies slider values, and restarts when a "restart" setting changes
- runs the song, bakes it, and pushes audio-driven values through the routes
- saves and loads the theme and all other settings
"""

import collections
import copy
import json
import mmap
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage

import audio_baker
import scanner
from audio_player import EQ_BANDS, AudioPlayer
import routing
import stems
import shader_visualizer
import studio_elements
import timeline
from exporter import MovieExporter
from code_editor import DEFAULT_SYNTAX_COLORS, NEW_GPU_VISUALIZER_TEMPLATE, NEW_VISUALIZER_TEMPLATE, SYNTAX_COLOR_LABELS, PythonHighlighter
from routing import DEFAULT_ROUTE_MODE, ROUTE_MODES, SLICE_COLOR_CYCLE, Router
from settings import DEFAULT_THEME, SettingsStore, data_folder

from runner_common import FRAME_FILE_SIZE, FRAME_HEADER_FORMAT, FRAME_HEADER_SIZE, FRAME_MAGIC

PROJECT_FOLDER = Path(__file__).resolve().parent
LIBRARY_FOLDER = PROJECT_FOLDER / "library"

# Which runner process handles each adapter the scanner can report
ADAPTER_RUNNERS = {
    "pygame": PROJECT_FOLDER / "pygame_runner.py",
    "matplotlib": PROJECT_FOLDER / "matplotlib_runner.py",
    "turtle": PROJECT_FOLDER / "turtle_runner.py",
    "pillow": PROJECT_FOLDER / "pillow_runner.py",
}

DEFAULT_SLOT_COUNT = 4
AUDIO_EXTENSIONS = {".wav", ".mp3"}


def pretty_name(raw_name):
    """'PEN_OFFSET_D' -> 'Pen Offset D', 'pulse_rings' -> 'Pulse Rings'."""
    return " ".join(word.capitalize() for word in raw_name.replace("-", "_").split("_") if word)


def library_name(file_stem):
    """'pulse_rings' -> 'Pulse Rings', 'pulse_rings_gpu' -> 'Pulse Rings · GPU'."""
    if file_stem.endswith("_gpu"):
        return pretty_name(file_stem[:-4]) + " · GPU"
    return pretty_name(file_stem)


def local_path(location):
    """Accept either a file:// URL from QML or a plain path."""
    return QUrl(location).toLocalFile() if location.startswith("file:") else location


class Bridge(QObject):
    """Everything QML can read (Properties) and do (Slots)."""

    libraryChanged = Signal()
    visualizerChanged = Signal()
    slotsChanged = Signal()
    transportChanged = Signal()
    statusChanged = Signal()
    songsChanged = Signal()
    audioChanged = Signal()
    slicesChanged = Signal()
    routesChanged = Signal()
    themeChanged = Signal()
    liveChanged = Signal()
    bakeProgress = Signal(str, float)   # emitted from the bake thread
    bakeFinished = Signal(str, str)     # song path, error ('' when fine)
    stemProgress = Signal(str, str)     # song path, status text (from the stem thread)
    stemFinished = Signal(str, str)     # song path, error ('' when fine)

    def __init__(self):
        super().__init__()
        self.settings = SettingsStore()
        self.router = Router()
        self.player = AudioPlayer()
        self.player.stateChanged.connect(self.audioChanged)
        self.player.set_volume(self.settings.get("volume"))
        self.player.set_balance(self.settings.get("balance"))
        for band_index, gain in enumerate(self.settings.get("eqGains")):
            self.player.set_eq_gain(band_index, gain)

        # Visualizer state
        self.frame_views = []
        self.visualizer_path = ""
        self.scan_result = None
        self.tunables_by_name = {}
        self.slot_names = []          # one tunable name per slider ('' = unassigned)
        self.base_values = {}         # what the sliders say, before audio is added
        self.range_overrides = {}     # name -> [minimum, maximum] the user typed in edit mode
        self.routes = []
        self.last_sent_values = {}
        self.speed = 1.0
        self.paused = False
        self.process = None
        self.shader_path = ""            # GPU visualizers: the compiled shader the stage draws
        self.shader_settings = []          # setting names in uniform order
        self.shader_parameters = [0.0] * shader_visualizer.SETTING_SLOTS
        self.shader_spectrum = [0.0] * shader_visualizer.SPECTRUM_BANDS
        self.stderr_lines = collections.deque(maxlen=40)
        self.frame_file_path = None
        self.frame_memory = None
        self.last_frame_counter = 0
        self.frames_this_second = 0
        self.frames_per_second = 0
        self.status_text = "Pick a visualizer to start"
        self.error_text = ""

        # Audio state
        self.slices = self.settings.get("slices")
        self.songs = [path for path in self.settings.get("songs") if Path(path).exists()]
        self.bake_status = {}         # song path -> "Baked" / "Baking 40%" / "Not baked" / error text
        self.stem_status = {}         # song path -> "", "Splitting 42%", "Ready", "Stem split failed: ..."
        self.baked_spectra = {}       # song path -> BakedSpectrum
        self.stem_spectra = {}        # song path -> {"Drums stem": BakedSpectrum, ...}
        self.live_values = {}
        self.slice_levels = {}        # slice name -> loudness (0-1), for the wheel and chips
        self.slice_signals = {}       # slice name -> {"level": .., "hits": ..}, for the routes
        self.sync_offset_milliseconds = float(self.settings.get("syncOffsetMs"))
        self.spectrum_ring = [0.0] * audio_baker.BAKE_BIN_COUNT
        self.audio_message = ""
        for song_path in self.songs:
            self.bake_status[song_path] = "Baked" if self.bake_exists(song_path) else "Not baked"
            self.stem_status[song_path] = "Ready" if stems.stems_are_ready(song_path) else ""

        # Code sidebar state
        self.editor_path = ""         # file open in the code editor ('' = new, unsaved)
        self.editor_message = ""
        self.highlighter = None

        # MP4 export
        self.exporter = MovieExporter(self)
        self.exporter.progressChanged.connect(self.exportChanged)
        self.export_stage = None

        self.bakeProgress.connect(self.on_bake_progress)
        self.bakeFinished.connect(self.on_bake_finished)
        self.stemProgress.connect(self.on_stem_progress)
        self.stemFinished.connect(self.on_stem_finished)

        # Timers: frames + audio every ~16 ms, fps counter, delayed restart, delayed save
        self.tick_count = 0
        # Studio state: motion clock, live element values, spectrum for bars
        self.motion_seconds = 0.0
        self.last_tick_time = time.perf_counter()
        self.element_values = {}
        self.studio_spectrum = []
        self.studio_elements = []
        self.studio_canvas = dict(studio_elements.DEFAULT_CANVAS)
        self.looks = []                                 # named snapshots of live settings
        self.timeline = {"enabled": True, "markers": []}  # markers that switch looks at song moments
        self.timeline_seconds = 0.0                     # the song moment the timeline is showing
        self.undo_stack = []                            # earlier Studio states (newest last)
        self.redo_stack = []                            # states undone, ready to redo
        self.history_current = None                     # the Studio state as last written
        self.restoring_history = False
        self.timeline_flash = 0.0
        self.timeline_index = -1
        self.studio_write_timer = QTimer(self)
        self.studio_write_timer.setSingleShot(True)
        self.studio_write_timer.setInterval(500)
        self.studio_write_timer.timeout.connect(self.write_studio_block)
        self.frame_timer = QTimer(self)
        self.frame_timer.timeout.connect(self.tick)
        self.frame_timer.start(16)
        self.fps_timer = QTimer(self)
        self.fps_timer.timeout.connect(self.update_fps)
        self.fps_timer.start(1000)
        self.restart_timer = QTimer(self)
        self.restart_timer.setSingleShot(True)
        self.restart_timer.setInterval(350)
        self.restart_timer.timeout.connect(self.start_visualizer)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(600)
        self.save_timer.timeout.connect(self.settings.save)

    # ================= Startup / shutdown =================
    @Slot()
    def restoreSession(self):
        """Reopen the last song and visualizer (called once the interface is ready)."""
        last_song = self.settings.get("lastSong")
        if last_song in self.songs:
            self.selectSong(last_song)
        last_visualizer = self.settings.get("lastVisualizer") or str(LIBRARY_FOLDER / "spirograph.py")
        if Path(last_visualizer).exists():
            self.openVisualizer(last_visualizer)

    def shutdown(self):
        """Stop the visualizer process and save before the app closes."""
        self.stop_visualizer()
        self.player.stop_output()
        self.settings.save()

    def request_save(self):
        """Save soon (many quick changes become one write)."""
        self.save_timer.start()

    # ================= Library =================
    def get_library(self):
        entries = [{"name": library_name(path.stem), "path": str(path), "isLibrary": True}
                   for path in sorted(LIBRARY_FOLDER.glob("*.py"))]
        for recent_path in self.settings.get("recentVisualizers"):
            if Path(recent_path).exists() and Path(recent_path).parent != LIBRARY_FOLDER:
                entries.append({"name": library_name(Path(recent_path).stem), "path": recent_path, "isLibrary": False})
        return entries

    library = Property("QVariantList", get_library, notify=libraryChanged)

    @Slot(str)
    def forgetVisualizer(self, path):
        """Remove one of your own files from the list (the file itself is untouched)."""
        recent = [entry for entry in self.settings.get("recentVisualizers") if entry != path]
        self.settings.set("recentVisualizers", recent)
        self.request_save()
        self.libraryChanged.emit()

    # ================= Opening a visualizer =================
    @Slot(str)
    def openVisualizer(self, location):
        """Scan the file, set up its sliders and routes, and start it immediately."""
        path = str(Path(local_path(location)).resolve())
        self.stop_visualizer()
        self.visualizer_path = path
        self.scan_result = scanner.scan_file(path)
        self.tunables_by_name = {tunable.name: tunable for tunable in self.scan_result.tunables}
        self.router.reset()
        self.last_sent_values = {}
        self.error_text = ""

        # Remember your own files in the library list
        if Path(path).parent != LIBRARY_FOLDER:
            recent = [entry for entry in self.settings.get("recentVisualizers") if entry != path]
            self.settings.set("recentVisualizers", [path] + recent[:19])
        self.settings.set("lastVisualizer", path)
        self.request_save()

        self.studio_elements = list(self.scan_result.studio_elements)
        self.studio_canvas = dict(self.scan_result.studio_canvas or studio_elements.DEFAULT_CANVAS)
        self.looks = list(self.scan_result.studio_looks)
        self.timeline = dict(self.scan_result.studio_timeline or {"enabled": True, "markers": []})
        self.load_layout()
        self.reset_studio_history()
        if self.scan_result.error:
            self.set_status(self.scan_result.error, is_error=True)
        else:
            self.start_visualizer()
        for frame_view in self.frame_views:
            frame_view.clear()
        self.libraryChanged.emit()
        self.visualizerChanged.emit()
        self.slotsChanged.emit()
        self.routesChanged.emit()
        self.studioChanged.emit()

    def load_layout(self):
        """Restore saved sliders/routes for this file, or build them from its preset, or pick sensible ones."""
        saved_layout = self.settings.get("layouts").get(self.visualizer_path)
        preset = self.scan_result.preset or {}
        # A file whose preset got a new version (like the rebuilt library) starts fresh from that preset
        if saved_layout and saved_layout.get("presetVersion", 1) != preset.get("version", 1):
            saved_layout = None
        self.base_values = {name: tunable.default for name, tunable in self.tunables_by_name.items()}
        if saved_layout:
            self.slot_names = [name if name in self.tunables_by_name else "" for name in saved_layout.get("slots", [])]
            self.range_overrides = {name: span for name, span in saved_layout.get("ranges", {}).items() if name in self.tunables_by_name}
            for name, value in saved_layout.get("values", {}).items():
                if name in self.tunables_by_name:
                    self.base_values[name] = value
            self.routes = [route for route in saved_layout.get("routes", []) if route.get("target") in self.tunables_by_name]
        else:
            preset_sliders = [name for name in preset.get("sliders", []) if name in self.tunables_by_name]
            # The file's own settings first; Studio layer settings live on the Studio tab
            live_first = [tunable.name for tunable in self.scan_result.tunables if tunable.is_live and not tunable.is_studio]
            others = [tunable.name for tunable in self.scan_result.tunables if not tunable.is_live and not tunable.is_studio]
            chosen = preset_sliders or (live_first + others)[:DEFAULT_SLOT_COUNT]
            self.slot_names = chosen + [""] * max(0, DEFAULT_SLOT_COUNT - len(chosen))
            self.range_overrides = {}
            self.routes = [dict(route) for route in preset.get("routes", []) if route.get("target") in self.tunables_by_name]
        if not self.slot_names:
            self.slot_names = [""] * DEFAULT_SLOT_COUNT

    @Slot()
    def saveLayout(self):
        """Remember this file's sliders, values, ranges, and routes."""
        if not self.visualizer_path:
            return
        defaults = {name: tunable.default for name, tunable in self.tunables_by_name.items()}
        layouts = self.settings.get("layouts")
        layouts[self.visualizer_path] = {
            "slots": self.slot_names,
            "values": {name: value for name, value in self.base_values.items()
                       if value != defaults.get(name) and not getattr(self.tunables_by_name.get(name), "is_studio", False)},
            "ranges": self.range_overrides,
            "routes": self.routes,
            "presetVersion": (self.scan_result.preset or {}).get("version", 1) if self.scan_result else 1,
        }
        self.settings.set("layouts", layouts)
        self.request_save()

    @Slot()
    def resetLayout(self):
        """Forget this file's saved layout and go back to its preset/defaults."""
        layouts = self.settings.get("layouts")
        layouts.pop(self.visualizer_path, None)
        self.settings.set("layouts", layouts)
        self.request_save()
        if self.visualizer_path:
            self.openVisualizer(self.visualizer_path)

    # ================= Visualizer process =================
    def start_visualizer(self, export_mode=False):
        """(Re)start the runner process with the current slider values baked in. export_mode = exact-time stepping."""
        if not self.visualizer_path or not self.scan_result or self.scan_result.error:
            return
        self.stop_visualizer()
        if self.scan_result.adapter == "shader":
            self.start_shader_visualizer()
            return
        defaults = {name: tunable.default for name, tunable in self.tunables_by_name.items()}
        overrides = {name: value for name, value in self.base_values.items() if value != defaults.get(name)}

        shared_memory_folder = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()
        file_handle, self.frame_file_path = tempfile.mkstemp(prefix="prismatic-", suffix=".frame", dir=shared_memory_folder)
        os.ftruncate(file_handle, FRAME_FILE_SIZE)
        self.frame_memory = mmap.mmap(file_handle, FRAME_FILE_SIZE)
        os.close(file_handle)
        self.last_frame_counter = 0
        self.stderr_lines.clear()

        runner_path = ADAPTER_RUNNERS[self.scan_result.adapter]
        self.process = subprocess.Popen(
            [sys.executable, str(runner_path), self.visualizer_path, self.frame_file_path, json.dumps(overrides)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, bufsize=1, cwd=str(PROJECT_FOLDER),
            env={**os.environ, "PRISMATIC_EXPORT": "1" if export_mode else "0"},
        )
        threading.Thread(target=self.read_errors, args=(self.process,), daemon=True).start()
        self.send_message({"speed": self.speed, "paused": self.paused})
        self.last_sent_values = dict(self.base_values)
        self.error_text = ""
        self.set_status("Starting…")

    def read_errors(self, process):
        """Background thread: keep the last lines the visualizer printed to stderr (tracebacks)."""
        for line in process.stderr:
            self.stderr_lines.append(line.rstrip())

    def stop_visualizer(self):
        """Stop the runner process and free the frame file (and drop any GPU visualizer)."""
        if self.shader_path:
            self.shader_path = ""
            self.shaderChanged.emit()
        if self.process is not None:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            self.process.kill()
            self.process.wait(timeout=3)
            self.process = None
        if self.frame_memory is not None:
            self.frame_memory.close()
            self.frame_memory = None
        if self.frame_file_path:
            try:
                os.remove(self.frame_file_path)
            except OSError:
                pass
            self.frame_file_path = None

    def send_message(self, message):
        """Send one JSON message to the runner."""
        if self.process is None or self.process.poll() is not None:
            return
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass  # the process ended; tick() reports it

    @Slot()
    def restartVisualizer(self):
        self.start_visualizer()

    @Slot(QObject)
    def attachFrameView(self, frame_view):
        """QML registers each FrameView here so it receives frames."""
        self.frame_views.append(frame_view)
        frame_view.destroyed.connect(lambda _object=None, view=frame_view: self.frame_views.remove(view) if view in self.frame_views else None)

    # ================= The heartbeat (~60 times a second) =================
    def tick(self):
        """Read a new frame, follow the song, apply audio routes, and send changed values."""
        self.tick_count += 1
        self.check_process()
        self.read_frame()

        # The moment of the song the visuals should show: what you hear, nudged by the sync offset
        song_seconds = max(0.0, self.player.position() + self.sync_offset_milliseconds / 1000)
        self.timeline_seconds = song_seconds
        baked = self.baked_spectra.get(self.player.song_path)
        song_is_driving = baked is not None and self.player.song_path and (self.player.is_playing or song_seconds > 0)
        self.slice_signals = self.compute_slice_signals(baked, song_seconds) if song_is_driving else {}
        self.slice_levels = {name: signals["level"] for name, signals in self.slice_signals.items()}

        # Motion clock for Studio elements: follows pause and slow/fast like the visualizer does
        tick_now = time.perf_counter()
        if not self.paused:
            self.motion_seconds += (tick_now - self.last_tick_time) * self.speed
        self.last_tick_time = tick_now

        if self.scan_result is not None:
            final_values = self.compute_final_values()
            self.live_values = final_values
            # Studio values go to the GPU stage (visualizer effects count even before the file has a Studio block)
            self.element_values = {name: value for name, value in final_values.items() if self.is_studio_name(name)}
            if self.process is not None:
                self.send_frame_message(final_values, baked, song_seconds)
            if self.shader_path:
                self.update_shader_inputs(final_values, baked, song_seconds)
        self.studio_spectrum = self.compute_studio_spectrum(baked, song_seconds)
        self.motionChanged.emit()

        # The rest of the interface only needs ~30 updates a second
        if self.tick_count % 2 == 0:
            if baked is not None:
                self.spectrum_ring = [round(float(level), 3) for level in baked.normalized_bins(song_seconds)]
            self.liveChanged.emit()

    def compute_slice_signals(self, baked, song_seconds):
        """Every source at one moment: each slice's "level", "hits", and hit "count", plus the beat-grid pulses."""
        signals = {
            audio_slice["name"]: {
                "level": baked.slice_level(audio_slice["low"], audio_slice["high"], song_seconds),
                "hits": baked.slice_hit(audio_slice["low"], audio_slice["high"], song_seconds),
                "count": baked.slice_hit_count(audio_slice["low"], audio_slice["high"], song_seconds),
            }
            for audio_slice in self.slices
        }
        signals.update(baked.beat_signals(song_seconds))
        for stem_name, stem_spectrum in self.stem_spectra.get(self.player.song_path, {}).items():
            signals[stem_name] = {
                "level": stem_spectrum.slice_level(stems.STEM_LOW, stems.STEM_HIGH, song_seconds),
                "hits": stem_spectrum.slice_hit(stems.STEM_LOW, stems.STEM_HIGH, song_seconds),
                "count": stem_spectrum.slice_hit_count(stems.STEM_LOW, stems.STEM_HIGH, song_seconds),
            }
        return signals

    def compute_final_values(self):
        """Every setting's value right now: the slider value (or the timeline's look) plus whatever the music adds."""
        live_names = {name for name, tunable in self.tunables_by_name.items() if tunable.is_live}
        integer_names = {name for name, tunable in self.tunables_by_name.items() if tunable.is_integer}
        starting_values = dict(self.base_values)
        self.timeline_flash, self.timeline_index = 0.0, -1
        if self.timeline.get("enabled", True) and self.timeline.get("markers"):
            look_values, self.timeline_flash, self.timeline_index = timeline.timeline_state(
                self.timeline_seconds, self.timeline["markers"], self.looks, self.base_values)
            starting_values.update({name: value for name, value in look_values.items() if name in live_names})
        final_values = self.router.modulate(starting_values, self.current_ranges(), integer_names, live_names, self.routes, self.slice_signals)
        if self.timeline_flash > 0 and "STAGE_FLASH" in final_values:
            final_values["STAGE_FLASH"] = min(1.0, final_values["STAGE_FLASH"] + self.timeline_flash)
        return final_values

    def send_frame_message(self, final_values, baked, song_seconds):
        """Send the visualizer the live values that changed (Studio values stay in Prizmathic) and the spectrum."""
        changed_values = {
            name: value for name, value in final_values.items()
            if name in self.child_live_names and abs(value - self.last_sent_values.get(name, value + 1)) > 1e-6
        }
        message = {}
        if changed_values:
            message["values"] = changed_values
            self.last_sent_values.update(changed_values)
        if self.scan_result.uses_spectrum and baked is not None and self.player.song_path:
            message["spectrum"] = baked.spectrum_feed(song_seconds, [(audio_slice["low"], audio_slice["high"]) for audio_slice in self.slices])
        if message:
            self.send_message(message)

    def compute_studio_spectrum(self, baked, song_seconds):
        """64 spectrum levels for Studio spectrum bars (only the frequencies inside wheel slices)."""
        if baked is None or not self.player.song_path or not (self.player.is_playing or song_seconds > 0):
            return []
        slice_ranges = [(audio_slice["low"], audio_slice["high"]) for audio_slice in self.slices]
        feed = baked.spectrum_feed(song_seconds, slice_ranges)  # 32 levels
        return [level for level in feed for _repeat in (0, 1)]  # 64, so up to 64 bars each get a value

    @property
    def studio_names(self):
        return {name for name, tunable in self.tunables_by_name.items() if tunable.is_studio}

    @property
    def child_live_names(self):
        """Live settings the visualizer process itself reads (Studio settings are drawn by Prizmathic)."""
        return {name for name, tunable in self.tunables_by_name.items() if tunable.is_live and not tunable.is_studio}

    def read_frame(self):
        """Copy the newest finished frame from the frame file into every FrameView."""
        if self.frame_memory is None:
            return
        magic, counter, width, height = struct.unpack_from(FRAME_HEADER_FORMAT, self.frame_memory, 0)
        if magic != FRAME_MAGIC or counter == self.last_frame_counter or counter % 2 == 1 or width == 0:
            return
        pixel_bytes = self.frame_memory[FRAME_HEADER_SIZE:FRAME_HEADER_SIZE + width * height * 4]
        # If the runner started writing again while we copied, skip this one
        if struct.unpack_from(FRAME_HEADER_FORMAT, self.frame_memory, 0)[1] != counter:
            return
        self.last_frame_counter = counter
        self.frames_this_second += 1
        image = QImage(pixel_bytes, width, height, width * 4, QImage.Format.Format_RGBX8888).copy()
        for frame_view in self.frame_views:
            frame_view.show_frame(image)

    def check_process(self):
        """Notice when the visualizer stops by itself (finished or crashed)."""
        if self.process is None:
            return
        exit_code = self.process.poll()
        if exit_code is None:
            return
        self.process = None
        if exit_code == 0:
            self.set_status("The visualizer finished. Press Restart to run it again.")
        else:
            self.error_text = "\n".join(self.stderr_lines) or f"The visualizer stopped with exit code {exit_code}."
            self.set_status("The visualizer crashed. Details below.", is_error=True)

    def update_fps(self):
        """Once a second: refresh the running status line."""
        self.frames_per_second, self.frames_this_second = self.frames_this_second, 0
        if self.shader_path:
            self.set_status("Paused" if self.paused else "Running on the GPU")
            return
        if self.process is not None and self.frames_per_second > 0:
            state = "Paused" if self.paused else f"Running · {self.frames_per_second} fps"
            self.set_status(state)

    def set_status(self, text, is_error=False):
        if not is_error and self.error_text and self.process is None:
            return
        self.status_text = text
        self.statusChanged.emit()

    # ================= Read-only info for QML =================
    def get_visualizer_name(self):
        return pretty_name(Path(self.visualizer_path).stem) if self.visualizer_path else ""

    def get_visualizer_path(self):
        return self.visualizer_path

    def get_status(self):
        return self.status_text

    def get_error(self):
        return self.error_text

    def get_tunable_options(self):
        """Dropdown choices for a slider: only settings this file really uses."""
        return [{
            "name": tunable.name,
            "label": pretty_name(tunable.name),
            "isLive": tunable.is_live,
        } for tunable in (self.scan_result.tunables if self.scan_result else [])]

    def get_route_targets(self):
        """Route targets: only LIVE settings, since audio has to change them every frame."""
        return [option for option in self.get_tunable_options() if option["isLive"]]

    def current_ranges(self):
        """Every tunable's slider range, including ranges the user typed."""
        return {
            name: tuple(self.range_overrides.get(name, (tunable.minimum, tunable.maximum)))
            for name, tunable in self.tunables_by_name.items()
        }

    def get_slider_slots(self):
        ranges = self.current_ranges()
        slots = []
        for slot_index, name in enumerate(self.slot_names):
            tunable = self.tunables_by_name.get(name)
            minimum, maximum = ranges.get(name, (0, 1))
            slots.append({
                "index": slot_index,
                "tunable": name if tunable else "",
                "label": pretty_name(name) if tunable else "Unassigned",
                "value": self.base_values.get(name, 0),
                "minimum": minimum,
                "maximum": maximum,
                "isInteger": bool(tunable and tunable.is_integer),
                "isLive": bool(tunable and tunable.is_live),
            })
        return slots

    def get_live_values(self):
        return self.live_values

    visualizerName = Property(str, get_visualizer_name, notify=visualizerChanged)
    visualizerPath = Property(str, get_visualizer_path, notify=visualizerChanged)
    statusText = Property(str, get_status, notify=statusChanged)
    errorText = Property(str, get_error, notify=statusChanged)
    tunableOptions = Property("QVariantList", get_tunable_options, notify=visualizerChanged)
    routeTargets = Property("QVariantList", get_route_targets, notify=visualizerChanged)
    sliderSlots = Property("QVariantList", get_slider_slots, notify=slotsChanged)
    liveValues = Property("QVariantMap", get_live_values, notify=liveChanged)

    # ================= Sliders =================
    @Slot(int, str)
    def setSlotTunable(self, slot_index, name):
        """Choose what one slider controls ('' = nothing)."""
        if 0 <= slot_index < len(self.slot_names):
            self.slot_names[slot_index] = name if name in self.tunables_by_name else ""
            self.saveLayout()
            self.slotsChanged.emit()

    @Slot(int, float)
    def setSlotValue(self, slot_index, value):
        """A slider moved. Live settings change next frame; restart settings restart shortly after."""
        if not (0 <= slot_index < len(self.slot_names)):
            return
        name = self.slot_names[slot_index]
        tunable = self.tunables_by_name.get(name)
        if tunable is None:
            return
        self.base_values[name] = int(round(value)) if tunable.is_integer else float(value)
        if tunable.is_studio:
            self.studio_write_timer.start()
        elif not tunable.is_live:
            self.restart_timer.start()

    @Slot(int, float, float)
    def setSlotRange(self, slot_index, minimum, maximum):
        """Set a slider's own minimum and maximum (edit mode)."""
        name = self.slot_names[slot_index] if 0 <= slot_index < len(self.slot_names) else ""
        if name and minimum != maximum:
            self.range_overrides[name] = [min(minimum, maximum), max(minimum, maximum)]
            self.saveLayout()
            self.slotsChanged.emit()

    @Slot(int)
    def resetSlot(self, slot_index):
        """Put one slider back to the file's default value and range."""
        name = self.slot_names[slot_index] if 0 <= slot_index < len(self.slot_names) else ""
        tunable = self.tunables_by_name.get(name)
        if tunable:
            self.base_values[name] = tunable.default
            self.range_overrides.pop(name, None)
            if not tunable.is_live:
                self.restart_timer.start()
            self.saveLayout()
            self.slotsChanged.emit()

    @Slot()
    def addSlot(self):
        self.slot_names.append("")
        self.saveLayout()
        self.slotsChanged.emit()

    @Slot(int)
    def removeSlot(self, slot_index):
        if 0 <= slot_index < len(self.slot_names):
            self.slot_names.pop(slot_index)
            self.saveLayout()
            self.slotsChanged.emit()

    # ================= Transport (play / pause / slow / fast) =================
    def get_speed(self):
        return self.speed

    def get_paused(self):
        return self.paused

    speedValue = Property(float, get_speed, notify=transportChanged)
    isPaused = Property(bool, get_paused, notify=transportChanged)

    @Slot()
    def togglePause(self):
        self.paused = not self.paused
        self.send_message({"paused": self.paused})
        self.set_status("Paused" if self.paused else "Running")
        self.transportChanged.emit()

    @Slot()
    def slower(self):
        self.set_speed(max(0.125, self.speed / 2))

    @Slot()
    def faster(self):
        self.set_speed(min(8.0, self.speed * 2))

    @Slot()
    def resetSpeed(self):
        self.set_speed(1.0)

    def set_speed(self, new_speed):
        """Change the motion clock only. The music keeps its normal speed."""
        self.speed = new_speed
        self.send_message({"speed": self.speed})
        self.transportChanged.emit()

    # ================= Songs and baking =================
    def bake_exists(self, song_path):
        try:
            return audio_baker.bake_file_path(song_path, data_folder() / "bakes").exists()
        except OSError:
            return False

    def get_songs(self):
        return [{
            "name": Path(path).stem,
            "path": path,
            "status": self.bake_status.get(path, "Not baked"),
            "stems": self.stem_status.get(path, ""),
            "isActive": path == self.player.song_path,
        } for path in self.songs]

    songList = Property("QVariantList", get_songs, notify=songsChanged)

    @Slot("QVariantList")
    def addSongs(self, locations):
        """Add WAV/MP3 files from the file browser. The first new one becomes the active song."""
        first_new_song = ""
        for location in locations:
            path = str(Path(local_path(str(location))).resolve())
            if Path(path).suffix.lower() not in AUDIO_EXTENSIONS or path in self.songs:
                continue
            self.songs.append(path)
            self.bake_status[path] = "Baked" if self.bake_exists(path) else "Not baked"
            self.stem_status[path] = "Ready" if stems.stems_are_ready(path) else ""
            first_new_song = first_new_song or path
        self.settings.set("songs", self.songs)
        self.request_save()
        self.songsChanged.emit()
        if first_new_song:
            self.selectSong(first_new_song)

    @Slot(str)
    def removeSong(self, path):
        if path in self.songs:
            self.songs.remove(path)
            if path == self.player.song_path:
                self.player.stop_output()
                self.player.samples = None
                self.player.song_path = ""
                self.player.stateChanged.emit()
            self.settings.set("songs", self.songs)
            self.request_save()
            self.songsChanged.emit()

    @Slot(str)
    def selectSong(self, path):
        """Make this the song that plays and drives the visuals."""
        error = self.player.load(path)
        self.audio_message = error or self.player.status_message
        if not error:
            self.settings.set("lastSong", path)
            self.request_save()
            if self.bake_status.get(path) == "Baked":
                self.load_bake(path)
            if stems.stems_are_ready(path):
                self.stem_status[path] = "Ready"
                self.load_stems(path)
        self.songsChanged.emit()
        self.slicesChanged.emit()   # the route sources include this song's stems
        self.audioChanged.emit()

    @Slot(str)
    def bakeSong(self, path):
        """Analyse the song's frequencies in the background."""
        if self.bake_status.get(path, "").startswith("Baking"):
            return
        self.bake_status[path] = "Baking 0%"
        self.songsChanged.emit()

        def bake_in_background():
            try:
                audio_baker.bake_song(path, data_folder() / "bakes", lambda fraction: self.bakeProgress.emit(path, fraction))
                self.bakeFinished.emit(path, "")
            except Exception as bake_problem:  # report any decode/analysis failure in the UI
                self.bakeFinished.emit(path, str(bake_problem))

        threading.Thread(target=bake_in_background, daemon=True).start()

    def on_bake_progress(self, path, fraction):
        self.bake_status[path] = f"Baking {int(fraction * 100)}%"
        self.songsChanged.emit()

    def on_bake_finished(self, path, error):
        if error:
            self.bake_status[path] = f"Bake failed: {error}"
        else:
            self.bake_status[path] = "Baked"
            self.load_bake(path)
        self.songsChanged.emit()

    def load_bake(self, path):
        try:
            self.baked_spectra[path] = audio_baker.BakedSpectrum(audio_baker.bake_file_path(path, data_folder() / "bakes"))
        except (OSError, ValueError, KeyError) as load_problem:
            self.bake_status[path] = f"Bake unreadable, bake again ({load_problem})"


    # ================= Stems (drums / bass / vocals / other, split by Demucs) =================
    @Slot(str)
    def splitStems(self, path):
        """Split the song into stems in the background, then bake each stem so routes can follow it."""
        if self.stem_status.get(path, "").startswith(("Splitting", "Baking stems", "Setting up")):
            return
        self.stem_status[path] = "Setting up (first time downloads about 1 GB)"
        self.songsChanged.emit()

        def split_in_background():
            try:
                stems.split_and_bake(path, data_folder(), lambda status: self.stemProgress.emit(path, status))
                self.stemFinished.emit(path, "")
            except Exception as split_problem:  # show any failure in the song list
                self.stemFinished.emit(path, str(split_problem))

        threading.Thread(target=split_in_background, daemon=True).start()

    def on_stem_progress(self, path, status):
        self.stem_status[path] = status
        self.songsChanged.emit()

    def on_stem_finished(self, path, error):
        if error:
            self.stem_status[path] = f"Stem split failed: {error}"
        else:
            self.stem_status[path] = "Ready"
            if path == self.player.song_path:
                self.load_stems(path)
                self.slicesChanged.emit()
        self.songsChanged.emit()

    def load_stems(self, path):
        """Read the four stem bakes for this song."""
        try:
            self.stem_spectra[path] = {name: audio_baker.BakedSpectrum(bake_path)
                                       for name, bake_path in stems.stem_bake_paths(path, data_folder()).items()}
        except (OSError, ValueError, KeyError) as load_problem:
            self.stem_status[path] = f"Stem split failed: couldn't read the stem bakes ({load_problem})"

    # ================= Audio controller =================
    def get_song_name(self):
        return self.player.song_name

    def get_song_position(self):
        return self.player.position()

    def get_song_duration(self):
        return self.player.duration

    def get_song_playing(self):
        return self.player.is_playing

    def get_song_baked(self):
        return self.player.song_path in self.baked_spectra

    def get_volume(self):
        return self.player.volume

    def get_balance(self):
        return self.player.balance

    def get_eq_gains(self):
        return list(self.player.eq_gains)

    def get_eq_labels(self):
        return [label for label, _frequency, _filter_type in EQ_BANDS]

    def get_audio_message(self):
        return self.audio_message

    songName = Property(str, get_song_name, notify=audioChanged)
    songPosition = Property(float, get_song_position, notify=liveChanged)
    songDuration = Property(float, get_song_duration, notify=audioChanged)
    songPlaying = Property(bool, get_song_playing, notify=audioChanged)
    songBaked = Property(bool, get_song_baked, notify=songsChanged)
    volume = Property(float, get_volume, notify=audioChanged)
    balance = Property(float, get_balance, notify=audioChanged)
    eqGains = Property("QVariantList", get_eq_gains, notify=audioChanged)
    eqLabels = Property("QVariantList", get_eq_labels, constant=True)
    audioMessage = Property(str, get_audio_message, notify=audioChanged)

    def get_active_song_status(self):
        """Bake status of the playing song ('' when no song is loaded)."""
        return self.bake_status.get(self.player.song_path, "Not baked") if self.player.song_path else ""

    activeSongStatus = Property(str, get_active_song_status, notify=songsChanged)

    @Slot()
    def bakeActiveSong(self):
        """The warning banner's Bake button."""
        if self.player.song_path:
            self.bakeSong(self.player.song_path)

    @Slot()
    def togglePlay(self):
        self.player.toggle()

    @Slot(float)
    def seek(self, seconds):
        self.player.seek(seconds)
        self.router.reset()

    @Slot(float)
    def setVolume(self, volume):
        self.player.set_volume(volume)
        self.settings.set("volume", self.player.volume)
        self.request_save()

    @Slot(float)
    def setBalance(self, balance):
        self.player.set_balance(balance)
        self.settings.set("balance", self.player.balance)
        self.request_save()

    @Slot(int, float)
    def setEqGain(self, band_index, gain_decibels):
        self.player.set_eq_gain(band_index, gain_decibels)
        self.settings.set("eqGains", list(self.player.eq_gains))
        self.request_save()

    @Slot()
    def resetEq(self):
        for band_index in range(len(EQ_BANDS)):
            self.player.set_eq_gain(band_index, 0.0)
        self.settings.set("eqGains", list(self.player.eq_gains))
        self.request_save()
        self.audioChanged.emit()

    # ================= Frequency wheel slices =================
    def get_slices(self):
        return self.slices

    def get_slice_levels(self):
        return self.slice_levels

    def get_spectrum_ring(self):
        return self.spectrum_ring

    slicesList = Property("QVariantList", get_slices, notify=slicesChanged)
    sliceLevels = Property("QVariantMap", get_slice_levels, notify=liveChanged)
    spectrumRing = Property("QVariantList", get_spectrum_ring, notify=liveChanged)

    @Slot(float, float, result=int)
    def addSlice(self, low_frequency, high_frequency):
        """Add a new slice (drawn on the wheel). Returns its index."""
        existing_names = {audio_slice["name"] for audio_slice in self.slices}
        slice_number = len(self.slices) + 1
        while f"Slice {slice_number}" in existing_names:
            slice_number += 1
        self.slices.append({
            "name": f"Slice {slice_number}",
            "low": round(min(low_frequency, high_frequency), 1),
            "high": round(max(low_frequency, high_frequency), 1),
            "color": SLICE_COLOR_CYCLE[len(self.slices) % len(SLICE_COLOR_CYCLE)],
        })
        self.commitSlices()
        return len(self.slices) - 1

    @Slot(int, float, float)
    def updateSliceRange(self, slice_index, low_frequency, high_frequency):
        """Move a slice's edges (while dragging on the wheel or typing Hz)."""
        if 0 <= slice_index < len(self.slices):
            low_frequency = max(audio_baker.LOWEST_FREQUENCY, min(low_frequency, high_frequency))
            high_frequency = min(audio_baker.HIGHEST_FREQUENCY, max(low_frequency * 1.02, high_frequency))
            self.slices[slice_index]["low"] = round(low_frequency, 1)
            self.slices[slice_index]["high"] = round(high_frequency, 1)
            self.slicesChanged.emit()

    @Slot(int, str)
    def renameSlice(self, slice_index, new_name):
        """Rename a slice; routes that used the old name follow along."""
        new_name = new_name.strip()
        if not (0 <= slice_index < len(self.slices)) or not new_name:
            return
        if any(audio_slice["name"] == new_name for audio_slice in self.slices):
            return
        old_name = self.slices[slice_index]["name"]
        self.slices[slice_index]["name"] = new_name
        for route in self.routes:
            if route.get("slice") == old_name:
                route["slice"] = new_name
        self.saveLayout()
        self.commitSlices()
        self.routesChanged.emit()

    @Slot(int, str)
    def setSliceColor(self, slice_index, color):
        if 0 <= slice_index < len(self.slices):
            self.slices[slice_index]["color"] = color
            self.commitSlices()

    @Slot(int)
    def removeSlice(self, slice_index):
        if 0 <= slice_index < len(self.slices):
            self.slices.pop(slice_index)
            self.commitSlices()

    @Slot()
    def commitSlices(self):
        """Save the slices (called when a drag ends or a field is edited)."""
        self.settings.set("slices", self.slices)
        self.request_save()
        self.slicesChanged.emit()

    # ================= Routes =================
    def get_routes(self):
        return self.routes

    routesList = Property("QVariantList", get_routes, notify=routesChanged)

    @Slot()
    def addRoute(self):
        """New route: first slice -> first live setting not already routed."""
        targets = [option["name"] for option in self.get_route_targets()]
        if not targets or not self.slices:
            return
        used_targets = {route["target"] for route in self.routes}
        free_targets = [name for name in targets if name not in used_targets] or targets
        self.routes.append({"slice": self.slices[0]["name"], "target": free_targets[0], "amount": 0.5,
                            "smoothing": 0.3, "mode": DEFAULT_ROUTE_MODE})
        self.router.reset()
        self.saveLayout()
        self.routesChanged.emit()

    @Slot(int, str)
    def setRouteMode(self, route_index, mode):
        """Switch a route between 'hits' (sudden rises) and 'level' (loudness)."""
        if 0 <= route_index < len(self.routes) and mode in routing.ROUTE_MODES:
            self.routes[route_index]["mode"] = mode
            self.router.reset()
            self.saveLayout()
            self.routesChanged.emit()


    def get_route_sources(self):
        """What a route can listen to: the wheel slices, then the beat grid (when the song has one)."""
        sources = [{"name": audio_slice["name"], "color": audio_slice["color"], "isBeat": False} for audio_slice in self.slices]
        sources += [{"name": name, "color": "#f2f2f2", "isBeat": True} for name in routing.BEAT_SOURCES]
        sources += [{"name": name, "color": stems.STEM_COLORS[name], "isBeat": False}
                    for name in self.stem_spectra.get(self.player.song_path, {})]
        return sources

    routeSources = Property("QVariantList", get_route_sources, notify=slicesChanged)

    @Slot(int)
    def cycleRouteCount(self, route_index):
        """Steps routes: how many values to cycle through. Hits routes: react to every hit, every 2nd, or every 4th."""
        if not (0 <= route_index < len(self.routes)):
            return
        route = self.routes[route_index]
        if route.get("mode") == "steps":
            choices, key, fallback = routing.STEP_CHOICES, "steps", 4
        else:
            choices, key, fallback = routing.EVERY_CHOICES, "every", 1
        current = route.get(key, fallback)
        route[key] = choices[(choices.index(current) + 1) % len(choices)] if current in choices else choices[0]
        self.router.reset()
        self.saveLayout()
        self.routesChanged.emit()

    def get_beat_info(self):
        """Tempo of the playing song's bake: {"bpm": 120.0} or {} when there's no bake or no steady beat."""
        baked = self.baked_spectra.get(self.player.song_path)
        grid = baked.beat_grid() if baked is not None else None
        return {"bpm": grid["bpm"]} if grid else {}

    beatInfo = Property("QVariantMap", get_beat_info, notify=audioChanged)

    # ================= Looks and the timeline =================
    looksChanged = Signal()

    def get_looks(self):
        return [{"name": look["name"], "count": len(look["values"])} for look in self.looks]

    def get_markers(self):
        return timeline.sorted_markers(self.timeline.get("markers", []))

    def get_timeline_enabled(self):
        return bool(self.timeline.get("enabled", True))

    def get_timeline_index(self):
        return self.timeline_index

    looksList = Property("QVariantList", get_looks, notify=looksChanged)
    timelineMarkers = Property("QVariantList", get_markers, notify=looksChanged)
    timelineEnabled = Property(bool, get_timeline_enabled, notify=looksChanged)
    timelineIndex = Property(int, get_timeline_index, notify=liveChanged)
    transitionNames = Property("QVariantList", lambda self: list(timeline.TRANSITIONS), constant=True)

    def save_looks(self):
        """Write looks and markers into the file and refresh the panels."""
        self.write_studio_block()
        self.looksChanged.emit()

    def current_look_values(self):
        """A look captures every live setting's slider value (Studio layers and the visualizer's own live settings)."""
        return {name: float(value) for name, value in self.base_values.items()
                if name in self.tunables_by_name and self.tunables_by_name[name].is_live}

    @Slot(str, result=str)
    def saveLook(self, name):
        """Save the current slider values as a look (same name = overwrite). Returns the name used."""
        if not self.studio_ready():
            return ""
        name = name.strip() or f"Look {len(self.looks) + 1}"
        values = self.current_look_values()
        for look in self.looks:
            if look["name"] == name:
                look["values"] = values
                break
        else:
            self.looks.append({"name": name, "values": values})
        self.save_looks()
        return name

    @Slot(str)
    def applyLook(self, name):
        """Load a look's values onto the sliders (the timeline still takes over during playback if it's on)."""
        for look in self.looks:
            if look["name"] == name:
                for setting_name, value in look["values"].items():
                    tunable = self.tunables_by_name.get(setting_name)
                    if tunable is not None and tunable.is_live:
                        self.base_values[setting_name] = int(round(value)) if tunable.is_integer else value
                self.write_studio_block()
                self.slotsChanged.emit()
                self.studioChanged.emit()
                self.studioValuesReplaced.emit()

    @Slot(str)
    def deleteLook(self, name):
        """Remove a look; markers that used it are removed too."""
        self.looks = [look for look in self.looks if look["name"] != name]
        self.timeline["markers"] = [marker for marker in self.timeline.get("markers", []) if marker.get("look") != name]
        self.save_looks()

    @Slot(float, str)
    def addMarker(self, seconds, look_name):
        """Add a marker: at this song moment, switch to this look (snapped to the nearest beat when there's a grid)."""
        if not self.studio_ready() or not self.looks:
            return
        baked = self.baked_spectra.get(self.player.song_path)
        if baked is not None:
            seconds = baked.snap_to_beat(seconds)
        look_name = look_name if any(look["name"] == look_name for look in self.looks) else self.looks[-1]["name"]
        self.timeline.setdefault("markers", []).append({"time": round(max(0.0, seconds), 3), "look": look_name,
                                                         "transition": "fade", "length": timeline.DEFAULT_TRANSITION_LENGTH})
        self.save_looks()

    def marker_at(self, marker_index):
        """The marker at this position of the time-ordered list, or None."""
        ordered = self.get_markers()
        return ordered[marker_index] if 0 <= marker_index < len(ordered) else None

    @Slot(int, str)
    def setMarkerLook(self, marker_index, look_name):
        marker = self.marker_at(marker_index)
        if marker is not None:
            marker["look"] = look_name
            self.save_looks()

    @Slot(int)
    def cycleMarkerTransition(self, marker_index):
        """Cut -> fade -> flash -> cut."""
        marker = self.marker_at(marker_index)
        if marker is not None:
            names = timeline.TRANSITIONS
            marker["transition"] = names[(names.index(marker.get("transition", "fade")) + 1) % len(names)]
            self.save_looks()

    @Slot(int, float)
    def setMarkerLength(self, marker_index, seconds):
        marker = self.marker_at(marker_index)
        if marker is not None:
            marker["length"] = round(max(0.05, min(8.0, seconds)), 3)
            self.save_looks()

    @Slot(int, float)
    def moveMarker(self, marker_index, seconds):
        """Drag a marker to a new moment (snapped to the beat grid when there is one)."""
        marker = self.marker_at(marker_index)
        if marker is not None:
            baked = self.baked_spectra.get(self.player.song_path)
            marker["time"] = round(max(0.0, baked.snap_to_beat(seconds) if baked is not None else seconds), 3)
            self.save_looks()

    @Slot(int)
    def removeMarker(self, marker_index):
        marker = self.marker_at(marker_index)
        if marker is not None:
            self.timeline["markers"].remove(marker)
            self.save_looks()

    @Slot(bool)
    def setTimelineEnabled(self, enabled):
        self.timeline["enabled"] = bool(enabled)
        self.save_looks()

    @Slot(result=int)
    def addDropMarkers(self):
        """Find the drops in the playing song and put a flash marker on each one. Returns how many were added."""
        baked = self.baked_spectra.get(self.player.song_path)
        if baked is None or not self.studio_ready():
            return 0
        if not self.looks:
            self.saveLook("Drop")
        drop_look = next((look["name"] for look in self.looks if look["name"].lower() == "drop"), self.looks[-1]["name"])
        existing_times = [marker["time"] for marker in self.timeline.get("markers", [])]
        added = 0
        for drop_time in baked.find_drops():
            if all(abs(drop_time - existing) > 0.5 for existing in existing_times):
                self.timeline.setdefault("markers", []).append({"time": drop_time, "look": drop_look, "transition": "flash", "length": 0.6})
                added += 1
        self.save_looks()
        return added

    def get_route_levels(self):
        return self.router.route_levels

    routeLevels = Property("QVariantList", get_route_levels, notify=liveChanged)

    # ================= Sync offset =================
    def get_sync_offset(self):
        return self.sync_offset_milliseconds

    syncOffset = Property(float, get_sync_offset, notify=audioChanged)

    @Slot(float)
    def setSyncOffset(self, milliseconds):
        """Nudge the visuals earlier (+) or later (-) than the sound, to match your speakers."""
        self.sync_offset_milliseconds = round(max(-250.0, min(250.0, milliseconds)))
        self.settings.set("syncOffsetMs", self.sync_offset_milliseconds)
        self.request_save()

    @Slot(int, str)
    def setRouteSlice(self, route_index, slice_name):
        if 0 <= route_index < len(self.routes):
            self.routes[route_index]["slice"] = slice_name
            self.saveLayout()
            self.routesChanged.emit()

    @Slot(int, str)
    def setRouteTarget(self, route_index, target):
        if 0 <= route_index < len(self.routes):
            self.routes[route_index]["target"] = target
            self.saveLayout()
            self.routesChanged.emit()

    @Slot(int, float)
    def setRouteAmount(self, route_index, amount):
        """No change signal here, so the slider being dragged isn't rebuilt mid-drag."""
        if 0 <= route_index < len(self.routes):
            self.routes[route_index]["amount"] = round(amount, 3)
            self.saveLayout()

    @Slot(int, float)
    def setRouteSmoothing(self, route_index, smoothing):
        if 0 <= route_index < len(self.routes):
            self.routes[route_index]["smoothing"] = round(smoothing, 3)
            self.saveLayout()

    @Slot(int)
    def removeRoute(self, route_index):
        if 0 <= route_index < len(self.routes):
            self.routes.pop(route_index)
            self.router.reset()
            self.saveLayout()
            self.routesChanged.emit()


    # ================= Studio (shapes and effects written into the .py) =================
    motionChanged = Signal()       # every frame: motion clock, element values, spectrum for bars
    studioChanged = Signal()       # elements added, removed, reordered, renamed, shown/hidden
    editorFileChanged = Signal()   # the Studio rewrote the file that's open in the code sidebar

    def get_motion_seconds(self):
        return self.motion_seconds

    def get_element_values(self):
        return self.element_values

    def get_studio_spectrum(self):
        return self.studio_spectrum

    def get_studio_elements(self):
        """Elements in drawing order, each with its settings grouped for the properties panel."""
        listed = []
        for element in self.studio_elements:
            settings = []
            for spec in studio_elements.settings_for(element["type"]):
                suffix, label, _default, minimum, maximum, is_integer, group = spec
                name = f"{element['id']}_{suffix}"
                minimum, maximum = self.range_overrides.get(name, (minimum, maximum))
                settings.append({"name": name, "suffix": suffix, "label": label, "minimum": minimum, "maximum": maximum,
                                 "isInteger": is_integer, "group": group,
                                 "value": self.base_values.get(name, studio_elements.default_for(element["type"], spec))})
            listed.append({**element, "typeLabel": studio_elements.ELEMENT_TYPES[element["type"]], "settings": settings})
        return listed

    def get_visualizer_effect_settings(self):
        """The effect sliders for the visualizer's own picture."""
        return [{"name": studio_elements.VISUALIZER_PREFIX + suffix, "suffix": suffix, "label": label, "minimum": minimum,
                 "maximum": maximum, "isInteger": is_integer, "group": group,
                 "value": self.base_values.get(studio_elements.VISUALIZER_PREFIX + suffix, default)}
                for suffix, label, default, minimum, maximum, is_integer, group in studio_elements.VISUALIZER_SETTINGS]

    def get_stage_settings(self):
        """The whole-picture effect sliders (camera shake, zoom punch, flash)."""
        return [{"name": studio_elements.STAGE_PREFIX + suffix, "suffix": suffix, "label": label, "minimum": minimum,
                 "maximum": maximum, "isInteger": is_integer, "group": group,
                 "value": self.base_values.get(studio_elements.STAGE_PREFIX + suffix, default)}
                for suffix, label, default, minimum, maximum, is_integer, group in studio_elements.STAGE_SETTINGS]

    def is_studio_name(self, name):
        """True for settings the Studio owns: the visualizer layer, the stage, and every element."""
        if name.startswith(studio_elements.VISUALIZER_PREFIX) or name.startswith(studio_elements.STAGE_PREFIX):
            return True
        return any(name.startswith(element["id"] + "_") for element in self.studio_elements)

    def get_element_types(self):
        return [{"type": element_type, "label": label} for element_type, label in studio_elements.ELEMENT_TYPES.items()]

    motionSeconds = Property(float, get_motion_seconds, notify=motionChanged)
    elementValues = Property("QVariantMap", get_element_values, notify=motionChanged)
    studioSpectrum = Property("QVariantList", get_studio_spectrum, notify=motionChanged)
    studioElements = Property("QVariantList", get_studio_elements, notify=studioChanged)
    visualizerEffectSettings = Property("QVariantList", get_visualizer_effect_settings, notify=studioChanged)
    elementTypes = Property("QVariantList", get_element_types, constant=True)

    def studio_ready(self):
        """Studio edits need an open visualizer whose code parses."""
        return bool(self.visualizer_path) and self.scan_result is not None and not self.scan_result.error.startswith("Syntax error")

    @Slot(str, result=str)
    def addElement(self, element_type):
        """Add a new shape on top of the others. Returns its id (like RING_1)."""
        if element_type not in studio_elements.ELEMENT_TYPES or not self.studio_ready():
            return ""
        element_id = studio_elements.new_element_id(element_type, self.studio_elements)
        same_type_count = sum(1 for element in self.studio_elements if element["type"] == element_type)
        element = {**studio_elements.NON_NUMERIC_FIELDS, "id": element_id, "type": element_type, "visible": True,
                   "name": f"{studio_elements.ELEMENT_TYPES[element_type]} {same_type_count + 1}"}
        self.studio_elements.append(element)
        for name, value in studio_elements.default_values(element).items():
            self.base_values[name] = value
        if element_type == "gradient":
            # A new gradient covers the whole canvas, whatever its shape
            self.base_values[f"{element_id}_SIZE"] = float(self.get_canvas_width())
            self.base_values[f"{element_id}_HEIGHT"] = float(self.get_canvas_height())
        self.write_studio_block()
        return element_id

    @Slot(str)
    def removeElement(self, element_id):
        """Delete an element and its settings (and any routes that pointed at them)."""
        self.studio_elements = [element for element in self.studio_elements if element["id"] != element_id]
        prefix = element_id + "_"
        for name in [name for name in self.base_values if name.startswith(prefix)]:
            del self.base_values[name]
        self.routes = [route for route in self.routes if not route.get("target", "").startswith(prefix)]
        self.slot_names = [("" if name.startswith(prefix) else name) for name in self.slot_names]
        self.write_studio_block()
        self.routesChanged.emit()
        self.slotsChanged.emit()

    @Slot(str, int)
    def moveElement(self, element_id, offset):
        """Move an element up (+1, drawn later = on top) or down (-1) in the stack."""
        positions = [element["id"] for element in self.studio_elements]
        if element_id not in positions:
            return
        old_position = positions.index(element_id)
        new_position = max(0, min(len(positions) - 1, old_position + offset))
        if new_position != old_position:
            self.studio_elements.insert(new_position, self.studio_elements.pop(old_position))
            self.write_studio_block()

    @Slot(str, bool)
    def setElementVisible(self, element_id, visible):
        for element in self.studio_elements:
            if element["id"] == element_id:
                element["visible"] = bool(visible)
        self.write_studio_block()

    @Slot(str, str)
    def renameElement(self, element_id, new_name):
        for element in self.studio_elements:
            if element["id"] == element_id and new_name.strip():
                element["name"] = new_name.strip()
        self.write_studio_block()

    @Slot(str, float)
    def setStudioValue(self, name, value):
        """A Studio slider moved: change it right away. The file is written when the slider is let go (commitStudio)."""
        tunable = self.tunables_by_name.get(name)
        is_integer = tunable.is_integer if tunable else False
        self.base_values[name] = int(round(value)) if is_integer else float(value)

    @Slot()
    def commitStudio(self):
        """Write Studio values into the .py now (called when a slider is released or a color is picked)."""
        self.write_studio_block()

    @Slot(str, result="QVariantList")
    def settingsForLayer(self, layer_id):
        """Slider specs for one layer ('VISUALIZER' = the visualizer's own effects). Fixed per layer, so the panel isn't rebuilt mid-drag."""
        if layer_id == "VISUALIZER":
            return self.get_visualizer_effect_settings()
        if layer_id == "STAGE":
            return self.get_stage_settings()
        for element in self.get_studio_elements():
            if element["id"] == layer_id:
                return element["settings"]
        return []

    @Slot(str, result=float)
    def baseValueOf(self, name):
        """A setting's own value (before music), for placing a slider's handle."""
        return float(self.base_values.get(name, 0.0))


    # ---- Text, font, image, mask, canvas (the Studio's non-number settings) ----
    def update_element_field(self, element_id, field, value):
        """Change one non-number field of an element and write the file."""
        for element in self.studio_elements:
            if element["id"] == element_id:
                element[field] = value
        self.write_studio_block()

    @Slot(str, str)
    def setElementText(self, element_id, text):
        self.update_element_field(element_id, "text", text)

    @Slot(str, str)
    def setElementFont(self, element_id, font_family):
        self.update_element_field(element_id, "font", font_family)

    @Slot(str, str)
    def setElementSource(self, element_id, location):
        """Pick the picture for an image element (stored as a full path)."""
        self.update_element_field(element_id, "source", str(Path(local_path(location)).resolve()) if location else "")

    @Slot(str, str)
    def setElementMask(self, element_id, mask_id):
        """Show this element only inside another element's shape ('' = no mask)."""
        if mask_id == element_id:
            return
        self.update_element_field(element_id, "mask", mask_id)

    def get_canvas_aspect(self):
        return self.studio_canvas.get("aspect", "16:9")

    def get_canvas_width(self):
        return studio_elements.CANVAS_SIZES[self.get_canvas_aspect()][0]

    def get_canvas_height(self):
        return studio_elements.CANVAS_SIZES[self.get_canvas_aspect()][1]

    def get_canvas_fit(self):
        return self.studio_canvas.get("fit", "fill")

    canvasAspect = Property(str, get_canvas_aspect, notify=studioChanged)
    canvasWidth = Property(int, get_canvas_width, notify=studioChanged)
    canvasHeight = Property(int, get_canvas_height, notify=studioChanged)
    canvasFit = Property(str, get_canvas_fit, notify=studioChanged)
    canvasAspects = Property("QVariantList", lambda self: list(studio_elements.CANVAS_SIZES), constant=True)
    blendModes = Property("QVariantList", lambda self: studio_elements.BLEND_MODES, constant=True)

    @Slot(str)
    def setCanvasAspect(self, aspect):
        """Switch the canvas between 16:9, 9:16 (vertical), and 1:1 (square)."""
        if aspect in studio_elements.CANVAS_SIZES and self.studio_ready():
            self.studio_canvas["aspect"] = aspect
            self.write_studio_block()

    @Slot(str)
    def setCanvasFit(self, fit):
        """How the visualizer's picture sits on a different-shaped canvas: "fit" (all visible) or "fill" (covers it)."""
        if fit in ("fit", "fill") and self.studio_ready():
            self.studio_canvas["fit"] = fit
            self.write_studio_block()

    @Slot()
    def write_studio_block(self):
        """Write every element and value into the .py's Studio block, then re-read the file (no restart needed)."""
        self.studio_write_timer.stop()
        if not self.studio_ready():
            return
        path = Path(self.visualizer_path)
        try:
            source_text = path.read_text(encoding="utf-8")
            studio_values = {name: value for name, value in self.base_values.items() if self.is_studio_name(name)}
            new_text = studio_elements.write_block(source_text, self.studio_elements, studio_values, self.studio_canvas, self.looks, self.timeline)
            if new_text != source_text:
                path.write_text(new_text, encoding="utf-8")
        except (OSError, SyntaxError, UnicodeDecodeError) as write_problem:
            self.set_status(f"Could not write the Studio block: {write_problem}", is_error=True)
            return
        self.refresh_scan()
        self.record_studio_history()

    def refresh_scan(self):
        """Re-read the file after a Studio write, keeping every current value. The visualizer keeps running."""
        new_scan = scanner.scan_file(self.visualizer_path)
        if new_scan.error.startswith("Syntax error"):
            return
        self.scan_result = new_scan
        self.tunables_by_name = {tunable.name: tunable for tunable in new_scan.tunables}
        for name, tunable in self.tunables_by_name.items():
            self.base_values.setdefault(name, tunable.default)
        self.base_values = {name: value for name, value in self.base_values.items() if name in self.tunables_by_name}
        self.studio_elements = list(new_scan.studio_elements)
        self.studio_canvas = dict(new_scan.studio_canvas or studio_elements.DEFAULT_CANVAS)
        self.looks = list(new_scan.studio_looks)
        self.timeline = dict(new_scan.studio_timeline or {"enabled": True, "markers": []})
        self.saveLayout()
        self.visualizerChanged.emit()
        self.studioChanged.emit()
        if self.editor_path == self.visualizer_path:
            self.editorFileChanged.emit()




    # ================= GPU visualizers (drawn by a shader on the stage) =================
    shaderChanged = Signal()

    def start_shader_visualizer(self):
        """Compile the file's PRISMATIC_SHADER and hand it to the stage (no separate process needed)."""
        setting_names = [tunable.name for tunable in self.scan_result.tunables if not tunable.is_studio]
        self.shader_settings = shader_visualizer.settings_used_by(self.scan_result.shader_code, setting_names)
        compiled_path, problem = shader_visualizer.compile_shader(
            self.scan_result.shader_code, self.shader_settings, data_folder() / "shaders", self.scan_result.shader_line)
        if problem:
            self.shader_path = ""
            self.error_text = problem
            self.set_status("The GPU code has an error. Details below.", is_error=True)
        else:
            self.shader_path = compiled_path
            self.error_text = ""
            self.set_status("Running on the GPU")
        self.update_shader_inputs(self.base_values, None, 0.0)
        self.shaderChanged.emit()

    def update_shader_inputs(self, final_values, baked, song_seconds):
        """The shader's settings (with music routes applied) and the song's spectrum, for this frame."""
        parameters = [0.0] * shader_visualizer.SETTING_SLOTS
        for index, name in enumerate(self.shader_settings):
            parameters[index] = float(final_values.get(name, self.base_values.get(name, 0.0)))
        self.shader_parameters = parameters
        if baked is not None and self.player.song_path and self.scan_result.uses_spectrum:
            slice_ranges = [(audio_slice["low"], audio_slice["high"]) for audio_slice in self.slices]
            self.shader_spectrum = [float(level) for level in baked.spectrum_feed(song_seconds, slice_ranges)]
        else:
            self.shader_spectrum = [0.0] * shader_visualizer.SPECTRUM_BANDS
        self.frames_this_second += 1

    def get_shader_source(self):
        return QUrl.fromLocalFile(self.shader_path).toString() if self.shader_path else ""

    def get_shader_parameters(self):
        return self.shader_parameters

    def get_shader_spectrum(self):
        return self.shader_spectrum

    shaderSource = Property(str, get_shader_source, notify=shaderChanged)
    shaderParameters = Property("QVariantList", get_shader_parameters, notify=motionChanged)
    shaderSpectrum = Property("QVariantList", get_shader_spectrum, notify=motionChanged)

    # ================= Undo / redo (Studio) =================
    historyChanged = Signal()
    studioValuesReplaced = Signal()   # undo, redo, or a loaded look changed many values at once
    HISTORY_LIMIT = 100

    def studio_snapshot(self):
        """Everything the Studio owns: layers, their values, canvas, looks, and the timeline."""
        return copy.deepcopy({
            "elements": self.studio_elements,
            "values": {name: value for name, value in self.base_values.items() if self.is_studio_name(name)},
            "canvas": self.studio_canvas,
            "looks": self.looks,
            "timeline": self.timeline,
        })

    def reset_studio_history(self):
        """Start a fresh history (a new file was opened)."""
        self.undo_stack, self.redo_stack = [], []
        self.history_current = self.studio_snapshot() if self.scan_result is not None else None
        self.historyChanged.emit()

    def record_studio_history(self):
        """After a write: if the Studio changed, the previous state becomes one undo step."""
        snapshot = self.studio_snapshot()
        if self.restoring_history or self.history_current is None:
            self.history_current = snapshot
            return
        if snapshot != self.history_current:
            self.undo_stack.append(self.history_current)
            del self.undo_stack[:-self.HISTORY_LIMIT]
            self.redo_stack.clear()
            self.history_current = snapshot
            self.historyChanged.emit()

    def restore_studio_snapshot(self, snapshot):
        """Put the Studio back to a saved state and write it into the file."""
        self.restoring_history = True
        try:
            self.studio_elements = copy.deepcopy(snapshot["elements"])
            self.studio_canvas = copy.deepcopy(snapshot["canvas"])
            self.looks = copy.deepcopy(snapshot["looks"])
            self.timeline = copy.deepcopy(snapshot["timeline"])
            for name in [name for name in self.base_values if self.is_studio_name(name) and name not in snapshot["values"]]:
                self.base_values.pop(name)
            self.base_values.update(snapshot["values"])
            self.write_studio_block()
        finally:
            self.restoring_history = False
        self.history_current = self.studio_snapshot()
        self.slotsChanged.emit()
        self.looksChanged.emit()
        self.historyChanged.emit()
        self.studioValuesReplaced.emit()

    @Slot()
    def undoStudio(self):
        """Step back one Studio change (Ctrl+Z)."""
        if self.undo_stack and self.studio_ready():
            self.redo_stack.append(self.history_current)
            self.restore_studio_snapshot(self.undo_stack.pop())

    @Slot()
    def redoStudio(self):
        """Step forward again (Ctrl+Shift+Z)."""
        if self.redo_stack and self.studio_ready():
            self.undo_stack.append(self.history_current)
            self.restore_studio_snapshot(self.redo_stack.pop())

    canUndo = Property(bool, lambda self: bool(self.undo_stack), notify=historyChanged)
    canRedo = Property(bool, lambda self: bool(self.redo_stack), notify=historyChanged)

    # ================= MP4 export =================
    exportChanged = Signal()

    def get_exporting(self):
        return self.exporter.is_running

    def get_export_progress(self):
        return self.exporter.progress

    def get_export_message(self):
        return self.exporter.message

    exporting = Property(bool, get_exporting, notify=exportChanged)
    exportProgress = Property(float, get_export_progress, notify=exportChanged)
    exportMessage = Property(str, get_export_message, notify=exportChanged)

    @Slot(QObject)
    def attachExportStage(self, stage_item):
        """QML hands over the full-size, hidden stage that export renders."""
        self.export_stage = stage_item
        stage_item.destroyed.connect(lambda _object=None: setattr(self, "export_stage", None))

    @Slot(str, int, int, int, float, result=str)
    def startExport(self, location, width, height, frames_per_second, duration_seconds):
        """Start an MP4 export. Returns an error message, or '' when it started."""
        path = local_path(location)
        if not path.lower().endswith(".mp4"):
            path += ".mp4"
        error = self.exporter.start(path, self.export_stage, width, height, frames_per_second, duration_seconds)
        self.exporter.message = error or self.exporter.message
        self.exportChanged.emit()
        return error

    @Slot()
    def cancelExport(self):
        self.exporter.cancel()

    # ================= Theme =================
    def get_theme(self):
        return self.settings.get("theme")

    def get_default_theme(self):
        return DEFAULT_THEME

    theme = Property("QVariantMap", get_theme, notify=themeChanged)
    defaultTheme = Property("QVariantMap", get_default_theme, constant=True)

    @Slot(str)
    def saveTheme(self, theme_json):
        """The Save button: store the edited theme on disk right away."""
        self.settings.set("theme", {**DEFAULT_THEME, **json.loads(theme_json)})
        self.settings.save()
        self.themeChanged.emit()

    # ================= Code sidebar =================
    editorChanged = Signal()
    syntaxColorsChanged = Signal()

    def get_editor_path(self):
        return self.editor_path

    def get_editor_name(self):
        return Path(self.get_editor_path()).name if self.get_editor_path() else "untitled.py"

    def get_syntax_colors(self):
        return self.settings.get("syntaxColors")

    def get_default_syntax_colors(self):
        return DEFAULT_SYNTAX_COLORS

    def get_syntax_color_labels(self):
        return [{"key": key, "label": label} for key, label in SYNTAX_COLOR_LABELS.items()]

    editorPath = Property(str, get_editor_path, notify=editorChanged)
    editorName = Property(str, get_editor_name, notify=editorChanged)
    syntaxColors = Property("QVariantMap", get_syntax_colors, notify=syntaxColorsChanged)
    defaultSyntaxColors = Property("QVariantMap", get_default_syntax_colors, constant=True)
    syntaxColorLabels = Property("QVariantList", get_syntax_color_labels, constant=True)

    @Slot(QObject)
    def attachCodeEditor(self, quick_text_document):
        """QML hands over the editor's text document so the highlighter can color it."""
        self.highlighter = PythonHighlighter(quick_text_document.textDocument(), self.settings.get("syntaxColors"))

    @Slot(str, result=str)
    def loadEditorFile(self, location):
        """Read a .py file for the editor. Returns its text ('' and an error status if it can't be read)."""
        path = str(Path(local_path(location)).resolve())
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as read_problem:
            self.editor_message = f"Could not open: {read_problem}"
            self.editorChanged.emit()
            return ""
        self.editor_path = path
        self.editor_message = ""
        self.editorChanged.emit()
        return text

    @Slot(result=str)
    def newEditorFile(self):
        """Start an unsaved new visualizer from the template."""
        self.editor_path = ""
        self.editor_message = "New file: use Save As to name it"
        self.editorChanged.emit()
        return NEW_VISUALIZER_TEMPLATE

    @Slot(result=str)
    def newGpuEditorFile(self):
        """Start an unsaved new GPU (shader) visualizer from its template."""
        self.editor_path = ""
        self.editor_message = "New GPU file: use Save As to name it"
        self.editorChanged.emit()
        return NEW_GPU_VISUALIZER_TEMPLATE

    @Slot(str, result=bool)
    def saveEditorFile(self, text):
        """Save the editor text to its file. Returns False when it needs Save As first."""
        if not self.get_editor_path():
            return False
        try:
            Path(self.editor_path).write_text(text, encoding="utf-8")
            self.editor_message = "Saved"
        except OSError as write_problem:
            self.editor_message = f"Could not save: {write_problem}"
            self.editorChanged.emit()
            return False
        self.editorChanged.emit()
        # The running visualizer is this file: re-scan and restart it with the new code
        if self.editor_path == self.visualizer_path:
            self.openVisualizer(self.editor_path)
        return True

    @Slot(str, str, result=bool)
    def saveEditorFileAs(self, location, text):
        """Save to a new path chosen in the file browser."""
        path = str(Path(local_path(location)).resolve())
        if not path.endswith(".py"):
            path += ".py"
        self.editor_path = path
        return self.saveEditorFile(text)

    @Slot(str, result=bool)
    def saveAndRunEditorFile(self, text):
        """Save, then run this file in the stage (even if a different visualizer was running)."""
        if not self.saveEditorFile(text):
            return False
        if self.editor_path != self.visualizer_path:
            self.openVisualizer(self.editor_path)
        return True

    def get_editor_message(self):
        return self.editor_message

    editorMessage = Property(str, get_editor_message, notify=editorChanged)

    @Slot(str)
    def previewSyntaxColors(self, colors_json):
        """Recolor the editor right away while the user edits colors (not saved yet)."""
        if self.highlighter is not None:
            self.highlighter.set_colors(json.loads(colors_json))

    @Slot(str)
    def saveSyntaxColors(self, colors_json):
        """The colors panel's Save button."""
        self.settings.set("syntaxColors", {**DEFAULT_SYNTAX_COLORS, **json.loads(colors_json)})
        self.settings.save()
        self.syntaxColorsChanged.emit()
