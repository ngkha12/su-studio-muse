/**
 * Dedicated botanical builders for the 3D Su Studio office.
 * Five distinct species & silhouettes by scale (no lazy uniform scaling of a single prefab):
 * 1. deskSucculent  — tiny tabletop ceramic bowl + rosette petals (~0.45m)
 * 2. snakePlant     — compact vertical sword blades in footed cylinder (~1.15m)
 * 3. monstera       — lush medium-large floor plant with arching stems & broad leaves (~1.55m)
 * 4. fiddleTree     — tall architectural indoor tree with branching trunk & canopy (~2.65m)
 * 5. bambooTrough   — sleek architectural low trough with segmented bamboo stalks (~1.5m)
 */
export function createPlants(kit, parent) {
  const { group, box, ball, palette } = kit;
  const { white, navy, ink, sun } = palette;
  const soil = '#3b3735';
  const bark = '#5a5049';

  /** 1) Tiny tabletop succulent rosette (for desks, coffee tables, piano, shelves) */
  function deskSucculent(x, z, y = 0.06, potColor = white) {
    const p = group(parent, x, y, z);
    ball(p, potColor, 0, 0.12, 0, 0.22, 0.14, 0.22);
    ball(p, soil, 0, 0.21, 0, 0.18, 0.03, 0.18);
    // Outer ring of fleshy petals
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2;
      const leaf = ball(p, i % 2 ? '#6f9c7b' : '#5b8868', Math.cos(a) * 0.11, 0.27, Math.sin(a) * 0.11, 0.09, 0.045, 0.055);
      leaf.rotation.y = -a;
      leaf.rotation.z = 0.42;
    }
    // Inner crown of lighter petals
    for (let i = 0; i < 5; i++) {
      const a = (i / 5) * Math.PI * 2 + 0.35;
      const leaf = ball(p, '#8db996', Math.cos(a) * 0.055, 0.32, Math.sin(a) * 0.055, 0.065, 0.04, 0.042);
      leaf.rotation.y = -a;
      leaf.rotation.z = 0.85;
    }
    ball(p, '#a8cea9', 0, 0.34, 0, 0.04, 0.05, 0.04);
    return p;
  }

  /** 2) Compact upright Snake Plant / Sansevieria (for room dividers, corners, alcoves) */
  function snakePlant(x, z, y = 0.06, potColor = white) {
    const p = group(parent, x, y, z);
    ball(p, 'shade', 0, 0.015, 0, 0.44, 0.015, 0.44);
    // Short brass tripod legs + matte cylinder pot
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * Math.PI * 2;
      box(p, sun, Math.cos(a) * 0.24, 0.1, Math.sin(a) * 0.24, 0.045, 0.2, 0.045, 0.01);
    }
    box(p, potColor, 0, 0.44, 0, 0.54, 0.56, 0.54, 0.16);
    box(p, soil, 0, 0.7, 0, 0.44, 0.05, 0.44, 0.1);
    // Upright tapering sword blades with subtle twist & stagger
    const blades = [
      [0.0, 0.0, 0.72, 0.05, 0.08, '#3f6c53'],
      [-0.12, 0.06, 0.64, -0.14, 0.4, '#568567'],
      [0.13, -0.05, 0.68, 0.12, -0.35, '#48765b'],
      [-0.06, -0.13, 0.56, 0.16, 1.1, '#79a37e'],
      [0.08, 0.12, 0.58, -0.15, -1.0, '#3f6c53'],
      [-0.14, -0.06, 0.48, -0.22, 0.85, '#689572'],
      [0.15, 0.07, 0.5, 0.2, -0.8, '#88b08a'],
      [0.0, 0.14, 0.44, -0.2, 0.1, '#568567'],
      [-0.02, -0.15, 0.46, 0.22, 1.5, '#48765b'],
    ];
    for (const [bx, bz, h, tilt, twist, col] of blades) {
      const g = group(p, bx, 0.7, bz);
      g.rotation.y = twist;
      g.rotation.z = tilt;
      ball(g, col, 0, h * 0.52, 0, 0.075, h * 0.52, 0.024);
    }
    return p;
  }

  /** 3) Lush Monstera / Tropical Broad-Leaf Floor Plant (for lounges & meeting zones) */
  function monstera(x, z, y = 0.06, potColor = white) {
    const p = group(parent, x, y, z);
    ball(p, 'shade', 0, 0.02, 0, 0.66, 0.018, 0.66);
    // Tapered sculptural planter with dark collar rim
    box(p, potColor, 0, 0.36, 0, 0.72, 0.68, 0.72, 0.22);
    box(p, navy, 0, 0.7, 0, 0.68, 0.07, 0.68, 0.04);
    box(p, soil, 0, 0.72, 0, 0.58, 0.04, 0.58, 0.04);
    // Arching petioles + broad angled heart-like leaves
    const stems = [
      [0.0, 0.62, 0.38, 0.32, '#3d694f'],
      [0.85, 0.74, 0.44, 0.36, '#4f7e5f'],
      [1.75, 0.58, 0.36, 0.3, '#63916d'],
      [2.6, 0.82, 0.48, 0.38, '#3a644b'],
      [3.5, 0.66, 0.4, 0.34, '#568565'],
      [4.35, 0.78, 0.46, 0.36, '#477558'],
      [5.25, 0.56, 0.34, 0.28, '#729e79'],
      [0.45, 0.92, 0.24, 0.32, '#5e8c6a'],
      [2.2, 0.96, 0.22, 0.34, '#4c7b5c'],
      [4.1, 0.88, 0.2, 0.3, '#699773'],
    ];
    for (const [ang, h, reach, leafSize, col] of stems) {
      const stemG = group(p, 0, 0.7, 0);
      stemG.rotation.y = ang;
      const stalk = box(stemG, '#3c634a', reach * 0.45, h * 0.5, 0, 0.04, h, 0.04, 0.015);
      stalk.rotation.z = -Math.atan2(reach, h) * 0.85;
      // Broad split-feeling leaf blade (twin overlapping lobes)
      const tip = group(stemG, reach, h, 0);
      tip.rotation.z = -0.58;
      ball(tip, col, 0.1, 0, 0, leafSize, 0.032, leafSize * 0.84);
      ball(tip, col, 0.24, 0.005, 0.09, leafSize * 0.55, 0.028, leafSize * 0.42);
      ball(tip, col, 0.24, 0.005, -0.09, leafSize * 0.55, 0.028, leafSize * 0.42);
    }
    return p;
  }

  /** 4) Tall Architectural Fiddle-Leaf / Indoor Tree (statement anchor ~2.65m) */
  function fiddleTree(x, z, y = 0.06, potColor = ink) {
    const p = group(parent, x, y, z);
    ball(p, 'shade', 0, 0.02, 0, 0.82, 0.02, 0.82);
    // Substantial architectural planter + brass base ring
    ball(p, sun, 0, 0.08, 0, 0.54, 0.08, 0.54);
    box(p, potColor, 0, 0.48, 0, 0.92, 0.82, 0.92, 0.24);
    box(p, soil, 0, 0.88, 0, 0.76, 0.06, 0.76, 0.14);
    // Main trunk + 3 structural limbs
    box(p, bark, 0, 1.38, 0, 0.14, 1.08, 0.14, 0.04);
    const limbs = [
      { dx: -0.26, dy: 1.98, dz: 0.14, rz: 0.42, rx: 0.22, h: 0.72, cx: -0.44, cy: 2.38, cz: 0.22, r: 0.54 },
      { dx: 0.24, dy: 2.08, dz: -0.14, rz: -0.38, rx: -0.2, h: 0.84, cx: 0.42, cy: 2.54, cz: -0.24, r: 0.58 },
      { dx: 0.06, dy: 2.24, dz: 0.16, rz: -0.1, rx: 0.18, h: 0.88, cx: 0.1, cy: 2.74, cz: 0.24, r: 0.62 },
    ];
    const greens = ['#3b674d', '#4d7c5d', '#62906c', '#74a07a'];
    for (const [li, limb] of limbs.entries()) {
      const b = box(p, bark, limb.dx, limb.dy, limb.dz, 0.09, limb.h, 0.09, 0.03);
      b.rotation.z = limb.rz;
      b.rotation.x = limb.rx;
      // Layered foliage cluster (organic broad-leaf cloud)
      for (let k = 0; k < 7; k++) {
        const a = (k / 7) * Math.PI * 2 + li * 0.9;
        const dist = k === 0 ? 0 : limb.r * 0.56;
        const lx = limb.cx + Math.cos(a) * dist;
        const ly = limb.cy + (k === 0 ? 0.2 : ((k % 3) - 1) * 0.16);
        const lz = limb.cz + Math.sin(a) * dist;
        const leaf = ball(p, greens[(k + li) % greens.length], lx, ly, lz, 0.34, 0.18, 0.28);
        leaf.rotation.y = a;
        leaf.rotation.z = Math.cos(a) * 0.28;
      }
    }
    return p;
  }

  /** 5) Sleek Low Bamboo / Reed Trough Planter (for subtle architectural framing) */
  function bambooTrough(x, z, w = 2.8, y = 0.06, rotY = 0) {
    const p = group(parent, x, y, z);
    p.rotation.y = rotY;
    box(p, white, 0, 0.24, 0, w, 0.42, 0.52, 0.08);
    box(p, ink, 0, 0.44, 0, w - 0.14, 0.06, 0.38, 0.03);
    const count = Math.max(4, Math.round(w * 2.8));
    for (let i = 0; i < count; i++) {
      const sx = -w * 0.4 + (i / (count - 1)) * w * 0.8;
      const sz = ((i % 3) - 1) * 0.07;
      const h = 0.72 + ((i * 37) % 5) * 0.12;
      box(p, '#6d936c', sx, 0.46 + h / 2, sz, 0.045, h, 0.045, 0.015);
      // Leaf tuft near top of each reed
      for (let j = 0; j < 2; j++) {
        const tuft = ball(
          p,
          (i + j) % 2 ? '#4d7c5d' : '#7ba680',
          sx + (j ? 0.1 : -0.1),
          0.44 + h - 0.08 * j,
          sz + (j ? 0.06 : -0.06),
          0.18,
          0.05,
          0.08,
        );
        tuft.rotation.z = j ? -0.35 : 0.35;
        tuft.rotation.y = i * 0.7 + j;
      }
    }
    return p;
  }

  return { deskSucculent, snakePlant, monstera, fiddleTree, bambooTrough };
}
