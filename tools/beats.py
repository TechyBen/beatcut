"""Beat grid + per-bar energy for a project's song (numpy only).

    python tools/beats.py <project folder>   -> analysis/beats.json, analysis/barmap.txt

Tempo: from the high (hi-hat) band of the drums stem if there is one, else of the mix. Hats usually tick a steady
8th grid even when the kick is broken (a plain kick autocorrelation can lock onto 2/3 of the tempo).
Downbeat: the 8th where the non-drum stems' notes start (or the mix's low band when there are no stems).
Bar 1 is the first downbeat; anything before it is pre-roll.
"""
import json, os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_audio, load_project  # noqa: E402

HOP, N = 120, 1024


def band_flux(a, sr, lo, hi):
    fr = np.lib.stride_tricks.sliding_window_view(a, N)[::HOP]
    sp = np.log1p(20 * np.abs(np.fft.rfft(fr * np.hanning(N), axis=1)))
    hz = np.fft.rfftfreq(N, 1 / sr)
    f = np.maximum(0, np.diff(sp[:, (hz >= lo) & (hz < hi)], axis=0)).sum(1)
    f = np.maximum(0, f - np.convolve(f, np.ones(80) / 80, "same"))
    return f, sr / HOP, N / 2 / sr


def comb(env, fps, t0, period, phase):
    ts = np.arange(phase, len(env) / fps, period)
    idx = np.round((ts - t0) * fps).astype(int)
    idx = idx[(idx >= 0) & (idx < len(env))]
    return env[idx].mean() if len(idx) else 0.0


def tempo(env, fps, t0, lo_bpm=80, hi_bpm=180):
    """Beat period (s) and 8th phase. Scores each beat period by its 8th-note comb, with half/double checks."""
    ac = np.correlate(env, env, "full")[len(env) - 1:]
    ac = ac / (ac[0] or 1)
    def a(sec):
        l = int(round(sec * fps))
        return ac[max(1, l - 2):l + 3].max() if l + 3 < len(ac) else 0
    best = None
    for bpm in np.arange(lo_bpm, hi_bpm, 0.5):
        beat = 60 / bpm
        s = a(beat / 2) + a(beat) + 0.5 * a(beat * 2) - 0.5 * a(beat * 0.75) - 0.5 * a(beat / 3)
        if best is None or s > best[0]:
            best = (s, beat)
    p8 = best[1] / 2
    fine = (0, p8, 0)
    for q in np.linspace(p8 * 0.985, p8 * 1.015, 301):
        for ph in np.linspace(0, q, 48, endpoint=False):
            s = comb(env, fps, t0, q, ph)
            if s > fine[0]:
                fine = (s, q, ph)
    return 2 * fine[1], fine[2]


def analyse(p):
    d = p["_dir"]
    song, sr = load_audio(os.path.join(d, p["song"]))
    dur = len(song) / sr
    stems = {name: os.path.join(d, path) for name, path in p["stems"].items()}
    drum_key = next((k for k in stems if "drum" in k.lower()), None)
    hat_src = load_audio(stems[drum_key])[0] if drum_key else song
    hats, fps, t0 = band_flux(hat_src, sr, 6000, 16000)
    beat, ph8 = tempo(hats, fps, t0)
    p8 = beat / 2

    others = [k for k in stems if k != drum_key]
    if others:
        lead = 0
        for k in others:
            f, _, _ = band_flux(load_audio(stems[k])[0], sr, 40, 8000)
            lead = lead + f / (f.mean() + 1e-9)
    else:
        lead, _, _ = band_flux(song, sr, 30, 150)
    scores = [comb(lead, fps, t0, 4 * beat, ph8 + k * p8) for k in range(8)]
    down = (ph8 + int(np.argmax(scores)) * p8) % (4 * beat)
    bar = 4 * beat
    bar_starts = list(np.arange(down, dur, bar))

    # per-bar energy: each stem, or the mix split into low / mid / high when there are no stems
    sources = {k: load_audio(v)[0] for k, v in stems.items()} if stems else None
    energy = {}
    if sources:
        for k, a in sources.items():
            energy[k] = [float(np.sqrt((a[int(t * sr):int((t + bar) * sr)] ** 2).mean())) for t in bar_starts]
    else:
        for k, lo, hi in (("low", 20, 200), ("mid", 200, 2500), ("high", 2500, 16000)):
            f, _, _ = band_flux(song, sr, lo, hi)
            energy[k] = [float(f[int((t - t0) * fps):int((t + bar - t0) * fps)].mean()) for t in bar_starts]

    out = dict(duration=dur, bpm=60 / beat, beat=beat, bar=bar, first_downbeat=float(down),
               bar_starts=[float(x) for x in bar_starts], beats=[float(x) for x in np.arange(down, dur, beat)],
               bar_energy=energy)
    os.makedirs(os.path.join(d, "analysis"), exist_ok=True)
    json.dump(out, open(os.path.join(d, "analysis", "beats.json"), "w"), indent=1)

    names = list(energy)
    peak = {k: max(energy[k]) or 1 for k in names}
    lines = [f"duration {dur:.2f}s  bpm {60 / beat:.3f}  bar {bar:.4f}s  first downbeat {down:.3f}s  bars {len(bar_starts)}",
             "bar  time   " + " ".join(f"{k[:5]:>5}" for k in names)]
    for i, t in enumerate(bar_starts):
        lines.append(f"{i + 1:3d} {t:6.2f}  " + " ".join(" " * 4 + " .:-=#"[min(5, int(6 * energy[k][i] / peak[k]))] for k in names))
    open(os.path.join(d, "analysis", "barmap.txt"), "w").write("\n".join(lines) + "\n")
    print(f"beats: {60 / beat:.2f} BPM, bar 1 at {down:.3f} s, {len(bar_starts)} bars ({'stems' if stems else 'mix only'})")
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    analyse(load_project(sys.argv[1]))
