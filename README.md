# Prizmathic

An audio visualizer studio that runs on your own machine. Load a visualizer, drop in a song, tweak it with sliders, export an MP4.

## Why I made this

- I've been producing music for years (rap, hyperpop, phonk, deathcore, whatever I'm feeling)
- Every track needs visuals, and I could barely find anything besides vizzy.io
- Vizzy runs in the browser, so it runs rough, and exporting takes way too long
- So I built my own: runs locally, exports fast, and you never have to touch code unless you want to

## Get it running

- Install [uv](https://docs.astral.sh/uv/)
- Clone and start it:
  ```sh
  git clone https://github.com/CodecsDiver/Prizmathic-AudioViz-Studio-.git prismatic
  cd prismatic
  uv run main.py
  ```
- Want a desktop icon? Run once: `./install_desktop_icon.sh`
- Window won't open on X11? `sudo pacman -S xcb-util-cursor`

## What it does

**Visualizer tab**
- **+** opens any pygame, matplotlib, turtle, or Pillow `.py` file and starts it instantly
- 6 built-in audio-reactive visualizers ready to go
- Slower / Play / Pause / Faster / Restart (the music never slows down)
- Sliders get built from the code itself, so you only get ones that actually do something
- **Edit** to pick what each slider controls, set ranges, add or remove sliders

**Audio Visualizer Editor tab**
- Add WAV / MP3 songs and **Bake** them so the visuals lock to the track
- Frequency wheel: draw slices to pick which frequencies drive the visuals
- Routing: connect any slice to any setting
  - **Hits**: kicks, snares, hats (ignores 808 tails)
  - **Level**: follows how loud it is
  - **Steps**: jumps to the next value on every hit (color swaps on the beat)
  - Fire on every hit, every 2nd, or every 4th
- Beat grid: route to **Beat**, **Every 2 beats**, or **Bar**, with BPM detection
- **Sync** slider to line the visuals up with your speakers

**Studio tab** (no code)
- Add shapes, text, images, gradients, particles, spectrum bars
- Effects: blur, glow, wavy, ripple, chromatic split, kaleidoscope, hue shift, pixelate
- Blend modes, masks, layers behind the visualizer
- Stage effects: camera shake, zoom punch, flash
- Canvas: 16:9, 9:16 vertical, or 1:1 square
- **Looks**: save a vibe, load it back anytime
- **Timeline**: switch looks at any point in the song with cut / fade / flash transitions
- **Find drops**: auto-marks the drops in your track
- Undo / redo everything (Ctrl+Z / Ctrl+Shift+Z)
- Everything you make saves straight into the `.py` file

**Export**
- MP4 at your canvas size, 30 or 60 fps, with the song's audio
- Every frame lands exactly on time, so it's always in sync

**Code sidebar** (**</> Code**, top right)
- Edit the running visualizer's code with syntax highlighting
- Open, new, save (Ctrl+S), save & run, undo / redo
- Pick your own syntax colors

**Theme tab**
- Recolor the whole app, save it, revert, or go back to defaults

**Audio controller** (bottom bar)
- Play / pause, seek, volume, balance, 5-band EQ (EQ only changes what you hear)

## Making your own visualizers

- Put settings at the top as `NAME = number`
- Read them inside the code that runs every frame and they become live sliders
- Supports pygame, matplotlib, turtle, and Pillow
- Check `library/` and `examples/` for working examples

## Known limits

- matplotlib, turtle, and Pillow run on the CPU, so expect 20-60 fps
- Beat grid assumes a steady tempo; Bar routes can land a beat off on songs with a kick on every beat
- Check Find drops markers by ear
- Mouse and keyboard aren't passed into visualizers

## Credits

- Designed and directed by abs0lute zer0 ([CodecsDiver](https://github.com/CodecsDiver))
- Code written with AI assistance (Claude)

## License

- MIT. See [LICENSE](LICENSE)
