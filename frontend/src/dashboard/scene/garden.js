import * as T from 'three';
import { makeTile, falloffTexture } from './finishes.js';
import { createPond, curveXZ } from './pond.js';
import { plan } from './layout.js';

// All garden distances start at the threshold. Static scenery is packed into
// a few instance buffers, independent of the number of trees and stones.
export function createGarden(office, dark) {
  const park = new T.Group();
  park.position.z = plan.garden;
  office.add(park);
  const pond = createPond(park, dark);
  let seed = 1239;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const batches = new Map();
  const instances = [];
  const surface = new T.MeshStandardMaterial({ roughness: 0.9 });
  const lit = new T.MeshBasicMaterial();
  const cube = new T.BoxGeometry(),
    stone = new T.DodecahedronGeometry(1),
    leaf = new T.IcosahedronGeometry(1, 1);
  const disc = new T.CylinderGeometry(1, 1, 1, 28);
  const glowPlane = new T.PlaneGeometry();
  const glow = new T.MeshBasicMaterial({
    map: falloffTexture(),
    transparent: true,
    opacity: 0.6,
    depthWrite: false,
    blending: T.AdditiveBlending,
  });
  const bulb = new T.SphereGeometry(1, 8, 6);
  const ring = new T.TorusGeometry(1, 0.175, 8, 36);
  const stamp = new T.Object3D();
  function add(geo, col, x, y, z, w, h, d, yaw = 0, tilt = 0, roll = 0) {
    if (!batches.has(geo)) batches.set(geo, []);
    stamp.position.set(x, y, z);
    stamp.scale.set(w, h, d);
    stamp.rotation.set(tilt, yaw, roll, 'YXZ');
    stamp.updateMatrix();
    batches.get(geo).push([stamp.matrix.clone(), new T.Color(col)]);
  }
  const wood = '#754931',
    trim = '#392d26',
    brass = '#dbb071',
    cream = '#e1dacc';
  const gravel = makeTile('gravel');
  const paths = [];
  let destination = park;
  const sand = new T.MeshStandardMaterial({ map: gravel, color: '#e6cfab', roughness: 0.98 });
  const curb = new T.MeshStandardMaterial({ color: '#d0bc99' });
  // Cross sections share the exact same spine and tangents on both edges.
  function path(points, closed = false, width = 2.18, height = 0.132) {
    const curve = curveXZ(points, closed);
    const length = curve.getLength(),
      n = Math.ceil(length * 2.2);
    const tracks = [[], [], []],
      uv = [],
      indices = [];
    const half = width / 2;
    for (let i = 0; i <= n; i++) {
      const p = curve.getPointAt(i / n),
        v = curve.getTangentAt(i / n);
      const junction = closed
        ? Math.abs(p.x) < 1.46 || (Math.abs(p.x) > 29 && Math.abs(p.z - (p.x > 0 ? 15.66 : 17.2)) < 1.2)
        : (Math.abs(p.z - 5) < 1.22 && Math.abs(p.x) < 2) ||
          (Math.abs(p.z - 26.04) < 1.19 && Math.abs(p.x) < 2) ||
          (Math.abs(p.x) > 28 && Math.abs(p.x) < 32 && p.z > 14);
      const offsets = [
        [-half, half],
        [-half - 0.104, -half],
        [half, half + 0.104],
      ];
      offsets.forEach((pair, k) => {
        for (const d of pair)
          tracks[k].push(p.x + d * v.z, k ? (junction ? 0.022 : height + 0.043) : height, p.z - d * v.x);
      });
      uv.push(0, ((i / n) * length) / 2, 1, ((i / n) * length) / 2);
      const j = i * 2;
      if (i < n) indices.push(j, j + 2, j + 1, j + 1, j + 2, j + 3);
      if (i < n && !junction)
        for (const side of [-1, 1]) {
          const d = side * (half + 0.055);
          add(
            cube,
            '#c2ae8d',
            p.x + d * v.z + ((0.5 * length) / n) * v.x,
            height - 0.015,
            p.z - d * v.x + ((0.5 * length) / n) * v.z,
            0.105,
            0.102,
            length / n + 0.01,
            Math.atan2(v.x, v.z),
          );
        }
    }
    tracks.forEach((track, k) => {
      const g = new T.BufferGeometry();
      g.setAttribute('position', new T.Float32BufferAttribute(track, 3));
      g.setAttribute('uv', new T.Float32BufferAttribute(uv, 2));
      g.setIndex(indices);
      g.computeVertexNormals();
      const mesh = new T.Mesh(g, k ? curb : sand);
      mesh.receiveShadow = true;
      paths.push(g);
      destination.add(mesh);
    });
  }
  path(
    [
      [0, 5],
      [-11, 4.1],
      [-19.7, 5.14],
      [-27.95, 11.96],
      [-30, 17.2],
      [-26, 22.1],
      [-18.4, 24.52],
      [-6, 26.65],
      [0, 26.04],
      [12.5, 26.3],
      [20.5, 25.43],
      [27.5, 21.35],
      [31, 15.66],
      [27.6, 9.53],
      [21.2, 5.53],
      [11, 5.14],
      [5, 4.3],
    ],
    true,
  );
  path(
    [
      [0, 0],
      [0, 8.2],
    ],
    false,
    2.67,
    0.147,
  );
  path(
    [
      [0, 21.4],
      [0, 26.1],
      [-1.46, 29],
      [-6, 31.69],
      [-8, 38],
      [-4, 48],
      [6, 57],
      [3, 70],
      [-5, 80],
      [-3, 103],
      [3, 142],
      [-6, 185],
      [6, 231],
      [-4, 277],
      [2, 336],
    ],
    false,
    2.67,
    0.148,
  );
  for (const side of [-1, 1])
    path(
      [
        [side * (side < 0 ? 30 : 31), side < 0 ? 17.2 : 15.66],
        [side * 36, 15],
        [side * 40, 15],
      ],
      false,
      2.12,
      0.144,
    );

  function rock(x, z, k) {
    const c = ['#7e7a6d', '#9a9787', '#b2ab95', '#696e69'][Math.floor(rnd() * 4)];
    add(
      stone,
      c,
      x,
      0.19 + k * 0.18,
      z,
      k,
      k * (0.48 + rnd() * 0.54),
      k * (0.66 + rnd() * 0.44),
      rnd() * 6,
      rnd() * 0.46,
    );
  }
  function boulders(x, z, k) {
    rock(x, z, k);
    for (let i = 0; i < 6; i++) {
      const a = 2.4 * i;
      rock(x + k * Math.cos(a), z + k * 0.74 * Math.sin(a), k * (0.23 + rnd() * 0.47));
    }
  }
  function lantern(x, z, k = 1) {
    add(cube, trim, x, 0.49 * k, z, 0.43 * k, 0.88 * k, 0.43 * k);
    add(cube, brass, x, 0.87 * k, z, 0.53 * k, 0.08 * k, 0.53 * k);
    if (dark) add(glowPlane, '#ffab44', x, 0.2, z, 5.8 * k, 5.8 * k, 1, 0, -Math.PI / 2);
    add(bulb, '#ffda94', x, 1.14 * k, z, 0.26 * k, 0.35 * k, 0.26 * k);
    add(cube, trim, x, 1.46 * k, z, 0.73 * k, 0.13 * k, 0.73 * k);
  }
  function tree(x, z, k, red = false) {
    const colors = red
      ? ['#993d22', '#c5582c', '#da7533', '#e89344']
      : ['#234b39', '#356246', '#55763f', '#80964b'];
    add(leaf, '#526a38', x, 0.14, z, k * 1.92, k * 0.32, k * 1.49);
    add(stone, '#513b2a', x, 1.61 * k, z, 0.25 * k, 1.81 * k, 0.26 * k);
    if (z > 36) {
      for (let i = 0; i < 4; i++)
        add(
          stone,
          colors[i],
          x + Math.cos(2.4 * i) * k,
          k * (2.55 + i * 0.52),
          z + Math.sin(2.4 * i) * k,
          1.78 * k,
          1.26 * k,
          1.72 * k,
          i,
        );
      return;
    }
    for (let i = 0; i < 8; i++) {
      const angle = i * 2.42,
        dx = Math.cos(angle),
        dz = Math.sin(angle);
      const y = 2.54 + i * 0.17;
      if (i < 4)
        add(
          cube,
          '#533a28',
          x + 0.53 * k * dx,
          k * 2.1,
          z + 0.53 * k * dz,
          0.18 * k,
          1.8 * k,
          0.18 * k,
          -angle,
          0,
          -0.81,
        );
      add(leaf, colors[i % 3], x + dx * k * 1.05, k * y, z + dz * k, 1.38 * k, 0.92 * k, 1.17 * k, angle);
      add(
        stone,
        colors[(i % 2) + 1],
        x + 1.74 * dx * k,
        0.56 * k,
        z + 1.34 * dz * k,
        0.73 * k,
        (0.51 + 0.3 * rnd()) * k,
        0.76 * k,
        angle,
      );
    }
    add(leaf, colors[3], x, k * 4.04, z, 1.54 * k, 1.04 * k, 1.45 * k);
    for (let j = 0; j < 7; j++) {
      const a = 2.4 * j + x,
        d = (0.89 + 0.94 * rnd()) * k;
      add(
        stone,
        colors[1 + (j % 3)],
        x + Math.cos(a) * d,
        k * (3.4 + rnd() * 0.8),
        z + Math.sin(a) * d,
        k * 0.81,
        k * 0.56,
        k * 0.69,
        a,
      );
    }
  }
  bake(park);
  // Keep trees behind the path low near the facade and tall at the far edge.
  for (const s of [-1, 1]) {
    for (let i = 0; i < 10; i++) {
      const x = s * (5.7 + 3.35 * i);
      if (i === 1 || i === 4 || i === 7) {
        boulders(x, 1.6, 0.74);
        lantern(x + s * 0.95, 2.7, 0.8);
      } else tree(x, 1.18 + rnd() * 0.85, 0.43 + 0.4 * rnd(), i === 5 && s < 0);
    }
    // The two benches facing the sculpture need a clear western edge.
    for (let i = 0; i < 8; i++) {
      const x = 31 + (i % 3) * 3.5,
        z = 3.53 + Math.floor(i / 3) * 3.38;
      if (s < 0 && i >= 3) tree(-x - 3.2, z - 2.1, 0.74 + 0.2 * rnd());
      else tree(s * x, z, 0.75 + 0.49 * rnd(), s === 1 && i === 4);
    }
    for (let i = 0; i < 6; i++) tree(s * (29 + i * 2.4), 24.9 + rnd() * 3.7, 0.81 + rnd() * 0.47, i === 1);
    for (let i = 0; i < 6; i++) tree(s * (13 + 3.76 * i), 32 + rnd() * 2.3, 1.15 + 0.54 * rnd(), i % 4 === 2);
  }
  for (const [x, z, k, red] of [
    [-20.1, 9, 0.62, true],
    [-16.8, 8.28, 0.55],
    [-25.54, 17.83, 0.52],
    [-14.25, 22.11, 0.59],
    [-4.26, 22.75, 0.57, true],
    [4.8, 23.13, 0.54],
    [13.26, 23.94, 0.46],
    [21.38, 20.42, 0.48],
    [26.17, 11.77, 0.54],
    [13.75, 8, 0.63],
    [3.52, 7.23, 0.57],
    [-5.45, 7.45, 0.48],
    [5, 32, 1.41, true],
    [-11, 30, 0.96],
  ])
    tree(x, z, k, red);
  bake(park);
  // In a rotated portrait overview the foreground can reach several
  // park lengths. Keep the continuation in separately culled batches.
  for (let row = 0; row < 39; row++) {
    for (let i = -4; i <= 4; i++) {
      const x = i * 8 + rnd() * 3;
      if (Math.abs(x) < 11) continue;
      tree(x, 41 + row * 7.7 + rnd() * 4, 1.21 + rnd(), rnd() < 0.12);
    }
    if (row % 10 === 9) bake(park);
  }
  bake(park);
  // Stone-edged banks, lotus leaves, a small maple island.
  for (let i = 0; i < 216; i++) {
    const p = pond.shore.getPointAt(i / 216);
    rock(p.x, p.z, 0.31 + rnd() * 0.25);
  }
  for (const [x, z, k] of [
    [-22.16, 12.24, 1.19],
    [-22.8, 17.31, 1.26],
    [-9.28, 8.13, 0.86],
    [-3.31, 10.54, 0.79],
    [5.51, 20.58, 1.02],
    [21.43, 18.94, 1.07],
    [25.19, 14.57, 1.38],
    [18.18, 9.63, 0.87],
    [-12.16, 20.69, 0.79],
    [8.06, 8.88, 0.73],
    [-24.5, 5.46, 1.55],
    [33.62, 9.55, 1.26],
    [-33.4, 20.79, 1.48],
    [23.13, 29.87, 1.24],
  ])
    boulders(x, z, k);
  add(leaf, '#757367', 15, 0.32, 15.92, 3.56, 0.81, 2.4);
  add(leaf, '#8ba159', 15, 0.63, 15.92, 3.34, 0.69, 2.32);
  tree(15, 15.7, 1.13, true);
  boulders(12.52, 16.36, 0.82);
  boulders(17.72, 15.7, 0.76);
  for (const [x, z] of [
    [-18.94, 12.94],
    [-15, 18.81],
    [-6, 11.04],
    [-7, 19],
    [7.11, 10.52],
    [18.67, 11.12],
    [21, 17],
    [13.3, 20.68],
  ]) {
    for (let j = 0; j < 12; j++) {
      const u = x + Math.cos(j * 2.4) * j * 0.118,
        v = z + Math.sin(j * 2.4) * j * 0.081;
      add(leaf, j % 2 ? '#718f43' : '#9cb558', u, 0.41 + j * 0.003, v, 0.28, 0.049, 0.23, j);
      if (j % 5 === 0) {
        for (let h = 0; h < 5; h++)
          add(
            leaf,
            '#ffddd0',
            u + 0.084 * Math.sin(h * 1.26),
            0.537,
            v + 0.084 * Math.cos(h * 1.26),
            0.074,
            0.077,
            0.117,
            h * 1.26,
          );
        add(leaf, brass, u, 0.584, v, 0.088, 0.065, 0.089);
      }
    }
  }
  function bench(x, z, yaw) {
    const c = Math.cos(yaw),
      s = Math.sin(yaw);
    add(cube, '#bcb09a', x, 0.13, z, 3.92, 0.15, 1.78, yaw);
    for (const dx of [-1.15, 1.15]) add(cube, '#756e63', x + dx * c, 0.48, z - dx * s, 0.44, 0.66, 0.91, yaw);
    add(cube, cream, x, 0.9, z, 3.47, 0.27, 1.01, yaw);
    add(cube, '#ebe5d2', x, 1.05, z, 3.35, 0.05, 0.94, yaw);
  }
  for (const seat of [
    [-11.59, 6.37, -0.08],
    [17.6, 7.6, 0.05],
    [-19.77, 21.96, -0.32],
    [18.82, 22.2, 0.52],
    [-8.49, 24.08, 0.08],
    [9.08, 24.08, -0.15],
    [28.78, 14.46, 1.45],
    [-32.94, 12.2, 1.43],
    [-29.1, 7.05, 0.24],
  ])
    bench(...seat);
  for (const [x, z] of [
    [-29.9, 14.82],
    [-25.4, 8],
    [-18, 23.08],
    [-4.7, 24.69],
    [3.34, 23.99],
    [20.52, 22.85],
    [29.03, 17.5],
    [24.1, 5.11],
    [3.05, 6.5],
    [-3.13, 6.75],
    [-17.88, 6.7],
    [12.28, 3.54],
  ])
    lantern(x, z);
  // Bronze sculpture on a stepped stone plinth.
  const sx = -27.95,
    sz = 11.96;
  for (const [radius, y, h, c] of [
    [3.66, 0.16, 0.14, '#b8aa8d'],
    [3.49, 0.24, 0.091, '#e3d4b5'],
    [1.76, 0.38, 0.22, '#a99982'],
    [1.53, 0.67, 0.43, cream],
    [1.25, 1.02, 0.32, trim],
  ])
    add(disc, c, sx, y, sz, radius, h, radius);
  add(ring, '#b17140', sx, 2.63, sz, 1.02, 1.63, 1.3, 0.53, 0.17, -0.46);
  add(ring, brass, sx, 2.63, sz, 0.75, 1.58, 0.8, -0.8, -0.15, 0.52);
  add(leaf, '#7f4329', sx, 2.68, sz, 0.39, 0.46, 0.39);

  bake(park);
  // Slatted bridge, slightly arched. The rails follow each span.
  const rise = (t) => 0.21 + 0.73 * Math.sin(t * Math.PI);
  for (let i = 0; i < 36; i++) {
    const t = (i + 0.5) / 36;
    add(
      cube,
      i % 3 ? wood : '#85543b',
      0,
      rise(t),
      8 + t * 13.6,
      3.16,
      0.17,
      0.364,
      0,
      -0.166 * Math.cos(t * Math.PI),
    );
  }
  for (const side of [-1, 1]) {
    for (let i = 0; i <= 8; i++) {
      const z = 8 + i * 1.7,
        h = rise(i / 8);
      add(cube, trim, side * 1.42, h + 0.36, z, 0.16, 1.89, 0.16);
      add(cube, brass, side * 1.42, h + 1.34, z, 0.23, 0.12, 0.23);
      if (i === 8) break;
      const delta = rise((i + 1) / 8) - h;
      for (const offset of [0.55, 1.1])
        add(
          cube,
          wood,
          side * 1.42,
          h + delta / 2 + offset,
          z + 0.85,
          0.15,
          0.12,
          1.74,
          0,
          -Math.atan2(delta, 1.7),
        );
    }
  }
  function bake(parent) {
    for (const [geo, parts] of batches) {
      const mesh = new T.InstancedMesh(geo, geo === glowPlane ? glow : geo === bulb ? lit : surface, parts.length);
      parts.forEach(([matrix, color], i) => {
        mesh.setMatrixAt(i, matrix);
        mesh.setColorAt(i, color);
      });
      mesh.castShadow = mesh.receiveShadow = geo !== bulb && geo !== glowPlane;
      parent.add(mesh);
      instances.push(mesh);
    }
    batches.clear();
  }
  bake(park);
  // Repeat only the approach paths and groves outside the central park.
  // Reposition a bounded pool on horizontal scroll instead of growing the map.
  const module = new T.Group();
  destination = module;
  path(
    [
      [-40, 15],
      [-34, 15],
      [-15, 9],
      [0, 14],
      [14, 20],
      [34, 15],
      [40, 15],
    ],
    false,
    2.12,
    0.144,
  );
  for (let i = 0; i < 15; i++) {
    const x = -37 + 5.29 * i;
    tree(x, 2.8 + rnd() * 2, 0.8 + 0.4 * rnd(), i % 6 === 1);
    tree(x, 26 + rnd() * 6, 1.11 + 0.57 * rnd(), i % 5 === 4);
    if (i % 4 === 1) boulders(x, 6, 0.97);
    if (i % 5 === 2) lantern(x, 8);
  }
  bake(module);
  for (let i = 0; i < 32; i++) tree(74 * rnd() - 37, 38 + rnd() * 76, 1.45 + 0.65 * rnd(), i % 7 === 1);
  bake(module);
  for (let i = 0; i < 44; i++) tree(74 * rnd() - 37, 114 + rnd() * 189, 1.45 + 0.65 * rnd(), i % 7 === 1);
  bake(module);
  bench(10, 15, -0.29);
  bench(-19, 13, 0.07);
  bake(module);
  const pool = [];
  function cover(pan, radius) {
    const first = Math.floor((pan - radius + 35) / 80),
      last = Math.floor((pan + radius + 45) / 80);
    let count = 0;
    for (let n = first; n <= last; n++) {
      if (!n) continue;
      if (!pool[count]) {
        const tile = pool.length ? module.clone() : module;
        if (pool.length)
          tile.traverse((item) => {
            if (item.isInstancedMesh) instances.push(item);
          });
        pool.push(tile);
        park.add(tile);
      }
      pool[count].position.x = 80 * n;
      pool[count++].visible = true;
    }
    for (let i = count; i < pool.length; i++) pool[i].visible = false;
  }
  return {
    cover,
    update: pond.update,
    dispose() {
      pond.dispose();
      instances.forEach((mesh) => mesh.dispose());
      for (const resource of [
        glow.map,
        glow,
        glowPlane,
        surface,
        lit,
        cube,
        leaf,
        stone,
        disc,
        bulb,
        ring,
        gravel,
        sand,
        curb,
        ...paths,
      ])
        resource.dispose();
    },
  };
}
