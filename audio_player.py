"""Plays one song through the speakers with a 5-band EQ, volume, and left/right balance.

Qt's ready-made media player has no equalizer, so Prizmathic decodes the song itself and
feeds the processed sound to the speakers piece by piece (Qt asks for the next piece
whenever it needs more). If no audio device exists, a silent clock keeps time instead.
"""

import math
from pathlib import Path

import numpy as np
import soundfile
from scipy.signal import resample_poly, sosfilt
from PySide6.QtCore import QElapsedTimer, QIODevice, QObject, Signal
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices

# (label, center frequency in Hz, filter type)
EQ_BANDS = [
    ("Low", 80, "low_shelf"),
    ("Low-mid", 250, "peak"),
    ("Mid", 1000, "peak"),
    ("High-mid", 4000, "peak"),
    ("High", 10000, "high_shelf"),
]
EQ_LIMIT_DECIBELS = 12.0


def biquad_section(filter_type, frequency, gain_decibels, sample_rate, quality=1.0):
    """One EQ filter as a second-order section (standard Audio EQ Cookbook formulas)."""
    amplitude = 10 ** (gain_decibels / 40)
    angular_frequency = 2 * math.pi * min(frequency, sample_rate * 0.45) / sample_rate
    cosine, sine = math.cos(angular_frequency), math.sin(angular_frequency)
    if filter_type == "peak":
        alpha = sine / (2 * quality)
        numerator = [1 + alpha * amplitude, -2 * cosine, 1 - alpha * amplitude]
        denominator = [1 + alpha / amplitude, -2 * cosine, 1 - alpha / amplitude]
    else:
        alpha = sine / 2 * math.sqrt(2)  # shelf slope of 1
        root_amplitude = 2 * math.sqrt(amplitude) * alpha
        if filter_type == "low_shelf":
            numerator = [amplitude * ((amplitude + 1) - (amplitude - 1) * cosine + root_amplitude),
                         2 * amplitude * ((amplitude - 1) - (amplitude + 1) * cosine),
                         amplitude * ((amplitude + 1) - (amplitude - 1) * cosine - root_amplitude)]
            denominator = [(amplitude + 1) + (amplitude - 1) * cosine + root_amplitude,
                           -2 * ((amplitude - 1) + (amplitude + 1) * cosine),
                           (amplitude + 1) + (amplitude - 1) * cosine - root_amplitude]
        else:
            numerator = [amplitude * ((amplitude + 1) + (amplitude - 1) * cosine + root_amplitude),
                         -2 * amplitude * ((amplitude - 1) + (amplitude + 1) * cosine),
                         amplitude * ((amplitude + 1) + (amplitude - 1) * cosine - root_amplitude)]
            denominator = [(amplitude + 1) - (amplitude - 1) * cosine + root_amplitude,
                           2 * ((amplitude - 1) - (amplitude + 1) * cosine),
                           (amplitude + 1) - (amplitude - 1) * cosine - root_amplitude]
    first_denominator = denominator[0]
    return [value / first_denominator for value in numerator + denominator]


class SongStream(QIODevice):
    """Hands Qt the next piece of processed audio whenever the speakers need it."""

    def __init__(self, player):
        super().__init__()
        self.player = player
        self.frame_position = 0

    def readData(self, maximum_bytes):
        """Qt calls this: return up to maximum_bytes of sound."""
        samples = self.player.samples
        if samples is None or self.frame_position >= len(samples):
            return b""
        bytes_per_frame = self.player.bytes_per_frame
        frames_wanted = max(1, maximum_bytes // bytes_per_frame)
        chunk = samples[self.frame_position:self.frame_position + frames_wanted]
        self.frame_position += len(chunk)
        return self.player.process_chunk(chunk)

    def writeData(self, data):
        return 0  # read-only stream

    def bytesAvailable(self):
        samples = self.player.samples
        if samples is None:
            return 0
        return (len(samples) - self.frame_position) * self.player.bytes_per_frame + super().bytesAvailable()


class AudioPlayer(QObject):
    """Loads a song, plays/pauses/seeks it, and applies volume, balance, and EQ."""

    stateChanged = Signal()

    def __init__(self):
        super().__init__()
        self.song_path = ""
        self.samples = None              # float32 array, shape (frames, 2)
        self.sample_rate = 44100
        self.duration = 0.0
        self.volume = 0.8
        self.balance = 0.0               # -1 = left only, 1 = right only
        self.eq_gains = [0.0] * len(EQ_BANDS)
        self.filter_sections = None
        self.filter_memory = None
        self.output_is_float = True
        self.bytes_per_frame = 8
        self.sink = None
        self.stream = None
        self.is_playing = False
        self.seek_offset = 0.0
        self.silent_mode = False
        self.silent_timer = QElapsedTimer()
        self.status_message = ""

    # ---- Loading ----
    def load(self, song_path):
        """Decode the song and get the speakers ready. Returns an error message, or ''."""
        self.stop_output()
        try:
            decoded, file_rate = soundfile.read(str(song_path), dtype="float32", always_2d=True)
        except Exception as decode_problem:  # soundfile raises several error types
            return f"Could not open song: {decode_problem}"
        if decoded.shape[1] == 1:
            decoded = np.repeat(decoded, 2, axis=1)
        decoded = decoded[:, :2]

        output_device = QMediaDevices.defaultAudioOutput()
        self.silent_mode = output_device.isNull()
        output_rate = file_rate
        if not self.silent_mode:
            audio_format = self.make_format(file_rate, QAudioFormat.SampleFormat.Float)
            if not output_device.isFormatSupported(audio_format):
                output_rate = output_device.preferredFormat().sampleRate() or 48000
                audio_format = self.make_format(output_rate, QAudioFormat.SampleFormat.Float)
                if not output_device.isFormatSupported(audio_format):
                    audio_format = self.make_format(output_rate, QAudioFormat.SampleFormat.Int16)
            self.output_is_float = audio_format.sampleFormat() == QAudioFormat.SampleFormat.Float
            self.bytes_per_frame = 8 if self.output_is_float else 4
            self.audio_format = audio_format
            self.output_device = output_device

        # Match the speakers' sample rate if the song's rate isn't supported
        if output_rate != file_rate:
            common_divisor = math.gcd(int(output_rate), int(file_rate))
            decoded = resample_poly(decoded, int(output_rate) // common_divisor, int(file_rate) // common_divisor, axis=0).astype(np.float32)

        self.samples = np.ascontiguousarray(decoded)
        self.sample_rate = int(output_rate)
        self.duration = len(self.samples) / self.sample_rate
        self.song_path = str(song_path)
        self.seek_offset = 0.0
        self.rebuild_filters()
        self.status_message = "No audio device found: playing silently (visuals still follow the song)" if self.silent_mode else ""
        self.stateChanged.emit()
        return ""

    @staticmethod
    def make_format(sample_rate, sample_format):
        """A stereo audio format description for Qt."""
        audio_format = QAudioFormat()
        audio_format.setSampleRate(int(sample_rate))
        audio_format.setChannelCount(2)
        audio_format.setSampleFormat(sample_format)
        return audio_format

    # ---- Sound processing ----
    def rebuild_filters(self):
        """Recompute the EQ filters after a gain change (skipped entirely when every band is flat)."""
        if all(abs(gain) < 0.05 for gain in self.eq_gains):
            self.filter_sections = None
            return
        self.filter_sections = np.array([
            biquad_section(filter_type, frequency, gain, self.sample_rate)
            for (_label, frequency, filter_type), gain in zip(EQ_BANDS, self.eq_gains)
        ])
        if self.filter_memory is None or self.filter_memory.shape[0] != len(self.filter_sections):
            self.filter_memory = np.zeros((len(self.filter_sections), 2, 2))

    def process_chunk(self, chunk):
        """Apply EQ, balance, and volume to one piece of audio and return speaker-ready bytes."""
        processed = chunk
        if self.filter_sections is not None:
            processed, self.filter_memory = sosfilt(self.filter_sections, processed, axis=0, zi=self.filter_memory)
        left_gain = self.volume * min(1.0, 1.0 - self.balance)
        right_gain = self.volume * min(1.0, 1.0 + self.balance)
        processed = np.clip(processed * np.array([left_gain, right_gain], dtype=np.float32), -1.0, 1.0)
        if self.output_is_float:
            return processed.astype(np.float32).tobytes()
        return (processed * 32767).astype(np.int16).tobytes()

    # ---- Transport ----
    def play(self):
        """Start or resume playback."""
        if self.samples is None:
            return
        if self.position() >= self.duration - 0.05:
            self.seek(0.0)
        if self.silent_mode:
            self.silent_timer.restart()
        elif self.sink is not None and self.sink.state() == QAudio.State.SuspendedState:
            self.sink.resume()
        else:
            self.start_output(self.seek_offset)
        self.is_playing = True
        self.stateChanged.emit()

    def pause(self):
        """Pause, keeping the current position."""
        if not self.is_playing:
            return
        if self.silent_mode:
            self.seek_offset = self.position()
        elif self.sink is not None:
            self.sink.suspend()
        self.is_playing = False
        self.stateChanged.emit()

    def toggle(self):
        self.pause() if self.is_playing else self.play()

    def seek(self, seconds):
        """Jump to a moment in the song."""
        if self.samples is None:
            return
        seconds = max(0.0, min(float(seconds), self.duration))
        was_playing = self.is_playing
        self.stop_output()
        self.seek_offset = seconds
        if was_playing:
            self.play()
        self.stateChanged.emit()

    def position(self):
        """Seconds into the song that the listener is hearing right now."""
        if self.samples is None:
            return 0.0
        if self.silent_mode:
            elapsed = self.silent_timer.elapsed() / 1000 if self.is_playing else 0.0
            current = self.seek_offset + elapsed
        elif self.sink is not None:
            current = self.seek_offset + self.sink.processedUSecs() / 1_000_000
        else:
            current = self.seek_offset
        if current >= self.duration and self.is_playing:
            self.finish()
        return min(current, self.duration)

    def finish(self):
        """The song ended: stop and rewind to the start."""
        self.stop_output()
        self.seek_offset = 0.0
        self.stateChanged.emit()

    def start_output(self, start_seconds):
        """Open the speakers and begin pulling audio from start_seconds."""
        self.filter_memory = None
        self.rebuild_filters()
        self.stream = SongStream(self)
        self.stream.frame_position = int(start_seconds * self.sample_rate)
        self.stream.open(QIODevice.OpenModeFlag.ReadOnly)
        self.sink = QAudioSink(self.output_device, self.audio_format)
        self.sink.setBufferSize(int(self.sample_rate * self.bytes_per_frame * 0.08))  # ~80 ms keeps EQ changes snappy
        self.sink.start(self.stream)

    def stop_output(self):
        """Close the speakers (keeps the loaded song)."""
        if self.is_playing and not self.silent_mode:
            self.seek_offset = self.position_without_finish()
        if self.sink is not None:
            self.sink.stop()
            self.sink = None
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.is_playing = False

    def position_without_finish(self):
        """Current position without triggering the end-of-song check."""
        if self.sink is None:
            return self.seek_offset
        return min(self.duration, self.seek_offset + self.sink.processedUSecs() / 1_000_000)

    # ---- Mixer controls ----
    def set_volume(self, volume):
        self.volume = max(0.0, min(1.0, float(volume)))

    def set_balance(self, balance):
        self.balance = max(-1.0, min(1.0, float(balance)))

    def set_eq_gain(self, band_index, gain_decibels):
        self.eq_gains[band_index] = max(-EQ_LIMIT_DECIBELS, min(EQ_LIMIT_DECIBELS, float(gain_decibels)))
        self.rebuild_filters()

    @property
    def song_name(self):
        return Path(self.song_path).stem if self.song_path else ""
