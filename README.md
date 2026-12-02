# Prismatic

An audio visualizer studio. It runs **any pygame, matplotlib, turtle, or Pillow visualizer .py file**, reads its code to build
the sliders that actually do something, makes it react to your music, lets you add layers and effects with no code,
and exports MP4s.

Built on Linux (CachyOS, KDE) with Python, PySide6 / Qt Quick, and GPU shaders.
Designed and directed by abs0lute zer0 ([CodecsDiver](https://github.com/CodecsDiver)); the code was written with AI assistance (Claude).

## Start it

You need [uv](https://docs.astral.sh/uv/) (Python 3.11 or newer is fetched for you if missing).

```sh
git clone https://github.com/CodecsDiver/Prizmathic-AudioViz-Studio-.git prismatic
cd prismatic
```

Then, the first time only, run:

```sh
uv run main.py
```

uv creates the environment and installs everything listed in `pyproject.toml`. Keep the
`uv.lock` file. It pins the exact versions that were tested.

**Desktop icon (daily use, no terminal):** run this once:

```sh
./install_desktop_icon.sh
```

That puts **Prismatic** on your Desktop and in your app menu.
If the window won't open on an X11 session, install `xcb-util-cursor` (`sudo pacman -S xcb-util-cursor`).

## What's where

**Visualizer tab**
- **+** opens your file browser. Pick any pygame, matplotlib, turtle, or Pillow `.py` file and it starts in the window right away.
- The library holds 6 built-in audio-reactive visualizers (Polar Petals is the matplotlib one). Each has four
  parts the music drives separately, wired by default to Kick hits, Bass, Mids level, and Highs hits. Your own files are listed under them, tagged "yours".
- **Slower / Play-Pause / Faster / 1× / Restart** control the motion clock. Music is never slowed.
- **Sliders → Edit**: choose what each slider controls. The dropdown lists only settings the
  scanner found the file really using. Each one shows **live** (changes instantly) or
  **restart** (the visualizer reloads with the new value). You can also set your own min/max,
  add or remove sliders, or reset. Layouts save per file automatically.

**Audio Visualizer Editor tab**
- **Songs +** adds WAV/MP3 files. **Bake** analyses a song once, so the visuals lock to it exactly.
  Click a song to make it the one that plays.
- **Frequency wheel**: slices choose which frequencies the visualizer uses. Drag on an empty
  part of the ring to draw a slice. Drag a slice's white edge handles to resize it. Click to select.
  Rename it, type exact Hz, recolor, or delete it on the right.
- **Routing → Edit**: connect a slice to a live setting. *Amount* is how hard it pushes
  (negative pushes the other way). *Smooth* goes from snappy to slow swell.
  Each route listens in one of three ways (the button under the route; click to switch):
  **Hits** fires on sudden rises (kicks, snares, hats) and ignores held sounds like 808 tails.
  **Level** follows how loud the slice is (best for slow swells and color drift).
  **Steps** jumps to the next of 2-8 values on every hit (color swaps on the beat, cycling shapes).
  The button next to it counts: a Hits route can fire on **every hit, every 2nd, or every 4th**; a Steps route picks how many steps.
- Besides wheel slices, a route can listen to the song's **beat grid**: **Beat**, **Every 2 beats**, or **Bar** (every 4 beats).
  The tempo found in the bake shows next to the Routing title (♩ 120.0 BPM).
- **Sync** (top of the wheel) lines the visuals up with your speakers: visuals late → slide right, early → slide left.
- If the playing song isn't baked, a banner says so on the stage and the wheel, with a **Bake now** button.
  Songs baked before this version need one re-bake (the analysis changed).
- A small live preview shows the result while you edit.

**Code sidebar** (the **</> Code** button, top right): opens the running visualizer's code with Python highlighting.
**+ Open** any .py, **New** starts from a template, **Save** (Ctrl+S) writes the file, and **Save & Run** puts it on the stage.
**↶ ↷** (or Ctrl+Z / Ctrl+Shift+Z while typing) undo and redo your edits.
Saving the running file restarts it with your changes. **Colors** lets you edit every highlight color (preview live, Save keeps them).
UPPER_CASE settings get their own color, so you can spot what becomes a slider.

**Studio tab** (no code needed)
- **+ Add** a circle, ring, polygon, star, line, wave line, spectrum bars, **text**, **image** (logo or cover art),
  **gradient**, or **particles**. The layer list shows top to bottom; ▲ ▼ reorder, ◉ hides, × deletes.
  The bottom entry is your visualizer's own picture; **Stage** at the top holds the whole-picture effects.
- Select a layer to edit it on the right: position, size, thickness, rotation, spin, animation scale, color
  (click the swatch), and effects: blur, glow, wavy, ripple, chromatic split, kaleidoscope, hue shift, pixelate.
  Text layers get a text box and font list; image layers get **Choose image…**.
- **Layer settings**: opacity, **blend mode** (Normal, Add, Screen, Multiply), and **Behind the visualizer**.
  To see layers placed behind it, set the visualizer layer's blend to Add or Screen, or lower its opacity.
- **Mask**: show a layer only inside another layer's shape (hide the mask layer if you only want it as a mask).
- **Stage**: camera shake, zoom punch, and flash on the whole picture. Route Kick hits to them for impact.
- **Canvas** (bottom left of the stage): 16:9, 9:16 vertical, or 1:1 square. **Visualizer: fill / fit** chooses whether
  your visualizer covers the canvas (edges cropped) or shows whole.
- **↶ ↷** (or Ctrl+Z / Ctrl+Shift+Z on the Studio tab) undo and redo every Studio change, including the .py it writes.
- **Looks** (under the stage): type a name and **+ Save look** to snapshot every live slider. Click a look to load it.
- **Timeline**: **+ Marker here** puts the last look at the playhead (snapped to the beat). Drag markers to move them,
  click one to pick its look, its transition (**cut**, **fade**, or **flash**), and how long the transition lasts.
  **Find drops** finds the song's drops and puts a flash marker on each (using your look named "Drop").
  While the timeline switch is on, markers take over the sliders during playback and export; switch it off to tweak freely.
- Everything is written into your .py (between the `PRISMATIC STUDIO` marker lines) as normal settings like
  `RING_1_SIZE = 220`, so every Studio slider can also be routed to the music in the Audio Visualizer Editor.
  Looks, markers, and the canvas shape are saved in the same block. The file still runs on its own with its shapes
  (pygame files only; GPU effects, masks, and layers behind the visualizer only appear inside Prismatic).
- Sliders change things live and save into the .py when you let go. Your visualizer keeps running (no restart).

**Export MP4** (Studio stage or the Visualizer tab's transport bar)
- The video is your Studio canvas's size (1920x1080, 1080x1920 vertical, or 1080x1080 square). Pick frame rate (60 or 30),
  length, and where to save. Stage effects, looks, and timeline markers are all in the video.
- Prismatic renders every frame at its exact moment and never skips one, so the video is perfectly in sync with
  the song even if your computer is slow (it just takes longer). The song's original audio is added (without the EQ).

**Theme tab**: click a swatch or type a hex color. Everything previews live. **Save** keeps it, **Revert** undoes it, **Defaults** goes back to the original look.

**Audio controller (bottom, always visible)**: + Song, play/pause, seek, volume, balance
(double-click it to center), and **EQ** (5 bands). The EQ shapes what you hear only, never the visuals.

## Writing visualizers that work great with Prismatic

Any pygame file runs. matplotlib files run when they use `FuncAnimation` + `plt.show()`, a loop with `plt.pause()`, or a still figure + `plt.show()`.
The first matplotlib file you open can take a few seconds (matplotlib builds its font cache once).

**turtle** files run without a turtle window: Prismatic gives them a stand-in `turtle` that draws off-screen.
For animation, use `tracer(0)`, redraw, then `update()`, and repeat with `ontimer(draw_frame, 16)` or a loop.
Plain drawing (no tracer) shows as it draws and then stays on screen. Turtle's speed() is ignored (drawing is instant),
and clicks/keys aren't passed in. Supported: moving, turning, circle, dot, fill, colors, pen size, write, stamp, and screen setup.

**Pillow** files show a frame with `image.show()` or `image.save(...)` each frame (in a loop). While Prismatic runs the file,
saves don't write to disk; the picture goes to the stage instead. An animated save (`save_all=True, append_images=[...]`)
plays its frames on a loop. When the code finishes, its last picture stays on screen.

To get good sliders:
- Put settings at the top as `NAME = number` (one line each, assigned only once).
- Read them inside the code that runs every frame (the `while` loop, a `for` loop that shows frames, the functions they call,
  your `FuncAnimation` update function, or a turtle `ontimer` callback).
  That makes them **live**. If startup code reads a setting, it's a **restart** setting.
- Numbers the program changes itself (`angle += 1`) are state, not settings, so they never get sliders.

Optional extras (see `library/` for examples):
- `PRISMATIC_SPECTRUM = [0.0] * 32`: Prismatic fills this with 32 levels (low to high) every frame.
  Only frequencies inside your wheel slices come through.
- `PRISMATIC_PRESET = {...}`: the starting sliders, ranges, and audio routes for a file
  (each route: slice, target, amount, smoothing, mode "hits" or "level"). Raise its `"version"` to
  replace layouts people saved for an older version of the file.
- Give each visual part its own `PART = 0.0` setting (range 0-1) so different frequencies can drive different parts.

## Files

| File | Job |
| --- | --- |
| `main.py` | Starts the app |
| `Main.qml` | The whole interface |
| `bridge.py` | Connects the interface to everything below |
| `scanner.py` | Reads a .py file without running it: adapter, settings, live vs restart |
| `runner_common.py` | Shared by all adapters: virtual clock, frame file, messages from Prismatic |
| `pygame_runner.py` | pygame adapter: runs a pygame file hidden in its own process |
| `matplotlib_runner.py` | matplotlib adapter: drives FuncAnimation / plt.pause / still figures off-screen |
| `turtle_runner.py` | turtle adapter: a stand-in `turtle` module that draws off-screen with pygame |
| `pillow_runner.py` | Pillow adapter: show()/save() send frames; animated saves loop |
| `timeline.py` | Looks and timeline markers: which values apply at each moment, and the transitions |
| `frame_view.py` | Shows frames in the interface |
| `code_editor.py` | Python syntax highlighting for the code sidebar, the new-file template |
| `audio_player.py` | Song playback with EQ, volume, balance |
| `audio_baker.py` | Analyses songs into frequency data; finds the tempo, beats, bars, and drops |
| `routing.py` | Turns slices and beats into setting changes (hits, level, steps, every Nth hit) |
| `studio_elements.py` | Studio shapes: their settings, the code block written into your .py, standalone drawing |
| `exporter.py` | MP4 export: exact-time frame stepping, GPU render, ffmpeg encode |
| `shaders/` | The one-pass GPU effects shader (`.frag` source and compiled `.qsb`) |
| `settings.py` | Saves the theme, layouts, slices, songs, and mixer |
| `library/` | The built-in visualizers |
| `examples/` | A turtle and a Pillow example (open them with **+**) |

Settings live in `~/.config/abs0lute zer0/Prismatic/settings.json`; bakes in `~/.local/share/abs0lute zer0/Prismatic/bakes/`.

## Known limits of this prototype

- matplotlib, turtle, and Pillow draw on the CPU, so expect roughly 20-60 fps depending on how busy the picture is.
- The beat grid assumes a steady tempo. The first beat of each bar is guessed from where the kicks hit hardest;
  on songs with a kick on every beat it can land one beat off (Bar routes then fire a beat early or late).
- Drop detection looks for a big jump in low end and loudness after a quieter stretch. Check its markers by ear.
- Mouse and keyboard input are not passed into the visualizer.
- Visualizers that move a fixed amount per frame look choppier at very slow speeds (fewer frames are drawn).
- Settings written as `WIDTH, HEIGHT = 800, 450` (two on one line) are not detected yet.

## License

MIT. See [LICENSE](LICENSE).
