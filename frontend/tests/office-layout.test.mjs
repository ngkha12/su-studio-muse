import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  bankCenters,
  seatsPerBank,
  occupied,
  plan,
  teamSeat,
  visibleModules,
} from '../src/dashboard/scene/layout.js';
import { frameOffice } from '../src/dashboard/scene/viewport.js';
import { OrthographicCamera, Vector3 } from 'three';

test('two banks of six face inwards, with four occupied seats and a separate Chief', () => {
  assert.equal(bankCenters.length, 2);
  assert.equal(seatsPerBank, 6);
  assert.equal(new Set(occupied).size, 4);
  assert.ok(occupied.every((i) => i >= 0 && i < 12));
  for (const [bank, centre] of bankCenters.entries()) {
    const rows = [];
    for (let i = 0; i < 6; i += 2) {
      const [west, z, facing] = teamSeat(bank * 6 + i);
      const [east, otherZ, opposite] = teamSeat(bank * 6 + i + 1);
      assert.equal(facing, Math.PI / 2);
      assert.equal(opposite, -Math.PI / 2);
      assert.equal(z, otherZ);
      assert.ok(west < centre && centre < east);
      rows.push(z);
    }
    assert.ok(rows[0] - plan.chiefZ >= 4);
    assert.ok(rows[1] - rows[0] >= 2.6 && rows[2] - rows[1] >= 2.6);
    assert.ok(plan.hallBack - rows[2] > 3);
  }
  assert.ok(teamSeat(6)[0] - teamSeat(1)[0] - 2.4 > 4);
  assert.ok(plan.hallFront - plan.hallBack >= 3.8);
});

test('repeated rooms and rows cover all visible bays while keeping a bounded pool', () => {
  for (const [origin, pitch, sign] of [
    [plan.services, plan.directorPitch, -1],
    [plan.pantry + 4, plan.deskPitch, 1],
  ]) {
    for (const pan of [-30000, -76, -34, -24, 0, 25, 80, 30000]) {
      const radius = 42;
      const { first, count } = visibleModules(pan, radius, origin, pitch, sign);
      assert.ok(count <= Math.ceil((2 * radius) / pitch) + 1);
      for (let x = pan - radius + 0.25; x < pan + radius; x += 0.5) {
        const i = Math.floor(((x - origin) * sign) / pitch);
        if (i >= 0) assert.ok(i >= first && i < first + count);
      }
    }
  }
});

test('clock pier and the centre of the team share the front-view axis', () => {
  const camera = new OrthographicCamera();
  frameOffice(camera, 390 / 844, 0, 1.4);
  assert.ok(Math.abs(new Vector3(0, 2.66, -5.28).project(camera).x) < 1e-8);
});
