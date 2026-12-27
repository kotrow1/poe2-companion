# PoE2 Companion

**[Русская версия](README.md)**

**An act helper for Path of Exile 2.** Shows above the game what to do in the current zone so you don't miss the
campaign's permanent bonuses: passive skill points, resistances, Spirit, Ascendancy points, and choices that
can't be changed later. For any class and build.

### [⬇ Download PoE2Companion.exe](https://github.com/kotrow1/poe2-companion/releases/latest/download/PoE2Companion.exe)
Windows 10/11 · free · no install · self-updating

## What it shows
- **Zone and act**, the area level and your level, with a warning when you're over- or underlevelled (XP penalty).
- **Zone tips:** bosses and their rewards, quest items, permanent choices and whether they can be changed.
- **The next zone** on the route.
- **Your own notes** for any zone — the ✎ button, kept between runs.
- **A run timer** with act splits compared to your best run.

## Stash value (beta)
The “Stash value” button: while that window is open, the program watches the screen. Open your stash and switch
tabs — each tab is counted automatically (a few seconds the first time, then instantly): which stacks, how many,
poe.ninja prices. Prices are shown right on the slots: each stack's value under it and the tab total under the panel
(“Prices on slots” checkbox). It never presses anything: the labels are click-through. Beta: tab snapshots are saved to `stash_debug` for debugging (can be turned off).

## How it works
The game itself writes to its log (`Client.txt` in the game's `logs` folder) which zone you entered, the area
level and level-ups. The program only reads that file and shows a window. **It never presses or clicks anything
in the game**, doesn't read game memory and doesn't change game files.

## Setup
Download `PoE2Companion.exe`, put it in its own folder and run it. If the log isn't found automatically, press
“Choose…” and pick `Client.txt` in the game folder (e.g. `…\steamapps\common\Path of Exile 2\logs\Client.txt`).
Drag the overlay with the mouse; lock, opacity and font size are in the program window.
Run the game windowed or borderless, otherwise the overlay can't show above it.

## Notes
- Tips for acts 1–4 and the interludes come from the early-access campaign and are being checked against 1.0.
  Acts 5–6 will be added after launch.
- English and Russian game clients are supported; the program's own language is in its settings.
- Game rules: GGG doesn't review or approve third-party tools; this program only reads the game log.
  Use it at your own risk.
