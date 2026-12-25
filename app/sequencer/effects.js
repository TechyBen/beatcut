// beatcut: per-scene picture effects, shared by the sequencer preview and the render.
// Order: flip -> mirror -> tiles. All canvas 2D, so the same code draws the preview and the final frames.

export const FLIPS = {
  none: 'none',
  h: 'left–right',
  v: 'upside-down',
  hv: 'both (180°)',
};

// Mirror: keep one part of the picture and reflect it over the rest.
export const MIRRORS = {
  none: 'none',
  left: 'left half → right',
  right: 'right half → left',
  top: 'top half → bottom',
  bottom: 'bottom half → top',
  quad: '4-way (top-left quarter)',
  d1up: 'diagonal ↘, keep upper-right',
  d1lo: 'diagonal ↘, keep lower-left',
  d2up: 'diagonal ↗, keep upper-left',
  d2lo: 'diagonal ↗, keep lower-right',
  wedge: '4-way diagonal (top wedge)',
};

export const TILES = { 1: '1', 2: '2×2', 3: '3×3', 4: '4×4', 8: '8×8' };

const scratch = new Map();
function buffer(name, W, H) {
  let c = scratch.get(name);
  if (!c) { c = document.createElement('canvas'); scratch.set(name, c); }
  if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
  return c;
}

// One reflection step on canvas `c`: clip to the region being replaced, draw c reflected into it.
// The reflections are affine maps of the frame, written as setTransform(a, b, c, d, e, f).
function reflect(c, kind) {
  const W = c.width, H = c.height, g = c.getContext('2d');
  const src = buffer('reflect-src', W, H);
  const sg = src.getContext('2d');
  sg.setTransform(1, 0, 0, 1, 0, 0); sg.clearRect(0, 0, W, H); sg.drawImage(c, 0, 0);
  const R = {
    // [clip polygon (the part replaced), transform]
    left:   [[[W / 2, 0], [W, 0], [W, H], [W / 2, H]], [-1, 0, 0, 1, W, 0]],
    right:  [[[0, 0], [W / 2, 0], [W / 2, H], [0, H]], [-1, 0, 0, 1, W, 0]],
    top:    [[[0, H / 2], [W, H / 2], [W, H], [0, H]], [1, 0, 0, -1, 0, H]],
    bottom: [[[0, 0], [W, 0], [W, H / 2], [0, H / 2]], [1, 0, 0, -1, 0, H]],
    // diagonal ↘ runs (0,0)-(W,H): (x,y) -> (y*W/H, x*H/W)
    d1up:   [[[0, 0], [0, H], [W, H]], [0, H / W, W / H, 0, 0, 0]],
    d1lo:   [[[0, 0], [W, 0], [W, H]], [0, H / W, W / H, 0, 0, 0]],
    // diagonal ↗ runs (0,H)-(W,0): (x,y) -> (W - y*W/H, H - x*H/W)
    d2up:   [[[W, 0], [W, H], [0, H]], [0, -H / W, -W / H, 0, W, H]],
    d2lo:   [[[0, 0], [W, 0], [0, H]], [0, -H / W, -W / H, 0, W, H]],
  }[kind];
  const [poly, m] = R;
  g.save();
  g.beginPath(); poly.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath(); g.clip();
  g.setTransform(...m);
  g.drawImage(src, 0, 0);
  g.restore();
}

// Where an overlay scene shows: alternating parts of the frame.
export const SHOWS = {
  all: 'whole frame',
  checker: 'checker',
  cols: 'columns',
  rows: 'rows',
  right: 'right half',
  bottom: 'bottom half',
  d1: 'diagonal ↘, lower-left',
  d2: 'diagonal ↗, lower-right',
};

// How the overlay combines with the base (canvas composite operations).
export const BLENDS = {
  'source-over': 'normal (fade)',
  screen: 'screen',
  multiply: 'multiply',
  lighter: 'add',
  difference: 'difference',
  exclusion: 'exclusion',
  overlay: 'overlay',
  'soft-light': 'soft light',
  'hard-light': 'hard light',
  lighten: 'lighten',
  darken: 'darken',
  'color-dodge': 'colour dodge',
  'color-burn': 'colour burn',
  hue: 'hue',
  color: 'colour',
  luminosity: 'luminosity',
};
// Overlay amount in percent; whole-frame overlays default to half, pattern overlays to full.
export const ovAmount = block => block.ovAmount ?? ((block.ovShow || 'checker') === 'all' ? 50 : 100);

// Draw `img` into ctx (W x H) with one layer's flip / mirror / tiles.
function drawLayer(ctx, img, fx, W, H) {
  const flip = fx.flip || 'none', mirror = fx.mirror || 'none', tiles = +(fx.tiles || 1);
  if (flip === 'none' && mirror === 'none' && tiles === 1) { ctx.drawImage(img, 0, 0, W, H); return; }
  const a = buffer('fx', W, H), g = a.getContext('2d');
  g.setTransform(flip.includes('h') ? -1 : 1, 0, 0, flip.includes('v') ? -1 : 1, flip.includes('h') ? W : 0, flip.includes('v') ? H : 0);
  g.drawImage(img, 0, 0, W, H);
  g.setTransform(1, 0, 0, 1, 0, 0);
  const steps = { quad: ['left', 'top'], wedge: ['d1up', 'd2up'] }[mirror] || (mirror === 'none' ? [] : [mirror]);
  steps.forEach(s => reflect(a, s));
  if (tiles === 1) { ctx.drawImage(a, 0, 0, W, H); return; }
  const tw = W / tiles, th = H / tiles;
  for (let j = 0; j < tiles; j++) for (let i = 0; i < tiles; i++) ctx.drawImage(a, i * tw, j * th, tw, th);
}

// Clip path for an overlay pattern. Grid patterns use the base scene's tile grid (at least 2).
function showPath(g, show, W, H, n) {
  g.beginPath();
  const cw = W / n, ch = H / n;
  if (show === 'all') {
    g.rect(0, 0, W, H);
  } else if (show === 'checker' || show === 'cols' || show === 'rows') {
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      const on = show === 'checker' ? (i + j) % 2 === 1 : show === 'cols' ? i % 2 === 1 : j % 2 === 1;
      if (on) g.rect(i * cw, j * ch, cw, ch);
    }
  } else {
    const poly = {
      right: [[W / 2, 0], [W, 0], [W, H], [W / 2, H]],
      bottom: [[0, H / 2], [W, H / 2], [W, H], [0, H]],
      d1: [[0, 0], [0, H], [W, H]],
      d2: [[W, 0], [W, H], [0, H]],
    }[show];
    poly.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y));
    g.closePath();
  }
}

// Draw a scene's frame: the base layer, then (if set) the overlay scene in its pattern.
// block: flip/mirror/tiles for the base; ov (scene number), ovShow, ovFlip, ovMirror, ovTiles, ovBlend, ovAmount (%).
export function drawFrame(ctx, img, block, W, H, ovImg) {
  drawLayer(ctx, img, block, W, H);
  if (!block.ov || !ovImg) return;
  const o = buffer('ov', W, H), og = o.getContext('2d');
  og.setTransform(1, 0, 0, 1, 0, 0);
  drawLayer(og, ovImg, { flip: block.ovFlip, mirror: block.ovMirror, tiles: block.ovTiles }, W, H);
  ctx.save();
  showPath(ctx, block.ovShow || 'checker', W, H, Math.max(2, +(block.tiles || 1)));
  ctx.clip();
  ctx.globalCompositeOperation = block.ovBlend || 'source-over';
  ctx.globalAlpha = Math.min(1, Math.max(0, ovAmount(block) / 100));
  ctx.drawImage(o, 0, 0);
  ctx.restore();
}
