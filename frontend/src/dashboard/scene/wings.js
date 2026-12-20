import { hallWall, roomEnd, wallDepth, wallTop } from './walls.js';
import { collectInstances } from './finishes.js';
import * as T from 'three';
import { materials as m, occupied, localSeat, seatsPerBank, plan, visibleModules } from './layout.js';

export function deskBank(parent, kit, x, z, bank = null) {
  const { group, box, ball } = kit;
  const base = group(parent, x, 0, z);
  box(base, m.rug, 0, 0.093, 0, 6.72, 0.06, 9.1, 0.03);
  box(base, m.ink, 0, 0.71, 0, 0.6, 1.23, 8.18);
  box(base, m.oak, 0, 1.3, 0, 3.54, 0.16, 8.58, 0.07);
  box(base, m.ink, 0, 1.39, 0, 0.18, 0.04, 8.24);
  for (const dz of [-3.85, 3.85]) box(base, m.ink, 0, 0.68, dz, 3.19, 1.25, 0.17);
  for (let j = 0; j < seatsPerBank; j++) {
    if (bank !== null && occupied.includes(bank * seatsPerBank + j)) continue;
    const [sx, sz, yaw] = localSeat(j);
    const seat = group(base, sx, 0, sz);
    seat.rotation.y = yaw;
    box(seat, m.ink, 0, 0.42, -0.65, 0.19, 0.74, 0.19);
    ball(seat, m.ink, 0, 0.16, -0.65, 0.48, 0.065, 0.48);
    box(seat, m.leather, 0, 0.81, -0.65, 1.08, 0.22, 0.95, 0.09);
    box(seat, m.leather, 0, 1.29, -1.05, 1.08, 1.06, 0.21, 0.1);
    box(seat, m.ink, 0, 1.63, 1.26, 0.12, 0.53, 0.12);
    box(seat, m.ink, 0, 1.99, 1.26, 1.42, 0.88, 0.12, 0.045);
    box(seat, '#121e25', 0, 2, 1.19, 1.29, 0.75, 0.03);
    box(seat, m.slate, 0, 1.42, 0.6, 1.17, 0.06, 0.37);
    ball(seat, m.ink, 0.83, 1.435, 0.55, 0.105, 0.08, 0.14);
  }
  ball(base, m.linen, 0, 1.53, 3.83, 0.28, 0.21, 0.28);
  ball(base, '#568766', 0, 1.8, 3.83, 0.36, 0.26, 0.36);
}

// Bake one module per wing. Reuse the same GPU buffers as the camera travels,
// moving only the instances in the visible range, including one spare bay.
function repeat(office, template, start, pitch, sign) {
  const shapes = collectInstances(template);
  const batches = [];
  let previousFirst, previousCount;
  const matrix = new T.Matrix4();
  function update(pan, radius) {
    const { first, count } = visibleModules(pan, radius + pitch, start, pitch, sign);
    if (first === previousFirst && count === previousCount) return;
    let b = 0;
    for (const { geometry: shape, finish: material, parts } of shapes) {
      const size = count * parts.length;
      let batch = batches[b];
      if (size && (!batch || batch.instanceMatrix.count < size)) {
        batch?.removeFromParent();
        batch?.dispose();
        batch = batches[b] = new T.InstancedMesh(shape, material, Math.max(12 * parts.length, size * 2));
        office.add(batch);
      }
      b++;
      if (!batch) continue;
      batch.visible = count > 0;
      batch.position.x = start + sign * (first + 0.5) * pitch;
      if (size === batch.count && batch.instanceColor) continue;
      batch.count = size;
      for (let j = 0; j < size; j++) {
        const part = parts[j % parts.length];
        matrix.copy(part.matrixWorld);
        matrix.elements[12] += sign * pitch * Math.floor(j / parts.length);
        batch.setMatrixAt(j, matrix);
        batch.setColorAt(j, part.material.color);
      }
      batch.instanceMatrix.needsUpdate = true;
      if (batch.instanceColor) batch.instanceColor.needsUpdate = true;
      batch.computeBoundingSphere();
    }
    previousFirst = first;
    previousCount = count;
  }
  return {
    update,
    dispose() {
      for (const batch of batches) batch.dispose();
      shapes.forEach(({ finish }) => finish.dispose());
    },
  };
}

export function createWings(office, kit) {
  const { box, ball } = kit;
  const directors = new T.Group();
  const offices = new T.Group();

  function pictureWindow(root, width) {
    box(root, m.ink, 0, 2.65, -5.33, width, 2.9, 0.11);
    box(root, kit.dark ? '#394f64' : '#abd4da', 0, 2.65, -5.25, width - 0.21, 2.69, 0.07);
    for (const side of [-1, 1]) box(root, m.ink, (side * width) / 6, 2.65, -5.17, 0.075, 2.7, 0.1);
    box(root, m.oak, 0, 1.26, -5.12, width + 0.18, 0.11, 0.56);
    box(root, m.jade, width / 2 - 0.68, 1.54, -5.05, 0.46, 0.45, 0.46);
    ball(root, m.sage, width / 2 - 0.68, 1.98, -5.05, 0.41, 0.46, 0.38);
  }
  pictureWindow(directors, 6.32);
  pictureWindow(offices, 6.98);
  function director(root, z) {
    const wall = (...args) => box(root, ...args);
    const depth = roomEnd - plan.back;
    const half = plan.directorPitch / 2;
    wall(m.wall, -half, wallTop / 2, z, wallDepth, wallTop, depth);
    wall(m.ink, -half, wallTop + 0.06, z, wallDepth, 0.12, depth);
    hallWall(root, box, -half, half, 2.54, 2.28);
    wall(m.rug, 0, 0.09, z, 7.5, 0.055, 6.4);
    wall(m.ink, -0.62, 0.69, z, 3.6, 1.22, 1.63);
    wall(m.oak, -0.62, 1.35, z, 4.3, 0.16, 2.12, 0.06);
    wall(m.ink, -0.6, 1.7, z, 0.13, 0.48, 0.14);
    wall(m.ink, -0.6, 2.02, z, 1.73, 0.89, 0.13, 0.04);
    wall(m.ink, -0.6, 1.46, z - 0.68, 1.44, 0.055, 0.44);
    wall(m.brass, -2.16, 1.7, z, 0.06, 0.66, 0.06);
    ball(root, m.linen, -2.16, 2.08, z, 0.34, 0.31, 0.34);
    wall(m.linen, 0.82, 1.47, z + 0.32, 0.77, 0.07, 0.55);
    for (const [x, dir] of [
      [-0.6, -1],
      [-1.79, 1],
      [0.55, 1],
    ]) {
      const color = dir < 0 ? m.jade : m.sage;
      wall(m.ink, x, 0.48, z + dir * 2.03, 0.27, 0.87, 0.27);
      wall(color, x, 0.84, z + dir * 2.03, 1.22, 0.3, 1.12, 0.12);
      wall(color, x, 1.32, z + dir * 2.5, 1.22, dir < 0 ? 1.63 : 1.13, 0.22, 0.1);
    }
    wall(m.wall, 3.64, 0.7, z, 1.22, 1.33, 3.95);
    wall(m.linen, 3.64, 1.38, z, 1.25, 0.12, 4);
    ball(root, m.jade, 3.65, 1.75, z + 1.28, 0.48, 0.43, 0.48);
    wall(m.ink, -3.78, 0.62, z - 2.45, 1, 1.2, 1);
    ball(root, m.sage, -3.78, 1.94, z - 2.45, 0.84, 1.12, 0.84);
  }
  director(directors, (plan.back + roomEnd) / 2);
  // The repeated office stays open between rows, with a door to each bay.
  hallWall(offices, box, -plan.deskPitch / 2, plan.deskPitch / 2, -2.85, 2.32);
  deskBank(offices, kit, 0, plan.deskZ);
  box(offices, m.oak, 0, 0.7, -3.97, 5.6, 1.24, 1.1);
  for (const x of [-1.95, 0, 1.95]) box(offices, m.brass, x, 1.15, -3.39, 0.48, 0.055, 0.08);
  for (const x of [-3.65, 3.65]) {
    box(offices, m.ink, x, 0.52, -3.84, 0.85, 1, 0.85);
    ball(offices, m.sage, x, 1.63, -3.84, 0.72, 0.94, 0.68);
  }
  const modules = [
    repeat(office, directors, plan.services, plan.directorPitch, -1),
    repeat(office, offices, plan.pantry + 4, plan.deskPitch, 1),
  ];
  return {
    update: (pan, radius) => modules.forEach((module) => module.update(pan, radius)),
    dispose: () => modules.forEach((module) => module.dispose()),
  };
}
