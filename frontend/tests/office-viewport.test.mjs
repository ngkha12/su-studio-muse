import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BoxGeometry, Group, Mesh, OrthographicCamera, Raycaster, Vector3 } from 'three';
import { frameOffice } from '../src/dashboard/scene/viewport.js';
import { createPerimeter } from '../src/dashboard/scene/perimeter.js';

test('foreground covers the entire bottom edge through rotation, zoom and resize', () => {
  const camera = new OrthographicCamera();
  const ray = new Raycaster();
  const office = new Group();
  const perimeter = createPerimeter(
    office,
    {
      box(parent, color, x, y, z, width, height, depth) {
        const wall = new Mesh(new BoxGeometry(width, height, depth));
        wall.position.set(x, y, z);
        parent.add(wall);
      },
      group(parent) {
        const wing = new Group();
        parent.add(wing);
        return wing;
      },
      palette: {},
    },
    true,
  );
  // In ultrawide views a lower corner can land on the extended back wall.
  const surfaces = office.children.filter((mesh) => !mesh.isInstancedMesh);
  for (const garden of [0, 1])
    for (const aspect of [1.14, 390 / 844, 360 / 915, 16 / 9, 32 / 9, 1 / 4]) {
      for (const angle of [0, -0.34, 0.34, -0.52, 0.52]) {
        for (const zoom of [0.72, 1, 1.28, 1.72, 2.18, 3.65]) {
          perimeter.cover(frameOffice(camera, aspect, angle, zoom, 0, garden));
          office.updateMatrixWorld();
          for (const x of [-1, 0, 1]) {
            ray.setFromCamera({ x, y: -1 }, camera);
            const [hit] = ray.intersectObjects(surfaces);
            assert.ok(hit, JSON.stringify({ aspect, angle, zoom, x }));
            const depth = hit.point.project(camera).z;
            assert.ok(depth > -1 && depth < 1, 'floor must be inside the clipping planes');
          }
          const target = new Vector3(0, 1.7, garden ? 31.6 : 5.45).project(camera);
          if (garden || (aspect >= 1.18 && zoom <= 1.75))
            assert.ok(Math.hypot(target.x, target.y) < 1e-8, 'camera target stays centred');
        }
      }
    }
  perimeter.dispose();
});
