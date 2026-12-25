"""Shared helpers: project config, ffmpeg, audio loading."""
import json, os, shutil, wave

import numpy as np


def load_project(path):
    """Read <project>/project.json. Paths inside it are relative to the project folder."""
    path = os.path.abspath(path)
    with open(os.path.join(path, "project.json"), encoding="utf-8") as f:
        p = json.load(f)
    p["_dir"] = path
    p.setdefault("stems", {})
    p.setdefault("scene_threshold", 10)
    p.setdefault("min_scene_s", 0.5)
    return p


def ffmpeg_exe():
    """ffmpeg from PATH, else the one bundled with the imageio-ffmpeg package."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise SystemExit("ffmpeg not found: install it, or `pip install imageio-ffmpeg`")


def load_audio(path):
    """Mono float32 samples and sample rate. WAV directly; anything else via ffmpeg."""
    if path.lower().endswith(".wav"):
        try:
            w = wave.open(path)
            sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
            if sw in (2, 4):
                dt = {2: np.int16, 4: np.int32}[sw]
                a = np.frombuffer(w.readframes(n), dt).astype(np.float32).reshape(-1, ch).mean(1) / np.iinfo(dt).max
                return a, sr
        except wave.Error:
            pass
    import subprocess
    sr = 48000
    raw = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32), sr
