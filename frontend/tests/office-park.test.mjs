import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Group, Matrix4, Vector3 } from 'three';
import { createGarden } from '../src/dashboard/scene/garden.js';
import { createPond } from '../src/dashboard/scene/pond.js';
import { makeTile } from '../src/dashboard/scene/finishes.js';

test('koi swim above the bed, under the waves and inside both lobes of the pond', () => {
  const group = new Group();
  const pond = createPond(group, false);
  const [bed, water, fish] = group.children;
  const matrix = new Matrix4();
  const poly = pond.shore.getPoints(208);
  for (let time = 0; time < 50; time += 0.33) {
    pond.update(time);
    for (let i = 0; i < fish.count; i += 7) {
      fish.getMatrixAt(i, matrix);
      const { x, y, z } = new Vector3().setFromMatrixPosition(matrix);
      assert.ok(y > bed.position.y && y < water.position.y);
      let inside = false;
      for (let j = 1; j < poly.length; j++) {
        const a = poly[j - 1],
          b = poly[j];
        if (a.z > z !== b.z > z && x < a.x + ((z - a.z) * (b.x - a.x)) / (b.z - a.z)) inside = !inside;
      }
      assert.ok(inside, 'fish outside water at ' + [time, x, z]);
    }
    assert.equal(water.material.uniforms.time.value, time);
  }
  pond.dispose();
});
test('garden approaches reuse a bounded set of tiles, also after a long pan', () => {
  const root = new Group();
  const garden = createGarden(root, true);
  const park = root.children[0];
  const initial = park.children.length;
  for (let pan = -500; pan <= 500; pan += 14) {
    garden.cover(pan, 68);
    assert.ok(park.children.length - initial <= 3);
  }
  garden.dispose();
});
test('procedural finishes are small, deterministic and mipmapped', () => {
  for (const name of ['grain', 'cloth', 'lawn', 'gravel', 'floor']) {
    const a = makeTile(name),
      b = makeTile(name);
    assert.ok(a.image.width <= 512 && a.image.height <= 512 && a.generateMipmaps);
    assert.deepEqual(a.image.data, b.image.data);
    a.dispose();
    b.dispose();
  }
});
