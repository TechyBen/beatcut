# beatcut

Cut a video into its scenes and re-edit them to a song's beat: retime, reverse, scratch and loop each scene on the
bar grid, add mirrors, tiles and overlay blends, preview live with the music, and render to MP4.

![The sequencer: preview, beat strip, one line per scene, and the inspector for the selected scene](docs/sequencer.png)

## Setup

Python 3.10+ with `numpy` (and `imageio-ffmpeg` if ffmpeg isn't on your PATH):

    pip install -r requirements.txt

## A project

A project is a folder with a `project.json`, the footage and the song (stems optional):

```json
{
  "title": "My video",
  "video": "source.mp4",
  "song": "music/song.wav",
  "stems": { "drums": "music/drums.wav", "bass": "music/bass.wav", "vocals": "music/vocals.wav" }
}
```

Stems help: a drums stem sharpens the tempo, and the others place bar 1 and fill the energy strip.
Without them the mix is used. `scene_threshold` (default 10) sets how big a picture change counts as a cut.

Prepare it once (splits scenes, extracts frames, maps the beats), then open it:

    python tools/prepare.py path/to/project
    python serve.py path/to/project            # http://127.0.0.1:8231/

Project folders are never committed (`projects/` is ignored): they hold other people's footage and music.

## The pages

- **Explorer** (`/app/explorer/`): every scene as a card; drag to set the order, play it straight through.
- **Sequencer** (`/app/sequencer/`): the song plays and the picture follows its clock, so every change is on the beat.
  - One line per scene: order arrows, start, bars (with **match** = the clip's length at its speed), mode, **loop**
    (repeat this scene with its music while you tweak it) and chips summarising its effects.
  - Click a row for the **inspector**: pins (start/end on a bar.beat), cycle, speed (slow motion holds frames, fast
    skips them), in/out, flip, mirror, tiles, and an overlay scene with its own pattern, blend and amount.
  - Click the strip to jump to a beat and pick it; clicking a pin box then fills it in.
  - **Render** draws every frame with the preview's own code and encodes it with the song:
    `renders/render_vN.mp4` (never overwritten), plus the frames and a frame list (`render_vN.json`) for other tools.

Modes: fit (once, stretched to the scene), play (own speed, cut where the scene ends), loop, reverse, pingpong,
scratch (out and back each cycle, eased like a rubbed record).

Saved state lives in the project: `order.json`, `timeline.json`. Add `?sandbox` to a page's address to experiment
without touching them, and `?nomusic` to mute.

A hidden browser tab is throttled; for long renders keep the page visible, or drive a headless Chrome and call
`seq.render()` in the sequencer page.
