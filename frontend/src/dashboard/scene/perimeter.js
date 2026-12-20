import { plan, materials as m } from './layout.js';
import * as T from 'three';
import { makeTile } from './finishes.js';

export function createPerimeter(office, kit) {
  const {
    box,
    palette: { plaster, ink },
  } = kit;
  const plane = new T.PlaneGeometry();
  const surfaces = [];
  function surface(color, y, kind) {
    const map = kind ? makeTile(kind) : null;
    const sheet = new T.Mesh(plane, new T.MeshStandardMaterial({ color, map, roughness: 0.84 }));
    sheet.rotation.x = -Math.PI / 2;
    sheet.position.y = y;
    sheet.receiveShadow = true;
    office.add(sheet);
    surfaces.push(sheet);
    return sheet;
  }
  const floor = surface(m.wall, 0.06, 'floor');
  const lawn = surface('#88a565', 0.056, 'lawn');
  const halls = [-1, 1].map((side) => {
    const wall = kit.group(office, 0, 0, 0);
    box(wall, plaster, 0, 2.13, -5.55, 1, 4.3, 0.3);
    box(wall, ink, 0, 0.23, -5.35, 1, 0.3, 0.14);
    return { wall, side, hall: surface(m.floor, 0.072), stripes: [surface(m.brass, 0.08), surface(m.brass, 0.08)] };
  });
  let radius = 0;
  function cover(viewRadius, pan = 0) {
    const needed = viewRadius + Math.abs(pan);
    if (needed <= radius) return;
    radius = Math.max(60, Math.ceil(needed / 24) * 24);
    function stretch(sheet, x, width, start, end, unit) {
      sheet.scale.set(width, end - start, 1);
      sheet.position.set(x, sheet.position.y, (end + start) / 2);
      if (unit) sheet.material.map.repeat.set(width / unit, (end - start) / unit);
    }
    stretch(floor, 0, 2 * radius, -6, plan.garden, 3);
    stretch(lawn, 0, 2 * radius, plan.garden, radius, 12);
    for (const { wall, side, hall, stripes } of halls) {
      const w = radius - plan.studio,
        x = side * (plan.studio + w / 2);
      wall.scale.x = w;
      wall.position.x = x;
      stretch(hall, x, w, plan.hallBack, plan.hallFront);
      stripes.forEach((stripe, i) => {
        const z = i ? plan.hallFront - 0.32 : plan.hallBack + 0.32;
        stretch(stripe, x, w, z - 0.029, z + 0.029);
      });
    }
  }
  function dispose() {
    plane.dispose();
    surfaces.forEach(({ material }) => {
      material.map?.dispose();
      material.dispose();
    });
  }
  return { cover, dispose };
}
