// beatcut: loads the open project's data from the server (/project/...), and saves edits back.
export const SANDBOX = new URLSearchParams(location.search).has('sandbox');

async function getJSON(u) { const r = await fetch(u); return r.ok ? r.json() : null; }

export async function loadProject() {
  const project = await getJSON('/project.json');
  const scenesInfo = await getJSON('/project/scenes.json');
  const grid = await getJSON('/project/analysis/beats.json');
  if (!scenesInfo || !grid) throw new Error('project not prepared: run tools/prepare.py on it');
  const scenes = new Map(scenesInfo.scenes.map(s => [s.id, s]));
  const allIds = scenesInfo.scenes.map(s => s.id);
  const o = (SANDBOX && await getJSON('/project/order_sandbox.json')) || await getJSON('/project/order.json');
  const order = (o && o.order ? o.order : allIds).filter(id => scenes.has(id));
  const tl = (SANDBOX && await getJSON('/project/timeline_sandbox.json')) || await getJSON('/project/timeline.json');
  return { project, info: scenesInfo, scenes, allIds, grid, order, settings: (tl && tl.settings) || {} };
}

export const sceneLabel = (info, id) => String(id).padStart(info.scenes.length < 100 ? 2 : 3, '0');
export const frameURL = (info, scenes, id, f) =>
  `/project/${scenes.get(id).frames_dir}/${String(f).padStart(info.frame_pad, '0')}.jpg`;
export const sceneVideoURL = (scenes, id) => `/project/scenes/${scenes.get(id).name}.mp4`;

export function save(name, data) {
  return fetch(`/save?name=${SANDBOX ? name + '_sandbox' : name}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...data, saved: new Date().toISOString() }),
  });
}
