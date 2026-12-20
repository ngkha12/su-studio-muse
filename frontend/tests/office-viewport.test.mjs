import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BoxGeometry, Group, Mesh, OrthographicCamera, Raycaster, Vector3 } from 'three';
import {
  frameOffice,
  nextPan,
  nextTurn,
  officeAngle,
  officeZoom,
  turnLimit,
  panDistance,
} from '../src/dashboard/scene/viewport.js';
import { occupied, plan, teamSeat } from '../src/dashboard/scene/layout.js';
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
      for (const angle of [0, -0.34, 0.34, -0.52, 0.52, -0.76, 0.76, -0.95, 0.95]) {
        for (const zoom of [0.55, 0.72, 0.88, 1, 1.28, 1.72, 2.18, 3.65]) {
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

test('the three-quarter mobile view brings all five bots closer and leaves room for labels', () => {
  const camera = new OrthographicCamera();
  assert.ok(officeAngle > Math.PI / 6 && officeAngle < turnLimit(false));
  const seats = [[0, plan.chiefZ, 0], ...occupied.map(teamSeat)];
  for (const [width, height, fullscreen] of [[306, 268, false], [360, 316, false], [390, 844, true], [430, 932, true]]) {
    frameOffice(camera, width / height, officeAngle, officeZoom(width, fullscreen));
    assert.ok(camera.right < 14, 'previous front view spanned nearly 38 world units');
    for (const [x, z, heading] of seats) {
      const head = new Vector3(-0.18, 3.53, -0.64)
        .applyAxisAngle(new Vector3(0, 1, 0), heading)
        .add(new Vector3(x, 0.055, z))
        .project(camera);
      assert.ok((1 - Math.abs(head.x)) * width / 2 >= 25);
      assert.ok((1 - head.y) * height / 2 >= 26);
    }
  }
  assert.equal(officeZoom(1200, false), 1.4);
  assert.equal(officeZoom(1200, true), 1.55);
});

test('a single click from the centre reaches the end of either wing', () => {
  for (const direction of [-1, 1]) {
    const end = nextPan(0, direction);
    assert.equal(end, direction * panDistance);
    assert.equal(nextPan(end, direction), end);
    assert.equal(nextPan(end, -direction), 0);
  }
});

test('rotation stops after four normal or five fullscreen clicks in either direction', () => {
  for (const fullscreen of [false, true])
    for (const direction of [-1, 1]) {
      let angle = 0;
      for (let i = 0; i < (fullscreen ? 5 : 4); i++) {
        const next = nextTurn(angle, direction, fullscreen);
        assert.ok(Math.abs(next) > Math.abs(angle));
        angle = next;
      }
      assert.equal(angle, turnLimit(fullscreen) * direction);
      assert.equal(nextTurn(angle, direction, fullscreen), angle);
      for (let i = 0; i < (fullscreen ? 5 : 4); i++) angle = nextTurn(angle, -direction, fullscreen);
      assert.equal(angle, 0);
    }
});
