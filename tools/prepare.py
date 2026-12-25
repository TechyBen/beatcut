"""Prepare a project: split the video into scenes, extract frames, map the beats.

    python tools/prepare.py <project folder> [--force]

Reads <project>/project.json:
    {
      "title": "My video",
      "video": "source.mp4",                 # the footage to cut up
      "song": "music/song.wav",              # the track the edit follows
      "stems": {"drums": "...", "bass": "...", "vocals": "..."},   # optional, any names; drums helps the tempo
      "scene_threshold": 10                  # optional: cut sensitivity (ffmpeg scdet score)
    }
Writes scenes/scene_NN.mp4, frames/scene_NN/000.jpg..., scenes.json, analysis/beats.json, analysis/barmap.txt.
Steps that already have output are skipped unless --force.
"""
import json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ffmpeg_exe, load_project  # noqa: E402
import beats  # noqa: E402


def probe(video):
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", video], capture_output=True, text=True)
    m = re.search(r"Video:.*?, (\d+)x(\d+)[, ].*?([\d.]+) fps", r.stderr)
    if not m:
        raise SystemExit(f"can't read video info from {video}")
    return int(m.group(1)), int(m.group(2)), float(m.group(3))


def detect_cuts(video, threshold, min_frames):
    """Frame numbers where a new scene starts (scene-change score above threshold)."""
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", video, "-an", "-vf",
                        "scdet=threshold=0,metadata=print:file=-", "-f", "null", "-"],
                       capture_output=True, text=True)
    scores = [(int(f), float(s)) for f, s in re.findall(r"frame:(\d+).*?\n(?:.*\n)*?lavfi\.scd\.score=([\d.]+)", r.stdout)]
    cuts = []
    for f, s in scores:
        if s >= threshold and (not cuts or f - cuts[-1] >= min_frames) and f >= min_frames:
            cuts.append(f)
    total = max((f for f, _ in scores), default=0) + 1
    return cuts, total, scores


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if not args:
        sys.exit(__doc__)
    p = load_project(args[0])
    d = p["_dir"]
    ff = ffmpeg_exe()
    video = os.path.join(d, p["video"])
    scenes_json = os.path.join(d, "scenes.json")

    if force or not os.path.exists(scenes_json):
        W, H, fps = probe(video)
        cuts, total, scores = detect_cuts(video, p["scene_threshold"], int(p["min_scene_s"] * fps))
        bounds = [0] + cuts + [total]
        pad = 2 if len(bounds) - 1 < 100 else 3
        print(f"{len(bounds) - 1} scenes from {total} frames at {fps:g} fps ({W}x{H}), threshold {p['scene_threshold']}")
        os.makedirs(os.path.join(d, "scenes"), exist_ok=True)
        scenes = []
        for i in range(len(bounds) - 1):
            sid, a, b = i + 1, bounds[i], bounds[i + 1]
            name = f"scene_{sid:0{pad}d}"
            out = os.path.join(d, "scenes", name + ".mp4")
            subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-an", "-vf",
                            f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS",
                            "-c:v", "libx264", "-crf", "14", "-g", "12", "-pix_fmt", "yuv420p", out], check=True)
            scenes.append({"id": sid, "name": name, "start_frame": a, "frames": b - a})
        fpad = max(3, len(str(max(s["frames"] for s in scenes) - 1)))
        for s in scenes:
            s["frames_dir"] = f"frames/{s['name']}"
        json.dump({"fps": fps, "width": W, "height": H, "frame_pad": fpad, "scenes": scenes},
                  open(scenes_json, "w"), indent=1)
        force_frames = True
    else:
        force_frames = force
        print("scenes: already split (scenes.json)")

    info = json.load(open(scenes_json))
    for s in info["scenes"]:
        fd = os.path.join(d, s["frames_dir"])
        if not force_frames and os.path.isdir(fd) and len(os.listdir(fd)) >= s["frames"]:
            continue
        os.makedirs(fd, exist_ok=True)
        subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", os.path.join(d, "scenes", s["name"] + ".mp4"),
                        "-q:v", "3", "-start_number", "0", os.path.join(fd, f"%0{info['frame_pad']}d.jpg")], check=True)
    print(f"frames: {sum(s['frames'] for s in info['scenes'])} in frames/")

    if force or not os.path.exists(os.path.join(d, "analysis", "beats.json")):
        beats.analyse(p)
    else:
        print("beats: already mapped (analysis/beats.json)")

    for name, default in (("order.json", {"order": [s["id"] for s in info["scenes"]]}), ("timeline.json", {"settings": {}})):
        if not os.path.exists(os.path.join(d, name)):
            json.dump(default, open(os.path.join(d, name), "w"), indent=1)
    print(f"ready: python serve.py \"{d}\"")


if __name__ == "__main__":
    main()
