"""Stems: split a song into drums, bass, vocals, and other, then bake each one so routes can follow it.

The split itself runs stem_splitter.py in its own uv environment (Demucs + PyTorch), so Prizmathic's
own install stays light. The first split downloads that environment (about 1 GB) and the model (80 MB);
after that, splits start right away. Stem files and their bakes are kept in Prizmathic's data folder.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import audio_baker

PROJECT_FOLDER = Path(__file__).resolve().parent

# Route source name for each stem file, and its color in the routing panel
STEM_SOURCES = {"drums": "Drums stem", "bass": "Bass stem", "vocals": "Vocals stem", "other": "Other stem"}
STEM_COLORS = {"Drums stem": "#ff8a65", "Bass stem": "#7e57c2", "Vocals stem": "#4dd0e1", "Other stem": "#aed581"}
STEM_LOW, STEM_HIGH = 20.0, 16000.0   # a stem's signals use its whole range

# The split environment: Demucs 4.0.1 with the last PyTorch versions it works with
SPLIT_PACKAGES = ["demucs==4.0.1", "torch<2.9", "torchaudio<2.9", "soundfile", "numpy<2.3"]
CPU_TORCH_INDEX = "pytorch-cpu=https://download.pytorch.org/whl/cpu"   # much smaller than the default GPU build


def stems_folder(song_path, data_root):
    """Where this song's stem files live (changes if the song file changes, like its bake)."""
    song_key = audio_baker.bake_file_path(song_path, Path(data_root) / "bakes").stem
    return Path(data_root) / "stems" / song_key


def stem_bake_paths(song_path, data_root):
    """Route source name -> the bake file for that stem."""
    folder = stems_folder(song_path, data_root)
    return {source_name: audio_baker.bake_file_path(folder / f"{file_name}.wav", Path(data_root) / "bakes")
            for file_name, source_name in STEM_SOURCES.items()}


def stems_are_ready(song_path, data_root=None):
    """True when all four stems are split and baked."""
    if data_root is None:
        from settings import data_folder
        data_root = data_folder()
    try:
        folder = stems_folder(song_path, data_root)
        return all((folder / f"{name}.wav").exists() for name in STEM_SOURCES) and \
            all(path.exists() for path in stem_bake_paths(song_path, data_root).values())
    except OSError:
        return False


def find_uv():
    """The uv program (it builds the split environment), or None."""
    for candidate in (shutil.which("uv"), Path.home() / ".local/bin/uv", Path.home() / ".cargo/bin/uv"):
        if candidate and Path(candidate).exists():
            return str(candidate)
    return None


def split_commands(song_path, output_folder):
    """The commands to try, in order: CPU-only PyTorch first (smaller download), then the default build."""
    splitter = str(PROJECT_FOLDER / "stem_splitter.py")
    if os.environ.get("PRISMATIC_STEM_TEST") == "1":
        # Prizmathic's own tests: split with simple filters, no model or download
        return [[sys.executable, splitter, song_path, str(output_folder), "--test-filters"]]
    uv_program = find_uv()
    if uv_program is None:
        raise RuntimeError("Splitting stems needs uv (https://docs.astral.sh/uv/). Install it, then try again.")
    packages = [argument for package in SPLIT_PACKAGES for argument in ("--with", package)]
    base = [uv_program, "run", "--no-project", "--python", "3.12"]
    return [base + ["--index", CPU_TORCH_INDEX] + packages + [splitter, song_path, str(output_folder)],
            base + packages + [splitter, song_path, str(output_folder)]]


def run_split(song_path, output_folder, report):
    """Run the splitter, passing its progress to report(); try the next command if one fails."""
    last_problem = ""
    for command in split_commands(song_path, output_folder):
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        recent_lines = []
        for line in process.stdout:
            match = re.match(r"PROGRESS ([\d.]+)", line)
            if match:
                report(f"Splitting {int(float(match.group(1)) * 100)}%")
            else:
                recent_lines = (recent_lines + [line.strip()])[-6:]
                if "Downloading" in line or "Installed" in line:
                    report("Setting up (first time downloads about 1 GB)")
        if process.wait() == 0 and all((Path(output_folder) / f"{name}.wav").exists() for name in STEM_SOURCES):
            return
        last_problem = next((line for line in reversed(recent_lines) if line), "the splitter stopped")
    raise RuntimeError(last_problem)


def split_and_bake(song_path, data_root, report):
    """Split the song into stems (unless already split), then bake each stem."""
    folder = stems_folder(song_path, data_root)
    if not all((folder / f"{name}.wav").exists() for name in STEM_SOURCES):
        folder.mkdir(parents=True, exist_ok=True)
        run_split(song_path, folder, report)
    for stem_number, file_name in enumerate(STEM_SOURCES):
        report(f"Baking stems {stem_number + 1}/{len(STEM_SOURCES)}")
        audio_baker.bake_song(str(folder / f"{file_name}.wav"), Path(data_root) / "bakes")
