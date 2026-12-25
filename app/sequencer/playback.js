// beatcut: beat-locked playback mapping, shared by the sequencer preview and the render.
// A block plays one scene for `bars` bars. Within it, the clip section [inS, outS] (seconds into the clip)
// is driven by the song's beat position according to `mode`, repeating every `cycle` beats.
// `stretch` lengthens the clip itself: at 2 a 6 s clip becomes 12 s with every source frame
// held for 2 frames, and inS/outS are seconds in that stretched clip (0..clip length * stretch).
// Below 1 it shortens the clip by skipping frames: at 1/3 the clip is 2 s, every 3rd frame.

// Each block carries its scene's `frames` and `fps` (from scenes.json; not saved with the settings).
export const clipLength = block => block.frames / block.fps * (block.stretch || 1);
export const MODES = {
  fit:      'Forward once, stretched to the block',
  play:     'Forward at the clip\'s own speed; cut where the scene ends (holds the last frame if the scene is longer)',
  loop:     'Forward, restarting every cycle',
  reverse:  'Backward, restarting every cycle',
  pingpong: 'Forward one cycle, backward the next',
  scratch:  'Out and back within each cycle, eased like a rubbed record',
};

export function defaultBlock(scene, frames, fps) {
  return { scene, frames, fps, bars: 3, mode: 'fit', cycle: 4, inS: 0, outS: frames / fps, stretch: 1 };
}

// u = beats since the block started, B = block length in beats. Returns 0..1 through the clip section.
export function phase(block, u, B) {
  const C = block.cycle;
  const f = (((u % C) + C) % C) / C;
  switch (block.mode) {
    case 'loop': return f;
    case 'reverse': return 1 - f;
    case 'pingpong': return Math.floor(u / C) % 2 === 0 ? f : 1 - f;
    case 'scratch': return 0.5 - 0.5 * Math.cos(2 * Math.PI * f);
    default: return Math.min(1, Math.max(0, u / B));
  }
}

// Lay blocks end to end from bar 1. Returns [{block, startBeat, beats, filled, endPinned, conflict}]
// Beats count from bar 1 beat 1 = 0. Pins (absolute beats, or null):
//   pinStart: the block starts exactly there; the block before it grows/shrinks to fill up to it.
//   pinEnd:   the block's length becomes whatever ends it exactly there.
// A pin that can't be honoured (it would leave a block shorter than one beat) is clamped and flagged.
export function layout(blocks) {
  const out = [];
  let b = 0;
  blocks.forEach((block, i) => {
    let start = b, conflict = false;
    if (block.pinStart != null) {
      start = block.pinStart;
      const prev = out[i - 1];
      if (prev) {
        if (start < prev.startBeat + 1) { start = prev.startBeat + 1; conflict = true; }
        if (prev.endPinned && prev.startBeat + prev.beats !== start) prev.conflict = true;
        prev.beats = start - prev.startBeat;
        prev.filled = true;
      }
    }
    let beats = block.bars * 4, endPinned = false;
    if (block.pinEnd != null) {
      endPinned = true;
      beats = block.pinEnd - start;
      if (beats < 1) { beats = 1; conflict = true; }
    }
    out.push({ block, startBeat: start, beats, filled: false, endPinned, conflict });
    b = start + beats;
  });
  return out;
}

// bar.beat text <-> absolute beats (bar 1 beat 1 = 0)
export function parseBarBeat(s) {
  const m = String(s).trim().match(/^(\d+)(?:\.(\d+))?$/);
  if (!m) return null;
  const bar = +m[1], beat = m[2] ? +m[2] : 1;
  if (bar < 1 || beat < 1 || beat > 4) return null;
  return (bar - 1) * 4 + (beat - 1);
}
export function barBeatText(beats) {
  const whole = Math.round(beats * 1000) / 1000;
  const bar = Math.floor(whole / 4) + 1, beat = whole - (bar - 1) * 4 + 1;
  return `${bar}.${Number.isInteger(beat) ? beat : beat.toFixed(2)}`;
}

// Song time (s) -> {index, scene, frame}. Before bar 1 holds the first frame of the first block;
// after the last block holds its last frame.
export function frameAt(t, grid, laid) {
  if (!laid.length) return null;
  const beat = (t - grid.first_downbeat) / grid.beat;
  let i = laid.findIndex(L => beat < L.startBeat + L.beats);
  if (i < 0) i = laid.length - 1;
  const L = laid[i];
  const u = Math.min(L.beats, Math.max(0, beat - L.startBeat));
  let clipT;
  if (L.block.mode === 'play') {
    // real time through the (stretched) clip from in, stopping at out
    const span = L.block.outS - L.block.inS;
    clipT = L.block.inS + Math.sign(span) * Math.min(Math.abs(span), u * grid.beat);
  } else {
    const p = phase(L.block, u, L.beats);
    clipT = L.block.inS + p * (L.block.outS - L.block.inS);
  }
  const st = L.block.stretch || 1;
  // frame of the stretched clip, then the source frame it holds
  const N = L.block.frames, fps = L.block.fps;
  const vf = Math.min(N * st - 1, Math.max(0, Math.floor(clipT * fps + 1e-6)));
  const frame = Math.min(N - 1, Math.floor(vf / st + 1e-9));
  return { index: i, scene: L.block.scene, frame, vframe: vf, u };
}

// Speed against the stretched clip (1 = every held frame shown once) and against the original footage.
export function speedOf(block, grid, beats) {
  if (block.mode === 'play') return { stretched: 1, original: 1 / (block.stretch || 1) };
  const span = block.outS - block.inS;
  const secs = (block.mode === 'fit' ? beats : block.mode === 'scratch' ? block.cycle / 2 : block.cycle) * grid.beat;
  const v = span / secs;
  return { stretched: v, original: v / (block.stretch || 1) };
}
