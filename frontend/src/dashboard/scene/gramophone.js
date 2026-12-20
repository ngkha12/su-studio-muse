import * as T from 'three';
import { materials as m } from './layout.js';

// Fluted bell, with a rolled lip following the scallops of the brass sheet.
function hornGeometry() {
  const vertices = [],
    colors = [],
    indices = [],
    rim = [];
  const profile = [
    [0, 0.111, 0x321a09],
    [0.32, 0.158, 0x693207],
    [0.63, 0.233, 0xa85d17],
    [0.92, 0.38, 0xd69136],
    [1.17, 0.62, 0xe8aa4c],
    [1.32, 0.87, 0xffcf72],
    [1.4, 1.07, 0xeeb04d],
  ];
  const count = 80;
  profile.forEach(([length, radius, color], row) => {
    for (let j = 0; j < count; j++) {
      const theta = (2 * Math.PI * j) / count;
      const petal = 0.5 - 0.5 * Math.cos(theta * 10);
      const flare = radius * (1 + 0.094 * petal * radius);
      const point = new T.Vector3(
        flare * Math.cos(theta),
        flare * Math.sin(theta),
        length + 0.105 * petal * radius,
      );
      vertices.push(...point.toArray());
      colors.push(...new T.Color(color).multiplyScalar(0.58 + 0.42 * petal).toArray());
      if (row === profile.length - 1) rim.push(point);
      if (row) {
        const a = row * count + j,
          b = row * count + ((j + 1) % count);
        indices.push(a - count, a, b, b, b - count, a - count);
      }
    }
  });
  const bell = new T.BufferGeometry();
  bell.setAttribute('position', new T.Float32BufferAttribute(vertices, 3));
  bell.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
  bell.setIndex(indices);
  bell.computeVertexNormals();
  return { bell, lip: new T.TubeGeometry(new T.CatmullRomCurve3(rim, true), 120, 0.038, 6, true) };
}

export function gramophone(office, kit) {
  const { group, box, ball, geometry, mesh } = kit;
  const vinyl = group(office, 15.12, 0, 2.88);
  vinyl.rotation.y = -0.07;
  function brassPart(name, parent, shape, color = m.brass) {
    geometry.set(name, shape);
    return mesh(parent, shape, color, 0, 0, 0);
  }
  box(vinyl, m.ink, 0, 0.18, 0, 2.37, 0.22, 1.93, 0.07);
  box(vinyl, m.oak, 0, 0.8, 0, 2.48, 1.11, 2.04, 0.08);
  box(vinyl, m.brass, 0, 1.34, 0, 2.55, 0.065, 2.11);
  box(vinyl, m.oak, 0, 1.46, 0, 2.64, 0.17, 2.18, 0.06);
  box(vinyl, m.ink, 0, 0.81, 1.026, 2.14, 0.82, 0.04);
  for (let j = 0; j < 14; j++)
    box(vinyl, [m.linen, m.rust, m.slate, m.sage][j % 4], 0.143 * j - 0.935, 0.81, 1.06, 0.116, 0.72, 0.08);
  const platter = group(vinyl, -0.14, 1.6, 0.05);
  ball(platter, m.brass, 0, -0.02, 0, 0.875, 0.065, 0.875);
  ball(platter, '#101113', 0, 0.035, 0, 0.84, 0.052, 0.84);
  ball(platter, m.rust, 0, 0.089, 0, 0.274, 0.012, 0.274);
  ball(platter, '!#ffdb93', 0.15, 0.104, 0, 0.047, 0.009, 0.047);
  box(vinyl, m.brass, 0.65, 1.804, -0.18, 0.065, 0.085, 1.15).rotation.y = -0.4;
  ball(vinyl, m.brass, 0.43, 1.762, 0.34, 0.11, 0.12, 0.11);
  const bend = new T.CatmullRomCurve3(
    [
      [0.91, 1.52, -0.76],
      [1.16, 1.91, -1.01],
      [1.24, 2.55, -1.18],
      [0.92, 2.97, -1.2],
      [0.49, 3.08, -1.04],
    ].map((v) => new T.Vector3(...v)),
  );
  brassPart('sound-pipe', vinyl, new T.TubeGeometry(bend, 24, 0.118, 10));
  ball(vinyl, m.brass, 0.91, 1.6, -0.76, 0.25, 0.132, 0.25);
  const horn = group(vinyl, 0.49, 3.08, -1.04);
  horn.quaternion.setFromUnitVectors(new T.Vector3(0, 0, 1), new T.Vector3(-0.56, 0.48, 0.69).normalize());
  const { bell, lip } = hornGeometry();
  brassPart('gramophone-bell', horn, bell, 'horn');
  const outline = brassPart('gramophone-lip', horn, lip, '!#ffce76');
  outline.visible = false;
  outline.raycast = () => {};
  ball(horn, m.ink, 0, 0, 0.03, 0.11, 0.11, 0.038);
  return { vinyl, platter, outline };
}
