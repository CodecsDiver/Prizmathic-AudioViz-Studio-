"""Bakes a song's frequencies ahead of time so the visuals stay locked to the music.

Baking = analysing the whole song once, frame by frame (60 per second), and saving how loud
each frequency range is at every moment. During playback Prizmathic just looks the numbers up,
so the visuals line up perfectly even when you seek or use slow/fast motion.
"""

import hashlib
from pathlib import Path

import numpy as np
import soundfile

BAKE_FRAMES_PER_SECOND = 60
BAKE_BIN_COUNT = 128            # frequency bins, spaced the way ears hear (log scale)
LOWEST_FREQUENCY = 20.0
HIGHEST_FREQUENCY = 20000.0
ANALYSIS_WINDOW_SIZE = 4096     # samples per analysis window (good bass detail, used for "Level")
HIT_WINDOW_SIZE = 2048          # shorter window (~46 ms) so hits are timed sharply, used for "Hits"
                                # (tested against known beat times: exact to the frame, best slice separation)
SPECTRUM_FEED_SIZE = 32         # levels sent to visualizers that read PRISMATIC_SPECTRUM
BAKE_FORMAT_VERSION = 2         # bumping this makes old bakes count as "Not baked"

HIT_BACKGROUND_SECONDS = 0.2    # rises smaller than the recent average over this window are ignored
HIT_DECAY_PER_FRAME = 0.82      # how quickly a hit fades (about 60 ms to half strength at 60 fps)
HIT_LOUDNESS_SCALE = 1.0        # loudness compression: log(1 + amplitude), close to plain loudness (tested best)
HIT_GATE = 0.1                  # hits weaker than a tenth of a strong hit are dropped (leftover bleed)


def bin_edges():
    """The 129 frequency edges of the 128 log-spaced bins."""
    return np.geomspace(LOWEST_FREQUENCY, HIGHEST_FREQUENCY, BAKE_BIN_COUNT + 1)


def bin_centers():
    """The middle frequency of each bin (geometric middle, which suits a log scale)."""
    edges = bin_edges()
    return np.sqrt(edges[:-1] * edges[1:])


def bake_file_path(song_path, bake_folder):
    """Where the bake for this song lives. Changes if the song file changes."""
    song_file = Path(song_path).resolve()
    file_stats = song_file.stat()
    fingerprint = f"{song_file}|{file_stats.st_mtime_ns}|{file_stats.st_size}|v{BAKE_FORMAT_VERSION}"
    return Path(bake_folder) / (hashlib.sha1(fingerprint.encode()).hexdigest() + ".npz")


def build_bin_weights(sample_rate, window_size):
    """A matrix that turns one FFT result into the 128 log bins (averaging, or interpolating tiny bins)."""
    fft_frequencies = np.fft.rfftfreq(window_size, 1.0 / sample_rate)
    frequency_step = fft_frequencies[1]
    edges = bin_edges()
    weights = np.zeros((len(fft_frequencies), BAKE_BIN_COUNT), dtype=np.float32)
    for bin_index in range(BAKE_BIN_COUNT):
        members = np.where((fft_frequencies >= edges[bin_index]) & (fft_frequencies < edges[bin_index + 1]))[0]
        if len(members) > 0:
            weights[members, bin_index] = 1.0 / len(members)
        else:
            # Low bins can be narrower than one FFT step: blend the two nearest FFT values
            center_position = np.sqrt(edges[bin_index] * edges[bin_index + 1]) / frequency_step
            lower_index = int(np.floor(center_position))
            blend = center_position - lower_index
            weights[lower_index, bin_index] += 1.0 - blend
            weights[min(lower_index + 1, len(fft_frequencies) - 1), bin_index] += blend
    return weights


def analyse_bins(mono_samples, sample_rate, window_size, frame_count, report_progress):
    """Loudness of all 128 bins at every frame, using windows CENTERED on each frame's moment.

    Returns values from 0 to 1, where 0 = -80 dB or quieter and 1 = 0 dB.
    """
    hop_length = sample_rate / BAKE_FRAMES_PER_SECOND
    half_window = window_size // 2
    padded_samples = np.pad(mono_samples, (half_window, window_size))
    window_shape = np.hanning(window_size).astype(np.float32)
    weights = build_bin_weights(sample_rate, window_size)
    bin_magnitudes = np.empty((frame_count, BAKE_BIN_COUNT), dtype=np.float32)

    # Work in chunks so long songs don't need huge amounts of memory
    chunk_size = 512
    window_offsets = np.arange(window_size)
    for chunk_start in range(0, frame_count, chunk_size):
        frame_indices = np.arange(chunk_start, min(frame_count, chunk_start + chunk_size))
        window_starts = np.round(frame_indices * hop_length).astype(np.int64)
        windows = padded_samples[window_starts[:, None] + window_offsets[None, :]] * window_shape
        magnitudes = np.abs(np.fft.rfft(windows, axis=1)) / (window_size / 4)
        bin_magnitudes[frame_indices] = magnitudes @ weights
        report_progress(min(1.0, (chunk_start + chunk_size) / frame_count))

    decibels = 20 * np.log10(bin_magnitudes + 1e-9)
    return np.clip((decibels + 80.0) / 80.0, 0.0, 1.0).astype(np.float16)


def bake_song(song_path, bake_folder, progress_callback=None):
    """Analyse the whole song twice (long window for Level, short window for Hits) and save it."""
    samples, sample_rate = soundfile.read(str(song_path), dtype="float32", always_2d=True)
    mono_samples = samples.mean(axis=1)
    frame_count = max(1, int(np.ceil(len(mono_samples) / (sample_rate / BAKE_FRAMES_PER_SECOND))))

    def progress_for(start_fraction, span_fraction):
        """Scale one pass's 0-1 progress into its share of the whole bake."""
        return lambda fraction: progress_callback(start_fraction + fraction * span_fraction) if progress_callback else None

    levels = analyse_bins(mono_samples, sample_rate, ANALYSIS_WINDOW_SIZE, frame_count, progress_for(0.0, 0.6))
    hit_levels = analyse_bins(mono_samples, sample_rate, HIT_WINDOW_SIZE, frame_count, progress_for(0.6, 0.4))

    output_path = bake_file_path(song_path, bake_folder)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output_path, levels=levels, hit_levels=hit_levels, frames_per_second=BAKE_FRAMES_PER_SECOND,
        edges=bin_edges(), duration=len(mono_samples) / sample_rate,
    )
    return output_path


class BakedSpectrum:
    """A loaded bake. Answers 'how loud is this frequency range at this moment?'"""

    def __init__(self, bake_path):
        with np.load(bake_path) as bake_data:
            self.levels = bake_data["levels"].astype(np.float32)
            self.hit_levels = bake_data["hit_levels"].astype(np.float32)
            self.frames_per_second = float(bake_data["frames_per_second"])
            self.duration = float(bake_data["duration"])
        self.centers = bin_centers()
        # Each bin's quiet floor and loud ceiling across the song, so meters use the full 0-1 range
        self.bin_floor = np.percentile(self.levels, 5, axis=0)
        self.bin_ceiling = np.maximum(np.percentile(self.levels, 99, axis=0), self.bin_floor + 0.05)
        self.slice_cache = {}
        self.hit_cache = {}
        self.cached_bin_rises = None

    def frame_index(self, seconds):
        """Which baked frame belongs to this moment in the song (nearest frame)."""
        return int(np.clip(round(seconds * self.frames_per_second), 0, len(self.levels) - 1))

    def bins_in_range(self, low_frequency, high_frequency):
        """Indexes of the bins whose middle falls inside the range (at least the closest one)."""
        inside = np.where((self.centers >= low_frequency) & (self.centers <= high_frequency))[0]
        if len(inside) == 0:
            middle = np.sqrt(max(1.0, low_frequency) * max(1.0, high_frequency))
            inside = np.array([int(np.argmin(np.abs(self.centers - middle)))])
        return inside

    def slice_series(self, low_frequency, high_frequency):
        """A 0-1 loudness value for every frame of the song, for one frequency slice (cached)."""
        cache_key = (round(low_frequency, 1), round(high_frequency, 1))
        if cache_key not in self.slice_cache:
            raw_series = self.levels[:, self.bins_in_range(low_frequency, high_frequency)].mean(axis=1)
            quiet_level, loud_level = np.percentile(raw_series, 8), np.percentile(raw_series, 99)
            spread = max(0.02, loud_level - quiet_level)
            self.slice_cache[cache_key] = np.clip((raw_series - quiet_level) / spread, 0.0, 1.0)
            if len(self.slice_cache) > 64:
                self.slice_cache.pop(next(iter(self.slice_cache)))
        return self.slice_cache[cache_key]

    def slice_level(self, low_frequency, high_frequency, seconds):
        """Loudness (0-1) of a slice at one moment."""
        return float(self.slice_series(low_frequency, high_frequency)[self.frame_index(seconds)])

    def all_bin_rises(self):
        """How much every one of the 128 bins got louder since the previous frame (computed once per song)."""
        if self.cached_bin_rises is None:
            amplitude = 10 ** ((self.hit_levels.astype(np.float64) * 80.0 - 80.0) / 20.0)
            compressed = np.log1p(HIT_LOUDNESS_SCALE * amplitude)
            self.cached_bin_rises = np.maximum(0.0, np.diff(compressed, axis=0, prepend=compressed[:1]))
        return self.cached_bin_rises

    def slice_hits_series(self, low_frequency, high_frequency):
        """A 0-1 'hit' value for every frame: jumps up on sudden rises (kicks, snares, hats) and fades fast.

        Sustained sound (an 808 tail, a pad, a held bass note) doesn't rise, so it doesn't trigger hits.
        """
        cache_key = (round(low_frequency, 1), round(high_frequency, 1))
        if cache_key in self.hit_cache:
            return self.hit_cache[cache_key]
        bin_rises = self.all_bin_rises()
        # 1. How much the slice got louder since the previous frame (only rises count)
        slice_rise = bin_rises[:, self.bins_in_range(low_frequency, high_frequency)].sum(axis=1)
        # 2. Ownership: share of the sudden energy around this slice (one octave either side) that is INSIDE it.
        #    A kick spilling into the Bass slice mostly rises below it, so Bass gives it little weight.
        neighbourhood = self.bins_in_range(low_frequency / 2, high_frequency * 2)
        neighbourhood_rise = bin_rises[:, neighbourhood].sum(axis=1)
        ownership = slice_rise / np.maximum(neighbourhood_rise, 1e-12)
        rises = slice_rise * ownership
        # 3. Ignore small wobbles: subtract the recent average rise
        background_frames = max(1, int(HIT_BACKGROUND_SECONDS * self.frames_per_second))
        recent_average = np.convolve(rises, np.ones(background_frames) / background_frames, mode="same")
        onsets = np.maximum(0.0, rises - recent_average)
        # 4. Scale so a typical strong hit in this song reaches 1, then drop the faintest leftovers
        strong_onsets = onsets[onsets > 0]
        strong_hit = np.percentile(strong_onsets, 98) if len(strong_onsets) else 1.0
        onsets = np.clip(onsets / max(strong_hit, 1e-9), 0.0, 1.0)
        onsets = np.maximum(0.0, onsets - HIT_GATE) / (1.0 - HIT_GATE)
        # 5. Hold each hit for a moment so the eye can catch it, fading every frame
        hits = np.empty_like(onsets)
        current = 0.0
        for frame_index, onset in enumerate(onsets):
            current = max(onset, current * HIT_DECAY_PER_FRAME)
            hits[frame_index] = current
        self.hit_cache[cache_key] = hits
        if len(self.hit_cache) > 64:
            self.hit_cache.pop(next(iter(self.hit_cache)))
        return hits

    def slice_hit(self, low_frequency, high_frequency, seconds):
        """Hit strength (0-1) of a slice at one moment."""
        return float(self.slice_hits_series(low_frequency, high_frequency)[self.frame_index(seconds)])

    def normalized_bins(self, seconds):
        """All 128 bins at one moment, each stretched to 0-1 using its own floor and ceiling."""
        raw_bins = self.levels[self.frame_index(seconds)]
        return np.clip((raw_bins - self.bin_floor) / (self.bin_ceiling - self.bin_floor), 0.0, 1.0)

    def spectrum_feed(self, seconds, slice_ranges):
        """32 levels for PRISMATIC_SPECTRUM. Frequencies outside every wheel slice are silenced."""
        bins = self.normalized_bins(seconds)
        if slice_ranges:
            keep_mask = np.zeros(len(bins), dtype=bool)
            for low_frequency, high_frequency in slice_ranges:
                keep_mask |= (self.centers >= low_frequency) & (self.centers <= high_frequency)
            bins = np.where(keep_mask, bins, 0.0)
        grouped = bins.reshape(SPECTRUM_FEED_SIZE, -1).max(axis=1)
        return [round(float(level), 3) for level in grouped]

    # ---------------- Hit counting (for "every 2nd / 4th kick" and step routes) ----------------
    def slice_hit_onsets(self, low_frequency, high_frequency):
        """Frame numbers where a new hit starts in this slice (a fresh jump of the hit signal past 0.35)."""
        cache_key = ("onsets", round(low_frequency, 1), round(high_frequency, 1))
        if cache_key not in self.hit_cache:
            hits = self.slice_hits_series(low_frequency, high_frequency)
            previous = np.concatenate([[0.0], hits[:-1]])
            # A new hit: the signal jumps up by a lot in one frame (decay only ever goes down)
            starts = np.where((hits >= 0.35) & (hits - previous >= 0.25))[0]
            # Two starts closer than 80 ms are the same hit
            kept = []
            for frame_number in starts:
                if not kept or frame_number - kept[-1] >= 0.08 * self.frames_per_second:
                    kept.append(int(frame_number))
            self.hit_cache[cache_key] = np.array(kept, dtype=np.int64)
        return self.hit_cache[cache_key]

    def slice_hit_count(self, low_frequency, high_frequency, seconds):
        """How many hits this slice has had up to this moment (the same answer live and in export)."""
        onsets = self.slice_hit_onsets(low_frequency, high_frequency)
        return int(np.searchsorted(onsets, self.frame_index(seconds), side="right"))

    # ---------------- Beat grid (tempo, beats, bars) ----------------
    def beat_grid(self):
        """{"bpm", "period" (seconds per beat), "first_beat" (seconds), "downbeat_offset" (0-3)}, or None.

        Tempo: the repeat distance of the song's sudden-rise pattern (autocorrelation, 70-180 BPM).
        Beat times: the phase where those rises line up best. Bars: which of 4 beats has the strongest kicks.
        """
        if getattr(self, "cached_beat_grid", "unset") != "unset":
            return self.cached_beat_grid
        self.cached_beat_grid = None
        fps = self.frames_per_second
        onset_strength = self.all_bin_rises()[:, self.bins_in_range(30, 8000)].sum(axis=1)
        onset_strength = np.maximum(0.0, onset_strength - np.convolve(onset_strength, np.ones(int(fps)) / int(fps), mode="same"))
        if len(onset_strength) < fps * 4 or onset_strength.max() <= 0:
            return None
        centered = onset_strength - onset_strength.mean()
        # Autocorrelation through the FFT
        padded_size = 1 << int(np.ceil(np.log2(len(centered) * 2)))
        spectrum = np.fft.rfft(centered, padded_size)
        autocorrelation = np.fft.irfft(spectrum * np.conj(spectrum))[: len(centered)]
        shortest_lag, longest_lag = int(fps * 60 / 180), int(fps * 60 / 70) + 1
        lags = np.arange(shortest_lag, longest_lag + 1)
        # Favor the beat over its double/half: add a little of the double-length lag's support
        support = autocorrelation[lags] + 0.5 * autocorrelation[np.minimum(lags * 2, len(autocorrelation) - 1)]
        best = int(np.argmax(support))
        lag = float(lags[best])
        # Sub-frame precision: fit a parabola through the peak and its neighbours
        if 0 < best < len(lags) - 1:
            left, middle, right = autocorrelation[lags[best] - 1], autocorrelation[lags[best]], autocorrelation[lags[best] + 1]
            curvature = left - 2 * middle + right
            if curvature < 0:
                lag += 0.5 * (left - right) / curvature
        # Beats usually sit on the kicks: line the grid up with the kick slice when it keeps time, else with every rise
        kick_onsets = self.slice_hits_series(35, 120) * (np.diff(self.slice_hits_series(35, 120), prepend=0) > 0.2)
        frame_numbers = np.arange(len(onset_strength))

        def grid_fit(series, period):
            """How well a beat every `period` frames lines up with a series (0-1), and where the beats fall."""
            vector = np.sum(series * np.exp(2j * np.pi * frame_numbers / period))
            return abs(vector) / max(series.sum(), 1e-12), (-np.angle(vector) / (2 * np.pi) * period) % period

        kick_fit, _phase = grid_fit(kick_onsets, lag)
        timing_series = kick_onsets if kick_fit > 0.3 else onset_strength
        # Refine the period over the whole song: try nearby periods, keep the one whose grid lines up best
        best_period, best_phase, best_score = lag, 0.0, -1.0
        for period in np.linspace(lag * 0.985, lag * 1.015, 121):
            score, phase = grid_fit(timing_series, period)
            if score > best_score:
                best_score, best_period, best_phase = score, period, phase
        period_seconds = best_period / fps
        first_beat = best_phase / fps
        # Downbeat: the beat (of 4) with the most kick energy
        kick_hits = self.slice_hits_series(35, 120)
        beat_count = int((self.duration - first_beat) / period_seconds) + 1
        kick_per_position = np.zeros(4)
        for beat_number in range(beat_count):
            frame_number = int(round((first_beat + beat_number * period_seconds) * fps))
            if frame_number < len(kick_hits):
                kick_per_position[beat_number % 4] += kick_hits[max(0, frame_number - 2): frame_number + 3].max(initial=0)
        self.cached_beat_grid = {"bpm": round(float(60.0 / period_seconds), 2), "period": float(period_seconds),
                                 "first_beat": float(first_beat), "downbeat_offset": int(np.argmax(kick_per_position))}
        return self.cached_beat_grid

    def beat_signals(self, seconds):
        """Pulses for the beat sources at one moment: {"Beat": {...}, "Every 2 beats": {...}, "Bar": {...}}.

        Each has "hits" (1 on the beat, fading like a hit), "level" (how far through the beat/bar, 0-1), and "count".
        """
        grid = self.beat_grid()
        if grid is None:
            return {}
        beats_since_first = (seconds - grid["first_beat"]) / grid["period"]
        signals = {}
        for source_name, beats_per_pulse, offset in (("Beat", 1, 0), ("Every 2 beats", 2, grid["downbeat_offset"]),
                                                     ("Bar", 4, grid["downbeat_offset"])):
            pulse_position = (beats_since_first - offset) / beats_per_pulse
            count = int(np.floor(pulse_position)) + 1 if pulse_position >= 0 else 0
            frames_since_pulse = (pulse_position - np.floor(pulse_position)) * beats_per_pulse * grid["period"] * self.frames_per_second
            hits = float(HIT_DECAY_PER_FRAME ** frames_since_pulse) if pulse_position >= 0 else 0.0
            signals[source_name] = {"hits": hits, "level": float(pulse_position - np.floor(pulse_position)) if pulse_position >= 0 else 0.0,
                                    "count": count}
        return signals

    def snap_to_beat(self, seconds, beats_per_step=1):
        """The nearest beat (or bar start, with beats_per_step=4) to a moment; unchanged if there's no grid."""
        grid = self.beat_grid()
        if grid is None:
            return seconds
        offset = grid["downbeat_offset"] if beats_per_step > 1 else 0
        step_seconds = grid["period"] * beats_per_step
        start = grid["first_beat"] + offset * grid["period"]
        return float(max(0.0, start + round((seconds - start) / step_seconds) * step_seconds))

    # ---------------- Drop detection ----------------
    def find_drops(self, most=6):
        """Moments where the song drops: a big jump in low-end and overall energy after a quieter stretch.

        Returns up to `most` times in seconds, earliest first, snapped to the nearest bar when there's a beat grid.
        """
        fps = self.frames_per_second
        loudness = self.normalized_bins_series().mean(axis=1)
        low_end = self.slice_series(35, 300)
        energy = 0.5 * loudness + 0.5 * low_end
        window = int(4 * fps)
        if len(energy) < window * 3:
            return []
        # before[i] = average of the 4 s ending at frame i; after[i] = average of the 4 s starting at frame i
        running_total = np.concatenate([[0.0], np.cumsum(energy)])
        frame_numbers = np.arange(len(energy))
        before_start = np.maximum(0, frame_numbers - window)
        after_end = np.minimum(len(energy), frame_numbers + window)
        before = (running_total[frame_numbers] - running_total[before_start]) / np.maximum(1, frame_numbers - before_start)
        after = (running_total[after_end] - running_total[frame_numbers]) / np.maximum(1, after_end - frame_numbers)
        before[:window] = after[:window]  # the song's first seconds can't be a drop
        jump = after - before
        # A drop is a strong jump into a loud section (not just "it got slightly louder")
        threshold = max(0.12, np.percentile(jump, 99) * 0.5)
        candidates = np.where((jump >= threshold) & (after >= np.percentile(energy, 60)))[0]
        drops = []
        for frame_number in candidates[np.argsort(-jump[candidates])]:
            if all(abs(frame_number - kept) > 8 * fps for kept in drops):
                drops.append(int(frame_number))
            if len(drops) >= most:
                break
        # Land exactly on the hit: the strongest low-end onset within 0.5 s, then the nearest bar
        kick_hits = self.slice_hits_series(35, 300)
        refined = []
        for frame_number in drops:
            low, high = max(0, frame_number - int(fps * 0.5)), min(len(kick_hits), frame_number + int(fps * 0.5))
            onset_frame = low + int(np.argmax(kick_hits[low:high])) if high > low else frame_number
            moment = onset_frame / fps
            snapped = self.snap_to_beat(moment, 4)
            refined.append(round(float(snapped if abs(snapped - moment) < 0.25 else moment), 3))
        return sorted(refined)

    def normalized_bins_series(self):
        """normalized_bins for every frame at once (for whole-song analysis)."""
        return np.clip((self.levels - self.bin_floor) / (self.bin_ceiling - self.bin_floor), 0.0, 1.0)
