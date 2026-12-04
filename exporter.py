"""MP4 export: renders the whole stage (visualizer + Studio elements + effects) frame by frame, exactly on time.

How one frame is made:
1. Work out the song moment for this frame (frame number / frames per second).
2. Compute every routed value for that moment (same routing as live playback).
3. Ask the visualizer process (started in export mode) to draw that exact moment, and wait for it.
4. Render the stage at full size on the GPU and hand the pixels to ffmpeg.
Nothing is ever skipped, so a slow computer just exports slower; the video stays perfectly in sync.
ffmpeg then adds the song (original audio, without the EQ) and writes an H.264 MP4.
"""

import math
import queue
import subprocess
import threading
import time

from PySide6.QtCore import QObject, QSize, QTimer, Signal
from PySide6.QtGui import QImage

try:
    import imageio_ffmpeg
except ImportError:  # handled when export starts
    imageio_ffmpeg = None


class MovieExporter(QObject):
    """Drives one export at a time, step by step on Qt's event loop so the window stays responsive."""

    progressChanged = Signal()
    finished = Signal(str)   # final message ('' = success)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.is_running = False
        self.progress = 0.0
        self.message = ""
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(1)
        self.poll_timer.timeout.connect(self.poll_for_visualizer_frame)
        self.encoder = None
        self.frame_queue = None
        self.writer_thread = None
        self.pending_grab = None

    # ---------- Starting ----------
    def start(self, output_path, stage_item, width, height, frames_per_second, duration_seconds):
        """Begin exporting. Returns an error message, or '' when started."""
        if self.is_running:
            return "An export is already running."
        if imageio_ffmpeg is None:
            return "Export needs the imageio-ffmpeg package (run: uv sync)."
        if stage_item is None:
            return "The export stage isn't ready yet. Try again."
        if not self.bridge.visualizer_path or self.bridge.scan_result is None or self.bridge.scan_result.error:
            return "Open a working visualizer first."
        self.output_path = output_path
        self.stage_item = stage_item
        self.width, self.height = int(width), int(height)
        self.frames_per_second = int(frames_per_second)
        self.total_frames = max(1, int(math.ceil(duration_seconds * self.frames_per_second)))
        self.frame_index = 0
        self.song_path = self.bridge.player.song_path
        self.baked = self.bridge.baked_spectra.get(self.song_path)

        # Freeze live playback while exporting
        self.bridge.frame_timer.stop()
        self.bridge.player.pause()
        self.bridge.router.reset()
        self.bridge.start_visualizer(export_mode=True)
        self.expected_counter = 0   # the visualizer draws frame 0 on its own as soon as it starts

        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                   "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{self.width}x{self.height}",
                   "-r", str(self.frames_per_second), "-i", "-"]
        if self.song_path:
            command += ["-i", self.song_path, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "320k", "-shortest"]
        command += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", output_path]
        try:
            self.encoder = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as start_problem:
            self.restore_live()
            return f"Could not start ffmpeg: {start_problem}"

        # A separate thread feeds ffmpeg so the window never waits on the encoder
        self.frame_queue = queue.Queue(maxsize=8)
        self.writer_thread = threading.Thread(target=self.write_frames, daemon=True)
        self.writer_thread.start()

        self.is_running = True
        self.progress = 0.0
        self.message = f"Exporting {self.total_frames} frames…"
        self.progressChanged.emit()
        self.poll_timer.start()
        return ""

    def write_frames(self):
        """Background thread: pass frames to ffmpeg in order; None means 'done'."""
        while True:
            frame_bytes = self.frame_queue.get()
            if frame_bytes is None:
                break
            try:
                self.encoder.stdin.write(frame_bytes)
            except (BrokenPipeError, OSError, ValueError):
                break

    # ---------- The frame loop ----------
    def values_for_moment(self, song_seconds):
        """Routed values and the spectrum for one exact moment of the song."""
        bridge = self.bridge
        bridge.timeline_seconds = song_seconds
        bridge.slice_signals = bridge.compute_slice_signals(self.baked, song_seconds) if self.baked is not None else {}
        final_values = bridge.compute_final_values()
        spectrum = None
        if bridge.scan_result.uses_spectrum and self.baked is not None:
            spectrum = self.baked.spectrum_feed(song_seconds, [(audio_slice["low"], audio_slice["high"]) for audio_slice in bridge.slices])
        return final_values, spectrum

    def poll_for_visualizer_frame(self):
        """Wait until the visualizer has drawn the frame we asked for."""
        bridge = self.bridge
        if bridge.scan_result.adapter == "shader":
            # GPU visualizers draw on the stage itself: nothing to wait for
            if not bridge.shader_path:
                self.fail("The GPU code has an error, so there's nothing to export.\n" + bridge.error_text)
                return
            self.poll_timer.stop()
            self.render_stage()
            return
        if bridge.process is None or bridge.process.poll() is not None:
            details = "\n".join(bridge.stderr_lines)[-600:]
            self.fail("The visualizer stopped during export." + (f"\n{details}" if details else ""))
            return
        counter_before = bridge.last_frame_counter
        bridge.read_frame()
        if bridge.last_frame_counter == counter_before or bridge.last_frame_counter <= self.expected_counter:
            return
        self.expected_counter = bridge.last_frame_counter
        self.poll_timer.stop()
        self.render_stage()

    def render_stage(self):
        """Put this frame's Studio values on the stage, then render it at full size."""
        bridge = self.bridge
        song_seconds = self.frame_index / self.frames_per_second
        final_values, _spectrum = self.values_for_moment(song_seconds)
        bridge.live_values = final_values
        bridge.element_values = {name: value for name, value in final_values.items() if bridge.is_studio_name(name)}
        bridge.studio_spectrum = bridge.compute_studio_spectrum(self.baked, song_seconds) if self.baked is not None else []
        if bridge.shader_path:
            bridge.update_shader_inputs(final_values, self.baked, song_seconds)
        bridge.motion_seconds = song_seconds * bridge.speed
        bridge.motionChanged.emit()
        self.pending_grab = self.stage_item.grabToImage(QSize(self.width, self.height))
        self.pending_grab.ready.connect(self.on_stage_rendered)

    def on_stage_rendered(self):
        """The stage picture is ready: send it to ffmpeg and ask for the next frame."""
        if not self.is_running:
            return
        image = self.pending_grab.image().convertToFormat(QImage.Format.Format_RGBA8888)
        if image.width() != self.width or image.height() != self.height:
            image = image.scaled(self.width, self.height)
        self.pending_grab = None
        self.frame_queue.put(bytes(image.constBits())[: self.width * self.height * 4])
        self.frame_index += 1
        self.progress = self.frame_index / self.total_frames
        self.message = f"Exporting… frame {self.frame_index} of {self.total_frames}"
        self.progressChanged.emit()
        if self.frame_index >= self.total_frames:
            self.complete()
            return

        # Ask the visualizer for the next exact moment, with that moment's routed values
        next_seconds = self.frame_index / self.frames_per_second
        final_values, spectrum = self.values_for_moment(next_seconds)
        message = {"step_time": next_seconds * self.bridge.speed,
                   "values": {name: value for name, value in final_values.items() if name in self.bridge.child_live_names}}
        if spectrum is not None:
            message["spectrum"] = spectrum
        self.bridge.send_message(message)
        self.poll_timer.start()

    # ---------- Finishing ----------
    def complete(self):
        """All frames rendered: let ffmpeg finish the file."""
        self.frame_queue.put(None)
        self.writer_thread.join(timeout=60)
        try:
            self.encoder.stdin.close()
        except OSError:
            pass
        return_code = self.encoder.wait(timeout=300)
        error_text = self.encoder.stderr.read().decode(errors="replace").strip()
        self.encoder = None
        self.is_running = False
        self.restore_live()
        if return_code == 0:
            self.message = f"Saved {self.output_path}"
            self.finished.emit("")
        else:
            self.message = f"ffmpeg failed: {error_text[-400:]}"
            self.finished.emit(self.message)
        self.progressChanged.emit()

    def cancel(self):
        """Stop the export and delete nothing: the partial file is left as-is (ffmpeg is stopped)."""
        if not self.is_running:
            return
        self.fail("Export cancelled.")

    def fail(self, reason):
        """Stop everything and report why."""
        self.poll_timer.stop()
        self.is_running = False
        if self.frame_queue is not None:
            self.frame_queue.put(None)
        if self.encoder is not None:
            try:
                self.encoder.stdin.close()
            except OSError:
                pass
            self.encoder.kill()
            self.encoder = None
        self.restore_live()
        self.message = reason
        self.finished.emit(reason)
        self.progressChanged.emit()

    def restore_live(self):
        """Go back to normal live playback."""
        self.bridge.router.reset()
        self.bridge.start_visualizer()
        self.bridge.last_tick_time = time.perf_counter()
        self.bridge.frame_timer.start()
