import * as T from 'three';
import { materials as m } from './layout.js';

// A small periodic noise field. Sampling integer periods keeps seams invisible.
function field(n, random) {
  const lattice = Float32Array.from({ length: n * n }, random);
  const get = (x, y) => lattice[(x % n) + (y % n) * n];
  const smooth = (v) => v * v * (3 - 2 * v);
  return (u, v) => {
    const x = Math.floor(u * n),
      y = Math.floor(v * n);
    const a = smooth(u * n - x),
      b = smooth(v * n - y);
    const row = (j) => get(x, j) * (1 - a) + get(x + 1, j) * a;
    return row(y) * (1 - b) + row(y + 1) * b;
  };
}
export function makeTile(kind) {
  let seed = 2719;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const coarse = field(5, random),
    fine = field(16, random);
  const n = 256,
    pixels = new Uint8Array(n * n * 4);
  for (let i = 0; i < n * n; i++) {
    const x = i % n,
      y = i >> 8,
      u = x / n,
      v = y / n,
      a = coarse(u, v),
      b = fine(u, v);
    let value;
    switch (kind) {
      case 'lawn':
        value = 129 + 92 * a + 32 * b;
        break;
      case 'grain':
        value = 222 + 11 * Math.sin(2 * Math.PI * (v * 27 + 0.6 * a + 0.23 * b)) + 20 * b + random() * 5;
        break;
      case 'cloth':
        value = 215 + (x % 4 < 2 ? 12 : 0) + (y % 4 < 2 ? 11 : 0) + random() * 16;
        break;
      case 'gravel':
        value = 195 + random() * 42 + 18 * b;
        break;
      default:
        value = x < 2 || y < 2 ? 200 : 234 + 9 * a + 7 * b + random() * 5;
    }
    pixels.set([value, value, value, 255], i * 4);
  }
  const tile = new T.DataTexture(pixels, n, n);
  tile.wrapS = tile.wrapT = T.RepeatWrapping;
  tile.generateMipmaps = true;
  tile.minFilter = T.LinearMipmapLinearFilter;
  tile.magFilter = T.LinearFilter;
  tile.needsUpdate = true;
  return tile;
}
export function makeFinishes() {
  const grain = makeTile('grain'),
    cloth = makeTile('cloth');
  cloth.repeat.set(4, 5);
  return {
    material(color) {
      if (color === 'horn')
        return new T.MeshStandardMaterial({
          side: T.DoubleSide,
          vertexColors: true,
          roughness: 0.39,
          metalness: 0.18,
          emissive: '#492106',
        });
      if (color === m.oak) return new T.MeshStandardMaterial({ color, map: grain, roughness: 0.4 });
      if (color === m.rug) return new T.MeshStandardMaterial({ color, map: cloth, roughness: 0.95 });
      if (color === m.rust || color === m.leather) return new T.MeshStandardMaterial({ color, roughness: 0.55 });
      if (color === m.brass) return new T.MeshStandardMaterial({ color, roughness: 0.37, metalness: 0.31 });
      return new T.MeshStandardMaterial({ color, roughness: 0.76 });
    },
    dispose() {
      grain.dispose();
      cloth.dispose();
    },
  };
}

// Batch by surface as well as shape so instancing preserves the finish.
export function collectInstances(root, exclude) {
  root.updateMatrixWorld(true);
  const sets = new Map();
  for (const child of root.children) {
    if (child === exclude) continue;
    child.traverse((part) => {
      if (!part.isMesh || !part.material.isMeshStandardMaterial || part.material.transparent) return;
      const { geometry, material } = part;
      const key = [geometry.id, material.map?.id, material.roughness, material.metalness].join('/');
      if (!sets.has(key)) sets.set(key, { geometry, material, parts: [] });
      sets.get(key).parts.push(part);
    });
  }
  return Array.from(sets.values()).map(({ geometry, material, parts }) => {
    const finish = material.clone();
    finish.color.set(0xffffff);
    return { geometry, finish, parts };
  });
}

// Shared radial falloff for lamp halos and outdoor pools of light.
export function falloffTexture() {
  const n = 64;
  const data = new Uint8Array(n * n * 4);
  for (let i = 0; i < n * n; i++) {
    const r = Math.hypot((i % n) + 0.5 - n / 2, Math.floor(i / n) + 0.5 - n / 2) / (n / 2);
    data.set([255, 255, 255, Math.round(255 * Math.pow(Math.max(0, 1 - r), 2.4))], 4 * i);
  }
  const texture = new T.DataTexture(data, n, n);
  texture.magFilter = texture.minFilter = T.LinearFilter;
  texture.needsUpdate = true;
  return texture;
}
