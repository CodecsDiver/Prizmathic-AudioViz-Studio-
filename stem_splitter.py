"""Split a song into stems (drums, bass, vocals, other) with Demucs.

Prizmathic runs this in its own throwaway environment so the big machine-learning download (PyTorch)
never touches Prizmathic's own install:

    uv run --no-project --python 3.12 --with demucs==4.0.1 ... stem_splitter.py SONG OUTPUT_FOLDER

It writes drums.wav, bass.wav, vocals.wav, and other.wav into OUTPUT_FOLDER and prints
"PROGRESS 0.42" lines as it goes (Prizmathic shows them in the song list).
The first run downloads the model (about 80 MB). A 3-minute song takes about 1-3 minutes on a laptop CPU.

--test-filters splits with simple filters instead of the model (used by Prizmathic's own tests only).
"""

import sys
from pathlib import Path

import numpy
import soundfile

STEM_NAMES = ("drums", "bass", "vocals", "other")


def report(fraction):
    """Tell Prizmathic how far along we are."""
    print(f"PROGRESS {fraction:.3f}", flush=True)


def split_with_demucs(samples, sample_rate):
    """Run the htdemucs model. Returns {stem name: (samples, channels)} at the model's sample rate, plus that rate."""
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    report(0.02)
    model = get_model("htdemucs")
    model.eval()
    report(0.08)
    audio = torch.tensor(samples.T, dtype=torch.float32)            # channels x samples
    if audio.shape[0] == 1:
        audio = audio.repeat(2, 1)                                    # the model expects stereo
    audio = audio[:2]
    if sample_rate != model.samplerate:
        import torchaudio
        audio = torchaudio.functional.resample(audio, sample_rate, model.samplerate)
    # Normalize like Demucs does, run in overlapping chunks, then undo the normalization
    reference = audio.mean(0)
    center, spread = reference.mean(), reference.std() + 1e-8
    chunk_seconds = 30
    chunk_length = chunk_seconds * model.samplerate
    total_length = audio.shape[1]
    pieces = []
    with torch.no_grad():
        for chunk_start in range(0, total_length, chunk_length):
            chunk = (audio[:, chunk_start:chunk_start + chunk_length] - center) / spread
            separated = apply_model(model, chunk[None], device="cpu", split=True, overlap=0.25, progress=False)[0]
            pieces.append(separated * spread + center)
            report(0.08 + 0.9 * min(1.0, (chunk_start + chunk_length) / total_length))
    stems = torch.cat(pieces, dim=-1)                                 # sources x channels x samples
    return {name: stems[model.sources.index(name)].numpy().T for name in STEM_NAMES}, model.samplerate


def split_with_test_filters(samples, sample_rate):
    """A rough stand-in split by frequency (no model), only for Prizmathic's own tests."""
    from scipy.signal import butter, sosfiltfilt
    mono = samples.mean(axis=1)
    def band(low, high):
        if low <= 0:
            return sosfiltfilt(butter(4, high, "lowpass", fs=sample_rate, output="sos"), mono)
        if high >= sample_rate / 2:
            return sosfiltfilt(butter(4, low, "highpass", fs=sample_rate, output="sos"), mono)
        return sosfiltfilt(butter(4, [low, high], "bandpass", fs=sample_rate, output="sos"), mono)
    report(0.3)
    stems = {"bass": band(0, 150), "drums": band(4000, sample_rate / 2) + band(40, 110) * 0.5,
             "vocals": band(300, 3000), "other": band(150, 300) + band(3000, 4000)}
    report(0.95)
    return {name: numpy.stack([signal, signal], axis=1) for name, signal in stems.items()}, sample_rate


def main():
    """Read the song, split it, and write one WAV per stem."""
    arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
    if len(arguments) != 2:
        print("usage: stem_splitter.py SONG OUTPUT_FOLDER [--test-filters]", file=sys.stderr)
        sys.exit(2)
    song_path, output_folder = Path(arguments[0]), Path(arguments[1])
    samples, sample_rate = soundfile.read(str(song_path), always_2d=True, dtype="float32")
    if "--test-filters" in sys.argv:
        stems, stem_rate = split_with_test_filters(samples, sample_rate)
    else:
        stems, stem_rate = split_with_demucs(samples, sample_rate)
    output_folder.mkdir(parents=True, exist_ok=True)
    for name, stem_samples in stems.items():
        # Write to a temporary name first so a half-written stem never looks finished
        temporary_path = output_folder / f"{name}.partial.wav"
        soundfile.write(str(temporary_path), numpy.clip(stem_samples, -1.0, 1.0), stem_rate)
        temporary_path.replace(output_folder / f"{name}.wav")
    report(1.0)


if __name__ == "__main__":
    main()
