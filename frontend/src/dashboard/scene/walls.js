import { materials as m, plan } from './layout.js';

// The hall-side walls have their own thickness. Side partitions meet the
// inside face and do not extend into the cornice or the door jambs.
export const wallDepth = 0.24;
export const wallTop = 4.24;
export const roomEnd = plan.hallBack - wallDepth / 2;

export function hallWall(parent, box, left, right, door, opening) {
  const wall = (color, x, y, width, height, depth, offset = 0) =>
    box(parent, color, x, y, plan.hallBack + offset, width, height, depth);
  const head = 3.48;
  const a = door - opening / 2;
  const b = door + opening / 2;
  const spans = [
    [left, a],
    [b, right],
  ];
  for (const [start, end] of spans) {
    const w = end - start;
    const x = (start + end) / 2;
    wall(m.wall, x, wallTop / 2, w, wallTop, wallDepth);
    wall(m.oak, x, 0.21, w, 0.3, 0.065, 0.1525);
    if (w < 3) continue;
    const light = end === a ? end - 1 : start + 1;
    wall(m.oak, light, 2.18, 0.58, 3.64, 0.065, 0.1525);
    wall(m.brass, light, 2.38, 0.24, 1.4, 0.09, 0.23);
    wall(m.linen, light, 2.38, 0.145, 1.22, 0.05, 0.3);
  }
  wall(m.wall, door, (wallTop + head) / 2, opening, wallTop - head, wallDepth);
  wall(m.ink, (left + right) / 2, wallTop + 0.06, right - left, 0.12, wallDepth);
  for (const x of [a, b]) wall(m.oak, x, head / 2, 0.135, head, 0.31);
  wall(m.brass, door, head, opening + 0.14, 0.095, 0.34);
}
