import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Group } from 'three';
import { buildStudio } from '../src/dashboard/scene/studio.js';
import { hallWall, wallTop } from '../src/dashboard/scene/walls.js';
import { plan } from '../src/dashboard/scene/layout.js';

test('corridor walls reach the top trim and retain a clear opening below the lintel', () => {
  for (const [left, right, door, width] of [
    [plan.meeting, -plan.studio, -22.34, 2.88],
    [plan.studio, plan.pantry, 22.44, 2.88],
    [-5, 5, 2.54, 2.28],
    [-5, 5, -2.85, 2.32],
  ]) {
    const pieces = [];
    hallWall(null, (_, color, x, y, z, w, h) => pieces.push({ x, y, w, h }), left, right, door, width);
    const solid = (x, y) => pieces.some((b) => Math.abs(b.x - x) < b.w / 2 && Math.abs(b.y - y) < b.h / 2);
    assert.ok(wallTop > 4);
    for (const y of [0.7, 2, 3.3]) {
      assert.ok(solid(left + 0.3, y) && solid(right - 0.3, y));
      for (const dx of [-0.9, 0, 0.9]) assert.ok(!solid(door + dx, y));
    }
    assert.ok(solid(door, wallTop - 0.2));
  }
});

test('print and washroom fixtures have no overlapping coplanar outside faces', () => {
  const boxes = [];
  const empty = () => new Group();
  function box(_, color, x, y, z, w, h, d) {
    if (x >= plan.services && x < -37.5) {
      boxes.push({ color, lo: [x - w / 2, y - h / 2, z - d / 2], hi: [x + w / 2, y + h / 2, z + d / 2] });
    }
    return empty();
  }
  const kit = { box, group: empty, mesh: empty, ball: empty, geometry: new Map(), palette: {} };
  const plants = { deskSucculent: empty, fiddleTree: empty, monstera: empty, snakePlant: empty };
  const props = { studioChair: empty, deskPhone: empty, trophy: empty, certificate: empty };
  buildStudio(new Group(), kit, plants, props, empty);
  assert.ok(boxes.length > 50);
  for (const [i, a] of boxes.entries())
    for (const b of boxes.slice(i + 1)) {
      for (const face of ['lo', 'hi'])
        for (let axis = 0; axis < 3; axis++) {
          if (Math.abs(a[face][axis] - b[face][axis]) > 1e-5) continue;
          const intersects = [0, 1, 2].every(
            (j) => j === axis || Math.min(a.hi[j], b.hi[j]) - Math.max(a.lo[j], b.lo[j]) > 1e-5,
          );
          assert.ok(!intersects, JSON.stringify({ a, b, axis, face }));
        }
    }
});
