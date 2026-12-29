# voxel-lyric-renderer

Code-rendered isometric **voxel lyric videos** in pure Python (Pillow + ffmpeg).
Every scene is drawn box-by-box in code — no game assets, no stock footage,
no copyrighted song. One literal scene per lyric line, with two consistent
characters (male/female distinguished by silhouette, not just colour) and
two-word pop-in captions timed to the voice track.

![Contact sheet](contact-sheet.png)

## Scenes in the example

1. Two homes with a dissolving golden bridge
2. A path lighting up towards home (cat at the door)
3. A pulsing voxel heart with a fading memory figure
4. A departing lit train, her silhouette in the window
5. Diverging silver/gold paths — the walk-away
6. Rooftop figure under a big voxel moon, easing rain

## Quick start

```bash
pip install Pillow          # plus ffmpeg on PATH
python3 render_voxel.py --stills                      # preview sheet first
python3 render_voxel.py --audio voice.wav --output out.mp4
```

Output is 1080×1920, 24 fps, H.264 + AAC, loudness-normalised, faststart,
with a generated soft piano bed mixed under your voice track.

## Make it yours

Edit the top of `render_voxel.py`:

- `STARTS` / `DURS` — when each line starts and how long it lasts
- `CHUNKS` — caption text per line (two words at a time reads best)
- `scene()` — the six scene builders; swap props, colours, characters

Only use audio and lyrics you have the rights to publish.

## Licence

MIT — see [LICENSE](LICENSE). Built for [clipvault.ae](https://www.youtube.com/@Clipvaultdotae)
animated explainers and Hindi shayari shorts.
