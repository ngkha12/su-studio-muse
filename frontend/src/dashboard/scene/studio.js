import { hallWall, roomEnd, wallTop, wallDepth } from './walls.js';
import * as T from 'three';
import { materials as m, plan, bankCenters } from './layout.js';
import { deskBank } from './wings.js';
import { collectInstances } from './finishes.js';

const { oak: wood, slate: walnut, linen, rust: clay, sage: moss, ink: black, brass } = m;
const amber = '!#ffdb93';

export function buildStudio(office, kit, plants, props, lamp) {
  const { group, box, ball, palette } = kit;
  const { plaster, ink } = palette;
  const slab = (...args) => box(office, ...args);
  const chair = (x, z, angle, color = clay) => props.studioChair(office, x, z, angle, color);
  const rug = (x, z, w, d) => slab(m.rug, x, 0.094, z, w, 0.056, d, 0.025);
  function bench(x, z, w, d, y = 1.3) {
    slab(black, x, y * 0.47, z, w * 0.67, y - 0.08, d * 0.62, 0.06);
    slab(brass, x, y - 0.175, z, w - 0.14, 0.055, d - 0.14);
    slab(wood, x, y - 0.08, z, w, 0.16, d, 0.075);
  }
  const { back, hallBack, hallFront, meeting, pantry, studio } = plan;
  function partition(x, from, to) {
    const z = (from + to) / 2;
    const base = 0.38;
    slab(plaster, x, (wallTop + base) / 2, z, wallDepth, wallTop - base, to - from);
    slab(ink, x, wallTop + 0.06, z, wallDepth, 0.12, to - from);
    slab(wood, x, base / 2, z, wallDepth, base, to - from);
  }
  // Solid centre pier for the clock. Picture windows flank the two built-ins.
  slab(plaster, 0, 2.15, -5.55, 25, 4.3, 0.3);
  slab(wood, 0, 4.39, -5.55, 39, 0.18, 0.36);
  for (const sign of [-1, 1]) {
    const x = sign * 15.95;
    slab(plaster, x, 0.61, -5.55, 7.1, 1.22, 0.3);
    for (let i = -2; i <= 2; i++) slab(ink, x + i * 1.74, 2.72, -5.53, 0.11, 3.24, 0.27);
    slab(wood, x, 1.22, -5.37, 7.14, 0.12, 0.52);
    slab('glass', x, 2.75, -5.52, 6.98, 3.04, 0.05);
    for (let j = 0; j < 9; j++) slab(wood, sign * (9.79 + j * 0.29), 2.18, -5.32, 0.152, 4.25, 0.2);
    partition(sign * studio, back, roomEnd);
    partition(sign * 34, back, roomEnd);
    slab(wood, sign * studio, 4.17, (hallBack + hallFront) / 2, 0.3, 0.28, hallFront - hallBack);
    for (const z of [hallBack, hallFront]) slab(brass, sign * studio, 2.09, z, 0.18, 4.06, 0.18);
  }

  // Same carcass, shelf heights, toe kick and brass pulls on both sides.
  function cabinet(x, awards) {
    const z = -4.65;
    slab(wood, x, 2.2, z - 0.58, 6.08, 4.08, 0.13);
    if (awards) {
      const accent = new T.PointLight(0xffcb88, kit.dark ? 4 : 2, 4.6);
      accent.position.set(x, 3.4, -2.95);
      office.add(accent);
    }
    for (const side of [-1, 1]) slab(wood, x + side * 3, 2.16, z, 0.12, 4.12, 1.22);
    for (const y of [0.2, 1.45, 2.82, 4.16]) slab(wood, x, y, z, 6.08, 0.13, 1.26);
    for (let i = 0; i < 4; i++) {
      const dx = x + (i - 1.5) * 1.47;
      slab(wood, dx, 0.83, z + 0.53, 1.435, 1.12, 0.14, 0.035);
      slab(brass, dx + (i % 2 ? -0.54 : 0.54), 0.95, z + 0.62, 0.055, 0.39, 0.06);
    }
    for (const y of [1.52, 2.89]) {
      slab('!#ffdfa8', x, y + 0.03, z + 0.51, 5.81, 0.034, 0.048);
      if (awards) continue;
      for (let i = 0; i < 24; i++) {
        const h = 0.54 + 0.45 * Math.abs(Math.cos(i * 6.9 + y));
        const dx = x - 2.73 + i * 0.235;
        slab(
          [linen, clay, moss, '#53616b', brass, walnut][(i * 7 + Math.floor(y)) % 6],
          dx,
          y + h / 2,
          z,
          0.21,
          h,
          0.66,
          0.018,
        );
        slab(brass, dx, y + 0.15, z + 0.34, 0.17, 0.028, 0.016);
      }
    }
    if (!awards) return;
    for (const [dx, scale] of [
      [-2.24, 1.33],
      [-1.08, 1.63],
      [0.09, 1.39],
    ])
      props.trophy(office, x + dx, 2.89, z + 0.18, scale, brass);
    props.certificate(x + 1.72, 3.32, z + 0.25, brass, true).scale.setScalar(0.82);
    for (const dx of [-2.08, -0.57]) props.certificate(x + dx, 1.99, z, brass).rotation.x = -0.12;
    ball(office, clay, x + 0.85, 1.91, z, 0.39, 0.44, 0.36);
    slab(clay, x + 0.85, 2.32, z, 0.27, 0.18, 0.27, 0.06);
    plants.deskSucculent(x + 2.14, z, 1.52).scale.setScalar(1.94);
  }
  cabinet(-7, false);
  cabinet(7, true);
  rug(0, -2.55, 6.33, 4.82);
  bench(0, plan.chiefZ + 1.04, 6.32, 2.2, 1.38);
  plants.deskSucculent(-2.43, -2.1, 1.38).scale.setScalar(1.55);
  props.deskPhone(office, 2.34, 1.38, -1.95, Math.PI);
  for (const x of [-3.54, 3.55]) lamp(x, -3.37, 0.84);
  bankCenters.forEach((x, i) => deskBank(office, kit, x, plan.deskZ, i));

  // Meeting table follows the long axis of the room.
  hallWall(office, box, meeting, -studio, -22.34, 2.88);
  rug(-26.75, 3, 10.95, 12.97);
  bench(-26.75, 3, 4.32, 8.92);
  for (const sign of [-1, 1]) {
    chair(-26.75, 3 + sign * 5.42, sign === 1 ? Math.PI : 0).scale.setScalar(1.25);
    for (const z of [0.12, 3, 5.88]) {
      chair(-26.75 + sign * 3.22, z, (-sign * Math.PI) / 2).scale.setScalar(1.25);
      slab(linen, -26.75 + sign * 1.44, 1.33, z, 0.78, 0.052, 0.97);
      slab(ink, -26.75 + sign * 1.55, 1.37, z, 0.04, 0.05, 0.62).rotation.y = 0.13;
    }
    plants.deskSucculent(-26.75, 3 + sign * 1.8, 1.31);
  }
  slab(ink, -26.75, 2.58, -5.23, 7.3, 3.12, 0.18, 0.06);
  slab('#203237', -26.75, 2.58, -5.11, 7.1, 2.96, 0.08);
  for (let i = 0; i < 7; i++) {
    const h = [0.56, 1.15, 0.85, 1.54, 1.25, 1.94, 2.28][i];
    slab(i === 6 ? amber : '#abc1ad', -29.45 + i * 0.9, 1.43 + h / 2, -5.03, 0.52, h, 0.07);
  }
  plants.fiddleTree(-32.21, -3.61);
  plants.monstera(-32.32, 10.62);
  lamp(-21.24, -3.79, 0.94);

  // A service corridor connects the two washrooms and the print room.
  // Build the service spine once between openings, not once per room.
  // All cross walls terminate at its inside face.
  const west = plan.services;
  const east = -38;
  const pitch = (roomEnd - back) / 3;
  const clearWidth = east - west - wallDepth;
  const middle = (west + east) / 2;
  partition(west, back, roomEnd);
  let start = back;
  for (let i = 0; i < 3; i++) {
    const z = back + i * pitch;
    if (i) slab(plaster, middle, 1.22, z, clearWidth, 2.44, wallDepth);
    partition(east, start, z + 2.01);
    start = z + pitch - 1.33;
    if (i === 2) {
      bench(-42.35, z + 1, 5.73, 1.2);
      for (let j = 0; j < 4; j++) slab(j % 2 ? m.sage : linen, -42.31, 1.34 + j * 0.08, z + 1, 1.35, 0.08, 0.84);
      for (const dx of [-46.46, -43.4]) {
        slab(m.floor, dx, 1.02, z + 3.48, 2.17, 1.92, 1.94, 0.1);
        slab(black, dx, 2.04, z + 3.48, 2.22, 0.12, 1.98);
        slab(linen, dx, 2.245, z + 3.48, 2.09, 0.29, 1.84, 0.07);
        for (const y of [0.57, 1.11, 1.65]) slab(ink, dx, y, z + 4.485, 1.26, 0.07, 0.06);
        slab('!#96cbd6', dx + 0.71, 2.09, z + 4.53, 0.43, 0.22, 0.07);
      }
      continue;
    }
    for (const dz of [1.41, 4.31]) {
      slab(linen, -47.44, 0.99, z + dz, 0.62, 1.46, 1.31, 0.07);
      ball(office, linen, -46.45, 0.61, z + dz, 0.83, 0.61, 0.62);
      ball(office, m.floor, -46.45, 1.1, z + dz, 0.56, 0.13, 0.38);
      slab(m.sage, -44.72, 1.37, z + dz, 0.14, 2.5, 2.53);
      slab(brass, -44.61, 1.28, z + dz + 0.84, 0.08, 0.12, 0.24);
    }
    slab(m.sage, -46.33, 1.39, z + 2.9, 3.17, 2.61, 0.13);
    bench(-41.15, z + 1.07, 4.27, 1.62);
    for (const x of [-42.17, -40.13]) {
      ball(office, linen, x, 1.34, z + 0.98, 0.83, 0.16, 0.57);
      slab(black, x, 1.68, z + 0.36, 0.09, 0.63, 0.09);
      slab(black, x, 2.04, z + 0.61, 0.11, 0.09, 0.61);
    }
    slab(i ? '#425469' : '#994b41', -37.85, 2.24, z + 1.22, 0.06, 1.25, 1.09);
    ball(office, linen, -37.76, 2.58, z + 1.22, 0.11);
    slab(linen, -37.76, 2.27, z + 1.22, 0.055, 0.37, 0.24);
    if (!i) slab(linen, -37.73, 2.12, z + 1.22, 0.055, 0.19, 0.43);
    for (const side of [-1, 1]) slab(linen, -37.78, 1.91, z + 1.22 + side * 0.09, 0.055, 0.27, 0.069);
  }
  partition(east, start, roomEnd);
  slab(plaster, middle, 0.6, hallBack, east - west, 1.2, wallDepth);
  slab(wood, middle, 1.26, hallBack, east - west, 0.12, wallDepth);
  partition(pantry + 4, back, roomEnd);
  plants.snakePlant(-36, -4);
  plants.fiddleTree(36, -3.88);
  // East pantry: stone worktops, walnut cupboards and brass pulls.
  hallWall(office, box, studio, pantry, 22.44, 2.88);
  const stone = '#ebe9dd';
  slab(m.jade, 27.9, 0.76, -4.41, 8.49, 1.43, 1.73);
  slab(stone, 27.9, 1.53, -4.39, 8.61, 0.17, 1.91, 0.055);
  for (let i = 0; i < 7; i++) {
    const x = 24.35 + i * 1.18;
    slab(m.jade, x, 0.81, -3.52, 1.14, 1.24, 0.12, 0.045);
    slab(brass, x, 1.22, -3.42, 0.41, 0.055, 0.07);
    slab(m.jade, x, 3.43, -4.94, 1.15, 1.36, 0.9, 0.055);
    slab(brass, x + 0.36, 3.16, -4.46, 0.045, 0.43, 0.07);
  }
  slab(amber, 27.89, 2.76, -4.47, 8.12, 0.045, 0.09);
  slab('#b0bcb9', 22.9, 1.96, -4.32, 1.75, 3.83, 1.93, 0.11);
  slab(ink, 22.9, 2.8, -3.34, 1.7, 0.042, 0.04);
  slab(ink, 23.56, 2.05, -3.31, 0.07, 0.94, 0.08);
  // Microwave, inset sink, mixer tap, hob and espresso machine.
  slab(ink, 24.71, 2.1, -4.44, 1.44, 0.93, 1.13, 0.05);
  slab(m.wall, 24.61, 2.12, -3.86, 1.01, 0.62, 0.055);
  slab(m.slate, 26.9, 1.63, -4.25, 1.67, 0.06, 1.09, 0.025);
  slab(ink, 26.9, 2.05, -4.92, 0.09, 0.92, 0.09);
  slab(ink, 26.9, 2.47, -4.64, 0.09, 0.09, 0.62);
  slab(black, 29.27, 1.65, -4.37, 1.95, 0.1, 1.21);
  for (const x of [28.82, 29.72]) ball(office, m.slate, x, 1.71, -4.37, 0.35, 0.025, 0.35);
  slab(m.ink, 31.3, 2.11, -4.43, 1.02, 1.04, 0.92, 0.09);
  slab(brass, 31.3, 2.32, -3.94, 0.87, 0.09, 0.1);
  slab(linen, 31.3, 1.82, -3.78, 0.34, 0.36, 0.34, 0.065);
  slab(wood, 25.34, 0.76, 1.91, 7.86, 1.42, 1.88);
  slab(stone, 25.34, 1.56, 1.91, 8.21, 0.2, 2.23, 0.08);
  for (const x of [22.94, 25.34, 27.74]) chair(x, 3.94, Math.PI);
  plants.deskSucculent(22.03, 1.94, 1.67);
  ball(office, wood, 29.54, 1.27, 8, 2.08, 0.092, 2.08);
  slab(ink, 29.54, 0.66, 8, 0.54, 1.21, 0.54);
  for (let i = 0; i < 4; i++) {
    const a = ((i + 0.5) * Math.PI) / 2;
    chair(29.54 + Math.sin(a) * 2.9, 8 + Math.cos(a) * 2.9, Math.PI + a);
    ball(office, linen, 29.54 + Math.sin(a) * 1.24, 1.37, 8 + Math.cos(a) * 1.24, 0.46, 0.04, 0.46);
  }
  plants.deskSucculent(29.54, 8, 1.38);
  for (const x of [24.8, 25.68, 26.56]) {
    ball(office, linen, x, 1.89, 2.18, 0.22, 0.24, 0.22);
    ball(office, wood, x, 2.11, 2.18, 0.145, 0.028, 0.145);
  }
  plants.fiddleTree(32.3, 1.7);
  lamp(32.61, 4.29, 0.86);
  // Chess sits on a diagonal with two small opposing chairs.
  const cx = -15.55,
    cz = 4.34;
  const oval = new T.CylinderGeometry(1, 1, 0.054, 40);
  kit.geometry.set('chess-rug', oval);
  const carpet = kit.mesh(office, oval, m.rug, cx, 0.094, cz);
  carpet.scale.set(3.07, 1, 3.77);
  carpet.rotation.y = 0.18;
  const chess = group(office, cx, 0, cz);
  chess.rotation.y = 0.2;
  box(chess, black, 0, 0.51, 0, 0.72, 1, 0.72);
  box(chess, brass, 0, 0.22, 0, 1.51, 0.14, 1.51, 0.06);
  box(chess, wood, 0, 0.97, 0, 2.68, 0.19, 2.68, 0.08);
  const board = group(chess, 0, 1.07, 0);
  for (let file = 0; file < 8; file++) {
    for (let rank = 0; rank < 8; rank++) {
      const x = (file - 3.5) * 0.29,
        z = (rank - 3.5) * 0.29;
      box(board, (file + rank) % 2 ? walnut : linen, x, 0.03, z, 0.29, 0.06, 0.29);
      if (rank > 1 && rank < 6) continue;
      const piece = rank === 1 || rank === 6 ? 'P' : 'RNBQKBNR'[file];
      const color = rank < 2 ? '#1c1b1a' : '#fff3cf';
      const h = { P: 0.17, R: 0.23, N: 0.24, B: 0.27, Q: 0.31, K: 0.34 }[piece];
      ball(board, color, x, 0.095, z, 0.109, 0.05, 0.109);
      ball(board, color, x, h / 2 + 0.092, z, 0.059, h / 2, 0.059);
      if (piece === 'R') box(board, color, x, h + 0.08, z, 0.17, 0.09, 0.17);
      else if (piece === 'N') box(board, color, x, h + 0.06, z, 0.11, 0.14, 0.21, 0.04).rotation.x = 0.5;
      else ball(board, color, x, h + 0.08, z, 0.084, piece === 'B' ? 0.115 : 0.08, 0.084);
      if (piece === 'K') {
        box(board, color, x, h + 0.19, z, 0.04, 0.18, 0.04);
        box(board, color, x, h + 0.21, z, 0.14, 0.04, 0.04);
      }
    }
  }
  chair(cx - 0.52, cz - 2.19, 0.29, m.leather).scale.setScalar(1.26);
  chair(cx + 0.63, cz + 2.27, Math.PI + 0.37, clay).scale.setScalar(1.26);
  lamp(-17.7, 6.43, 0.77);
  plants.fiddleTree(-17.45, -3.32);
  plants.monstera(-17.92, 1.36);
  plants.snakePlant(-13.68, 8.39);
  bench(-15.35, -3.99, 3.36, 1.1, 0.88);
  props.trophy(office, -15.86, 0.9, -4, 1.82, brass);
  plants.deskSucculent(-14.43, -4, 0.89);

  // The two lounge chairs turn toward a shared coffee table. A loose pouf
  // and the record console leave the west edge open to the aisle.
  function lounge(x, z, yaw, c) {
    const s = group(office, x, 0.13, z);
    s.rotation.y = yaw;
    box(s, wood, 0, 0.29, 0, 1.79, 0.45, 1.56, 0.12);
    box(s, c, 0, 0.94, -0.7, 1.98, 1.5, 0.53, 0.24);
    box(s, c, 0, 0.62, 0.11, 1.74, 0.5, 1.56, 0.21);
    for (const sign of [-1, 1]) box(s, c, sign * 0.91, 0.72, 0, 0.34, 0.98, 1.61, 0.15);
    box(s, c === clay ? linen : clay, 0.32, 1.18, -0.26, 0.79, 0.74, 0.35, 0.13).rotation.z = 0.21;
  }
  rug(15.9, 6.2, 6.23, 8.85).rotation.y = -0.064;
  lounge(17.86, 5.36, -1.13, clay);
  lounge(15.75, 9.16, -2.88, m.leather);
  ball(office, moss, 13.63, 0.56, 7.38, 0.82, 0.54, 0.82);
  ball(office, wood, 15.54, 0.91, 6.51, 1.18, 0.13, 1);
  slab(brass, 15.54, 0.51, 6.51, 0.43, 0.82, 0.43);
  plants.deskSucculent(15.95, 6.42, 1.03);
  slab(linen, 15.14, 1.065, 6.36, 0.6, 0.055, 0.81).rotation.y = 0.18;
  plants.fiddleTree(18.06, 1.4);
  plants.snakePlant(17.63, 10.71);
  plants.monstera(13.43, -3.81);
  lamp(18.37, 9.41, 0.86);
  const vinyl = group(office, 15.12, 0, 2.88);
  vinyl.rotation.y = -0.13;
  box(vinyl, walnut, 0, 0.69, 0, 2.18, 1.26, 2.01, 0.07);
  box(vinyl, wood, 0, 1.38, 0, 2.29, 0.21, 2.07, 0.08);
  for (const x of [-1.68, 1.68]) {
    box(vinyl, black, x, 1.13, 0, 0.87, 2.18, 1.33, 0.08);
    for (const y of [0.76, 1.66]) {
      ball(vinyl, walnut, x, y, 0.66, 0.35, 0.35, 0.06);
      ball(vinyl, ink, x, y, 0.71, 0.26, 0.26, 0.05);
      ball(vinyl, brass, x, y, 0.76, 0.09, 0.09, 0.04);
    }
  }
  for (let j = 0; j < 12; j++)
    box(vinyl, [linen, clay, black, moss][j % 4], 0.132 * j - 0.74, 0.69, 1.01, 0.1, 0.89, 0.07);
  const platter = group(vinyl, -0.1, 1.53, 0);
  ball(platter, '#101113', 0, 0, 0, 0.81, 0.071, 0.81);
  ball(platter, clay, 0, 0.076, 0, 0.29, 0.019, 0.29);
  ball(platter, amber, 0.15, 0.095, 0, 0.052, 0.01, 0.052);
  box(vinyl, brass, 0.63, 1.68, -0.27, 0.07, 0.08, 1.05).rotation.y = -0.35;
  ball(vinyl, black, 0.81, 1.65, -0.76, 0.14);
  return { vinyl, platter };
}

export function batchFurniture(studio, vinyl) {
  const batches = [];
  const sets = collectInstances(studio, vinyl);
  for (const { geometry, finish, parts } of sets) {
    if (parts.length < 2) continue;
    const batch = new T.InstancedMesh(geometry, finish, parts.length);
    batch.castShadow = batch.receiveShadow = true;
    parts.forEach((part, i) => {
      batch.setMatrixAt(i, part.matrixWorld);
      batch.setColorAt(i, part.material.color);
      part.removeFromParent();
    });
    studio.add(batch);
    batches.push(batch);
  }
  return () => {
    batches.forEach((batch) => batch.dispose());
    sets.forEach(({ finish }) => finish.dispose());
  };
}
