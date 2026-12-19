import * as T from 'three';

/**
 * Dedicated studio furniture & architectural prop builders for Su Studio 3D Office.
 * Keeps Scene.jsx focused on the Master Floor Plan layout, bots, camera & real-time clock.
 */
export function createProps(kit, plants, office, dark) {
  const { group, box, ball, palette } = kit;
  const { navy, metal, white, ink, sun, cobalt, coral, skyBlue, top } = palette;

  function studioChair(parent, x, z, rotY, seatCol) {
    const ch = group(parent, x, 0, z);
    ch.rotation.y = rotY;
    ball(ch, navy, 0, 0.1, 0, 0.42, 0.07, 0.42);
    box(ch, metal, 0, 0.42, 0, 0.12, 0.62, 0.12);
    box(ch, seatCol, 0, 0.78, 0.05, 0.86, 0.18, 0.82, 0.08);
    box(ch, seatCol, 0, 1.28, -0.34, 0.86, 0.92, 0.16, 0.07);
    return ch;
  }

  function trophy(parent, x, y, z, s = 1, col = sun) {
    const tr = group(parent, x, y, z);
    tr.scale.setScalar(s);
    box(tr, navy, 0, 0.06, 0, 0.24, 0.12, 0.24, 0.02);
    box(tr, col, 0, 0.17, 0, 0.08, 0.14, 0.08);
    box(tr, col, 0, 0.34, 0, 0.24, 0.24, 0.2, 0.06);
    for (const side of [-1, 1]) {
      box(tr, col, side * 0.16, 0.36, 0, 0.07, 0.14, 0.04, 0.015);
    }
    return tr;
  }

  function deskPhone(parent, x, y, z, rotY = 0) {
    const ph = group(parent, x, y, z);
    ph.rotation.y = rotY;
    box(ph, navy, 0, 0.07, 0, 0.44, 0.11, 0.36, 0.03);
    box(ph, '!#8cd1ff', 0.08, 0.135, -0.06, 0.18, 0.02, 0.11, 0.01);
    for (let r = 0; r < 3; r++)
      for (let c = 0; c < 3; c++)
        box(ph, white, 0.02 + c * 0.055, 0.132, 0.04 + r * 0.042, 0.036, 0.02, 0.028);
    box(ph, ink, -0.14, 0.15, 0, 0.1, 0.08, 0.36, 0.035);
    box(ph, navy, -0.14, 0.13, -0.13, 0.11, 0.09, 0.09, 0.03);
    box(ph, navy, -0.14, 0.13, 0.13, 0.11, 0.09, 0.09, 0.03);
    return ph;
  }

  function certificate(x, y, z, accentCol = sun, isAward = false) {
    const cf = group(office, x, y, z);
    box(cf, isAward ? sun : ink, 0, 0, 0, 1.15, 0.88, 0.08, 0.025);
    box(cf, isAward ? navy : white, 0, 0, 0.045, 1.0, 0.74, 0.025);
    if (isAward) {
      box(cf, sun, 0, 0.05, 0.07, 0.44, 0.3, 0.03, 0.06);
      box(cf, white, 0.02, 0.05, 0.09, 0.14, 0.14, 0.02);
      box(cf, white, 0, -0.22, 0.07, 0.56, 0.06, 0.02);
    } else {
      box(cf, ink, 0, 0.2, 0.065, 0.58, 0.06, 0.015);
      box(cf, metal, 0, 0.06, 0.065, 0.74, 0.035, 0.015);
      box(cf, metal, 0, -0.04, 0.065, 0.68, 0.035, 0.015);
      box(cf, metal, -0.12, -0.14, 0.065, 0.46, 0.035, 0.015);
      ball(cf, accentCol, 0.28, -0.18, 0.072, 0.09, 0.09, 0.02);
      box(cf, coral, 0.28, -0.27, 0.068, 0.06, 0.12, 0.015);
    }
    return cf;
  }

  /**
   * Unified L-shaped architectural Executive Library & Room-Divider Cabinet:
   * - Back arm runs along back wall behind Head's desk (x: -9.10 .. -2.47, z: -4.72)
   * - Side arm connects seamlessly at corner (-2.85, -4.34) and runs forward to z = -0.04,
   *   cleanly separating Head's office from the Team Bullpen.
   * - Vertical stiles terminate strictly below the top cap shelf (zero coplanar z-fighting!).
   */
  function executiveLCabinet() {
    const L = group(office, 0, 0, 0);
    const d = 0.76;

    // --- BACK ARM (x = -5.785, w = 6.63 -> spans [-9.10, -2.47], z = -4.72 -> [-5.10, -4.34]) ---
    const back = group(L, -5.785, 0, -4.72);
    const bw = 6.63;
    // Closed lower credenza (0.06..1.02) + counter shelf (1.02..1.10)
    box(back, ink, 0, 0.54, 0, bw, 0.96, d, 0.05);
    box(back, top, 0, 1.06, 0.02, bw + 0.06, 0.08, d + 0.06, 0.025);
    for (const hx of [-2.4, -0.8, 0.8, 2.4]) box(back, sun, hx, 0.78, d / 2 + 0.025, 0.04, 0.24, 0.04, 0.01);
    // Back panel + vertical bay dividers strictly between 1.10 and 2.90 (never poke through top cap 2.90..2.99!)
    box(back, ink, 0, 2.0, -d / 2 + 0.05, bw - 0.04, 1.8, 0.1, 0.02);
    const bCols = 4;
    const bColW = (bw - 0.14) / bCols;
    for (let c = 0; c <= bCols; c++) {
      const cx = -bw / 2 + 0.07 + c * bColW;
      box(back, navy, cx, 2.0, 0.01, 0.09, 1.8, d - 0.08, 0.015);
    }
    // Middle shelves (1.70, 2.32) + top cap shelf (2.945, h=0.09 -> 2.90..2.99)
    for (const sy of [1.7, 2.32]) {
      box(back, white, 0, sy, 0.02, bw - 0.04, 0.07, d + 0.02, 0.02);
      box(back, sun, 0, sy, d / 2 + 0.035, bw - 0.12, 0.02, 0.02);
    }
    box(back, top, 0, 2.945, 0.02, bw + 0.08, 0.09, d + 0.08, 0.025);
    if (dark) box(back, '!#ffe0a6', 0, 2.86, 0.08, bw - 0.36, 0.035, 0.05);

    // Curated styling across back arm's 3 open tiers × 4 bays
    const bookPal = [cobalt, white, sun, coral, skyBlue, navy];
    const tierYs = [1.1, 1.735, 2.355];
    for (let t = 0; t < 3; t++) {
      const baseY = tierYs[t];
      for (let c = 0; c < bCols; c++) {
        const bayX = -bw / 2 + 0.07 + (c + 0.5) * bColW;
        const style = (t * 3 + c) % 4;
        if (style === 0) {
          for (let b = 0; b < 5; b++) {
            const bh = 0.34 + 0.1 * Math.abs(Math.sin(b * 2.1 + t + c));
            box(back, bookPal[(b + t + c) % bookPal.length], bayX - 0.42 + b * 0.14, baseY + bh / 2, 0.12, 0.105, bh, 0.34, 0.015);
          }
          const lean = box(back, coral, bayX + 0.34, baseY + 0.19, 0.12, 0.1, 0.38, 0.32, 0.015);
          lean.rotation.z = 0.25;
        } else if (style === 1) {
          for (let s = 0; s < 3; s++)
            box(back, [white, cobalt, sun][s], bayX - 0.22, baseY + 0.04 + s * 0.07, 0.12, 0.5, 0.062, 0.34, 0.015);
          ball(back, skyBlue, bayX - 0.22, baseY + 0.32, 0.12, 0.1, 0.1, 0.1);
          trophy(back, bayX + 0.32, baseY, 0.14, 0.72, (t + c) % 2 ? sun : '#cfd8e3');
        } else if (style === 2) {
          box(back, navy, bayX + 0.2, baseY + 0.16, 0.1, 0.46, 0.3, 0.4, 0.035);
          box(back, sun, bayX + 0.2, baseY + 0.17, 0.31, 0.14, 0.03, 0.025);
          for (let b = 0; b < 3; b++) {
            const bh = 0.4 - b * 0.04;
            box(back, bookPal[(b + c + 2) % bookPal.length], bayX - 0.38 + b * 0.13, baseY + bh / 2, 0.12, 0.1, bh, 0.34, 0.015);
          }
        } else {
          box(back, white, bayX - 0.22, baseY + 0.22, 0.02, 0.4, 0.42, 0.045, 0.015);
          ball(back, coral, bayX - 0.22, baseY + 0.25, 0.055, 0.1, 0.1, 0.015);
          for (let b = 0; b < 3; b++) {
            const bh = 0.36 + (b % 2) * 0.07;
            box(back, bookPal[(b + t) % bookPal.length], bayX + 0.14 + b * 0.13, baseY + bh / 2, 0.12, 0.1, bh, 0.34, 0.015);
          }
        }
      }
    }

    // --- SIDE ARM (x = -2.85, z: -4.34 .. -0.04 -> len = 4.30, center z = -2.19) ---
    // Flush against back arm's front edge (z = -4.34) with identical heights & zero overlap!
    const sideLen = 4.3;
    const side = group(L, -2.85, 0, -2.19);
    // Closed lower credenza (0.06..1.02) + counter shelf flush at z = -4.29 (zero L-corner overlap!)
    box(side, ink, 0, 0.54, 0, d, 0.96, sideLen, 0.05);
    box(side, top, 0, 1.06, 0.05, d + 0.06, 0.08, sideLen, 0.025);
    for (const face of [-1, 1]) {
      for (const dz of [-1.25, 0, 1.25]) box(side, sun, face * (d / 2 + 0.025), 0.78, dz, 0.04, 0.24, 0.04, 0.01);
    }
    // Vertical stiles strictly between 1.10 and 2.90 (never poke through top cap 2.90..2.99!)
    const sCols = 3;
    const sStep = (sideLen - 0.14) / sCols;
    for (let c = 0; c <= sCols; c++) {
      const sz = -sideLen / 2 + 0.07 + c * sStep;
      box(side, navy, 0, 2.0, sz, d - 0.08, 1.8, 0.09, 0.015);
    }
    // Open pass-through middle shelves flush at z = -4.31 + top cap flush at z = -4.28
    for (const sy of [1.7, 2.32]) {
      box(side, white, 0, sy, 0.015, d + 0.02, 0.07, 4.27, 0.02);
    }
    box(side, top, 0, 2.945, 0.06, d + 0.08, 0.09, sideLen, 0.025);
    // Brass privacy rods in middle bay strictly inside (1.12..2.88)
    for (let r = 0; r < 5; r++) {
      box(side, sun, 0, 2.0, -0.44 + r * 0.22, 0.028, 1.76, 0.028);
    }
    // Curated display objects visible from both Executive & Team sides
    for (let b = 0; b < 4; b++) {
      const h = 0.34 + (b % 2) * 0.07;
      box(side, [cobalt, white, coral, sun][b], 0, 1.1 + h / 2, -1.68 + b * 0.13, 0.42, h, 0.1, 0.012);
    }
    trophy(side, 0, 1.735, -1.45, 0.92, sun);
    trophy(side, 0, 1.735, 1.45, 0.84, '#cfd8e3');
    box(side, coral, 0, 1.27, 1.45, 0.38, 0.32, 0.44, 0.045);
    ball(side, skyBlue, 0, 2.55, -1.45, 0.19, 0.19, 0.19);
    for (let b = 0; b < 3; b++) {
      box(side, [navy, white, sun][b], 0, 2.54, 1.18 + b * 0.13, 0.4, 0.36, 0.1, 0.012);
    }
    // Tabletop succulents resting cleanly on the L-cabinet top (y = 2.99)
    plants.deskSucculent(-2.85, -0.55, 2.99, white);
    plants.deskSucculent(-7.85, -4.72, 2.99, white);
    trophy(L, -4.2, 2.99, -4.72, 1.05, sun);
    return L;
  }

  /**
   * Rich lived-in studio items for the central island of the Team Table (x=3.0, z=0.84, top y=1.385).
   * Carefully placed inside x∈[1.2, 4.8], z∈[0.18, 2.25] so all 4 bot monitors & hands stay 100% clear.
   */
  function teamTableProps(cx = 3.0, cz = 0.84, surfaceY = 1.385) {
    const tb = group(office, cx, surfaceY, cz);

    // 1) Central Power & USB Desk Hub strip with subtle status LEDs
    box(tb, navy, 0, 0.04, 0.02, 1.35, 0.075, 0.28, 0.02);
    box(tb, metal, 0, 0.08, 0.02, 1.15, 0.015, 0.18, 0.01);
    for (let i = 0; i < 4; i++) {
      box(tb, '!#6ef5b8', -0.42 + i * 0.28, 0.088, 0.02, 0.05, 0.015, 0.05);
    }

    // 2) Architect Studio Desk Lamp (articulated navy arm + warm brass shade + gentle glow)
    const dl = group(tb, -0.78, 0, -0.26);
    dl.rotation.y = 0.45;
    ball(dl, navy, 0, 0.04, 0, 0.2, 0.045, 0.2);
    const arm1 = box(dl, metal, -0.06, 0.34, 0, 0.04, 0.62, 0.04, 0.01);
    arm1.rotation.z = 0.22;
    const arm2 = box(dl, metal, 0.1, 0.68, 0, 0.04, 0.56, 0.04, 0.01);
    arm2.rotation.z = -0.68;
    const shade = group(dl, 0.34, 0.72, 0);
    shade.rotation.z = -0.35;
    ball(shade, sun, 0, 0.04, 0, 0.2, 0.14, 0.2);
    ball(shade, '!#fff1c2', 0, -0.02, 0, 0.14, 0.08, 0.14);
    if (dark) {
      const lampLight = new T.PointLight(0xffd79b, 3.6, 4.2);
      lampLight.position.set(0.35, 0.58, 0);
      dl.add(lampLight);
    }

    // 3) Desk Phone for the Team Bullpen
    deskPhone(tb, -1.25, 0, 0.05, 0.28);

    // 4) Two Ceramic Pen Cups packed with colorful markers/pens
    function penCup(px, pz, cupCol) {
      const pc = group(tb, px, 0, pz);
      box(pc, cupCol, 0, 0.13, 0, 0.2, 0.26, 0.2, 0.06);
      const pens = [
        [-0.04, 0.02, 0.18, 0.12, coral],
        [0.04, -0.02, -0.14, -0.15, sun],
        [0.0, 0.04, 0.06, -0.18, white],
        [-0.03, -0.04, -0.2, 0.08, skyBlue],
      ];
      for (const [dx, dz, rz, rx, col] of pens) {
        const pen = box(pc, col, dx, 0.28, dz, 0.03, 0.26, 0.03, 0.01);
        pen.rotation.z = rz;
        pen.rotation.x = rx;
      }
    }
    penCup(-1.42, 0.55, cobalt);
    penCup(1.42, -0.45, white);

    // 5) Insulated Tumblers / Water Bottles with straws
    function tumbler(tx, tz, col) {
      const tm = group(tb, tx, 0, tz);
      box(tm, col, 0, 0.21, 0, 0.2, 0.42, 0.2, 0.08);
      box(tm, navy, 0, 0.43, 0, 0.21, 0.05, 0.21, 0.04);
      box(tm, white, 0.02, 0.54, 0, 0.025, 0.2, 0.025).rotation.z = -0.15;
    }
    tumbler(-1.62, -0.52, coral);
    tumbler(1.62, 0.62, skyBlue);

    // 6) Open Spiral Sketchbook + Sticky Note Pads + Resting Pen
    const nb = group(tb, -0.48, 0, 0.72);
    nb.rotation.y = 0.22;
    box(nb, navy, 0, 0.02, 0, 0.76, 0.03, 0.54, 0.01);
    box(nb, white, -0.18, 0.04, 0, 0.34, 0.025, 0.48, 0.008);
    box(nb, white, 0.18, 0.04, 0, 0.34, 0.025, 0.48, 0.008);
    box(nb, coral, 0.2, 0.065, 0.06, 0.03, 0.03, 0.36, 0.01).rotation.y = 0.45;
    // Sticky note stacks (sun yellow & coral pink)
    box(tb, '#f6d56a', 0.18, 0.035, 0.84, 0.22, 0.06, 0.22, 0.01).rotation.y = -0.18;
    box(tb, '#f2a2b0', 0.42, 0.03, 0.92, 0.22, 0.05, 0.22, 0.01).rotation.y = 0.32;

    // 7) Over-Ear Headphones resting on a sleek T-stand
    const hp = group(tb, 1.32, 0, 0.85);
    hp.rotation.y = -0.52;
    ball(hp, navy, 0, 0.025, 0, 0.18, 0.03, 0.18);
    box(hp, metal, 0, 0.25, 0, 0.045, 0.46, 0.045);
    box(hp, navy, 0, 0.48, 0, 0.26, 0.05, 0.1, 0.02);
    // Headband arc + earcups
    box(hp, coral, 0, 0.51, 0, 0.34, 0.06, 0.09, 0.03);
    for (const sx of [-0.18, 0.18]) {
      box(hp, coral, sx, 0.38, 0, 0.06, 0.24, 0.08, 0.02);
      ball(hp, navy, sx * 0.95, 0.28, 0, 0.09, 0.13, 0.12);
    }

    // 8) Mini Bluetooth Speaker + Snack Tray with Cookies & Coffee Mug + Mini Team Trophy
    const spk = group(tb, 0.05, 0, -0.48);
    spk.rotation.y = -0.15;
    box(spk, coral, 0, 0.12, 0, 0.56, 0.22, 0.2, 0.06);
    box(spk, navy, 0, 0.12, 0.095, 0.46, 0.15, 0.03, 0.02);
    // Snack tray + cookies + mug
    const tray = group(tb, 0.82, 0, 0.42);
    box(tray, white, 0, 0.025, 0, 0.68, 0.04, 0.48, 0.03);
    ball(tray, sun, -0.14, 0.06, -0.05, 0.1, 0.035, 0.1);
    ball(tray, '#c98842', 0.02, 0.06, 0.06, 0.1, 0.035, 0.1);
    ball(tray, sun, -0.05, 0.09, 0.0, 0.095, 0.035, 0.095);
    box(tray, cobalt, 0.2, 0.13, -0.02, 0.16, 0.2, 0.16, 0.05);
    // Mini gold trophy & framed team photo stand
    trophy(tb, 0.92, 0, -0.52, 0.78, sun);
    const photo = group(tb, 0.56, 0, -0.52);
    photo.rotation.y = -0.3;
    photo.rotation.x = -0.2;
    box(photo, ink, 0, 0.18, 0, 0.34, 0.38, 0.04, 0.015);
    box(photo, white, 0, 0.18, 0.025, 0.27, 0.3, 0.015);
    ball(photo, cobalt, -0.05, 0.2, 0.036, 0.06, 0.06, 0.01);
    ball(photo, coral, 0.06, 0.18, 0.036, 0.055, 0.055, 0.01);

    // 9) Tissue box + Desk Succulent centerpiece
    box(tb, white, -0.82, 0.1, 0.48, 0.46, 0.18, 0.26, 0.04);
    box(tb, skyBlue, -0.82, 0.22, 0.48, 0.16, 0.09, 0.04, 0.01).rotation.z = 0.25;
    plants.deskSucculent(cx, cz + 0.56, surfaceY, ink);

    return tb;
  }

  /** Wine & Spirits illuminated cabinet + bar counter */
  function wineCabinet(x, z) {
    const wine = group(office, x, 0, z);
    box(wine, ink, 0, 1.75, -0.05, 3.6, 3.45, 1.0, 0.08);
    box(wine, navy, 0, 1.85, 0.1, 3.3, 2.95, 0.76, 0.04);
    box(wine, '!#ffd89a', 0, 3.22, 0.12, 3.16, 0.06, 0.1);
    box(wine, '!#ffd89a', 0, 2.48, 0.12, 3.16, 0.05, 0.08);
    box(wine, '!#ffd89a', 0, 1.78, 0.12, 3.16, 0.05, 0.08);
    for (const sy of [1.1, 1.72, 2.42]) box(wine, sun, 0, sy, 0.18, 3.28, 0.07, 0.72, 0.02);
    const bottleColors = ['#265c4b', '#8f2532', '#c97b2b', '#22324a', '#7c2d4a', '#3a6db5'];
    for (let row = 0; row < 2; row++) {
      for (let b = 0; b < 9; b++) {
        const bx = -1.32 + b * 0.33;
        const by = (row === 0 ? 1.8 : 2.5) + 0.2;
        const col = bottleColors[(b + row * 2) % bottleColors.length];
        box(wine, col, bx, by, 0.28, 0.16, 0.42, 0.16, 0.04);
        box(wine, col, bx, by + 0.28, 0.28, 0.07, 0.16, 0.07, 0.02);
        box(wine, sun, bx, by + 0.36, 0.28, 0.075, 0.05, 0.075, 0.01);
      }
    }
    box(wine, top, 0, 1.16, 0.35, 3.55, 0.1, 0.92, 0.03);
    box(wine, '#c97b2b', -0.95, 1.38, 0.35, 0.32, 0.34, 0.32, 0.08);
    box(wine, sun, -0.95, 1.62, 0.35, 0.12, 0.14, 0.12, 0.03);
    for (let g = 0; g < 4; g++) {
      const gx = 0.05 + g * 0.34;
      box(wine, white, gx, 1.25, 0.42, 0.14, 0.03, 0.14, 0.01);
      box(wine, white, gx, 1.37, 0.42, 0.04, 0.22, 0.04);
      ball(wine, 'glass', gx, 1.54, 0.42, 0.11, 0.14, 0.11);
    }
    if (dark) {
      const wineGlow = new T.PointLight(0xffcb80, 6.5, 5.5);
      wineGlow.position.set(0, 2.5, 1.1);
      wine.add(wineGlow);
    }
    return wine;
  }

  /** Glass-partitioned Conference Room with table, 8 chairs, screen & desk phone */
  function conferenceRoom(x, z) {
    const meet = group(office, x, 0, z);
    box(meet, dark ? '#8291aa' : '#cdd8e8', 0, 0.085, 0, 8.2, 0.05, 7.4, 0.03);
    // West architectural glass partition wall
    box(meet, metal, -4.05, 1.85, -3.65, 0.12, 3.6, 0.12);
    box(meet, metal, -4.05, 1.85, 0.0, 0.12, 3.6, 0.12);
    box(meet, metal, -4.05, 1.85, 3.65, 0.12, 3.6, 0.12);
    box(meet, metal, -4.05, 3.62, 0, 0.12, 0.12, 7.4);
    box(meet, metal, -4.05, 0.14, 0, 0.12, 0.16, 7.4);
    box(meet, 'glass', -4.05, 1.88, -1.82, 0.05, 3.36, 3.5);
    box(meet, 'glass', -4.05, 1.88, 1.82, 0.05, 3.36, 3.5);
    // Conference table
    for (const dx of [-1.85, 1.85])
      for (const dz of [-0.75, 0.75]) {
        box(meet, navy, dx, 0.62, dz, 0.16, 1.18, 0.16, 0.03);
        box(meet, sun, dx, 0.14, dz, 0.18, 0.2, 0.18, 0.03);
      }
    box(meet, ink, 0, 1.14, 0, 4.5, 0.12, 2.1, 0.06);
    box(meet, top, 0, 1.26, 0, 4.7, 0.18, 2.28, 0.09);
    // Laptop, documents, water carafe & conference desk phone
    box(meet, navy, -1.1, 1.38, -0.35, 0.72, 0.04, 0.5, 0.02);
    box(meet, navy, -1.1, 1.62, -0.58, 0.72, 0.48, 0.04, 0.02).rotation.x = -0.18;
    box(meet, '!#2c4975', -1.1, 1.62, -0.55, 0.64, 0.4, 0.015);
    box(meet, white, 0.35, 1.38, 0.25, 0.58, 0.04, 0.42, 0.01);
    box(meet, coral, 0.95, 1.38, -0.25, 0.48, 0.05, 0.34, 0.01).rotation.y = 0.25;
    box(meet, skyBlue, 0, 1.56, 0, 0.24, 0.44, 0.24, 0.06);
    deskPhone(meet, 1.55, 1.35, 0.42, -0.35);
    for (const cx of [-1.25, 0, 1.25]) {
      studioChair(meet, cx, -1.78, 0, cobalt);
      studioChair(meet, cx, 1.78, Math.PI, cobalt);
    }
    studioChair(meet, -2.95, 0, Math.PI / 2, coral);
    studioChair(meet, 2.95, 0, -Math.PI / 2, sun);
    // Presentation screen / whiteboard
    const board = group(meet, 0.3, 0, -3.25);
    for (const lx of [-1.6, 1.6]) {
      box(board, metal, lx, 1.35, 0, 0.1, 2.6, 0.1);
      box(board, navy, lx, 0.1, 0, 0.16, 0.14, 0.85, 0.04);
    }
    box(board, navy, 0, 2.2, 0, 3.45, 1.72, 0.12, 0.05);
    box(board, '!#f7f9fc', 0, 2.2, 0.07, 3.22, 1.5, 0.03);
    for (let b = 0; b < 5; b++) {
      const bh = 0.25 + b * 0.16;
      box(board, [cobalt, skyBlue, sun, coral, cobalt][b], -1.1 + b * 0.32, 1.75 + bh / 2, 0.1, 0.2, bh, 0.02);
    }
    ball(board, coral, 0.92, 2.22, 0.1, 0.42, 0.42, 0.02);
    ball(board, sun, 1.05, 2.34, 0.11, 0.22, 0.22, 0.02);
    return meet;
  }

  /** Acoustic Call / Meeting Booth tucked cleanly against the back-left wall */
  function acousticBooth(x, z) {
    const booth = group(office, x, 0, z);
    box(booth, ink, 0, 0.16, 0, 3.3, 0.22, 2.95, 0.06);
    box(booth, ink, 0, 3.55, 0, 3.3, 0.26, 2.95, 0.08);
    box(booth, navy, -1.55, 1.86, 0, 0.22, 3.35, 2.88, 0.05);
    box(booth, navy, 1.55, 1.86, 0, 0.22, 3.35, 2.88, 0.05);
    box(booth, navy, 0, 1.86, -1.36, 3.24, 3.35, 0.22, 0.05);
    for (let s = 0; s < 10; s++) box(booth, '#445d85', -1.2 + s * 0.265, 1.85, -1.22, 0.15, 3.1, 0.08);
    box(booth, 'glass', 0, 1.86, 1.38, 2.88, 3.15, 0.06);
    box(booth, metal, -0.52, 1.86, 1.4, 0.07, 3.18, 0.09);
    box(booth, sun, -0.34, 1.72, 1.46, 0.06, 0.55, 0.08, 0.02);
    box(booth, '!#ff5d5d', 0, 3.56, 1.49, 0.72, 0.16, 0.05, 0.03);
    box(booth, '!#ffe7b1', 0, 3.38, 0, 1.4, 0.08, 0.55, 0.03);
    box(booth, coral, -0.82, 0.58, -0.15, 0.92, 0.74, 1.85, 0.14);
    box(booth, coral, -1.22, 1.12, -0.15, 0.28, 0.95, 1.85, 0.1);
    box(booth, top, 0.75, 1.24, -0.1, 1.12, 0.12, 1.75, 0.04);
    box(booth, navy, 0.75, 1.34, -0.1, 0.55, 0.04, 0.68, 0.02);
    box(booth, '!#6fb7ff', 0.96, 1.54, -0.1, 0.04, 0.4, 0.62, 0.01);
    deskPhone(booth, 0.75, 1.3, 0.55, -Math.PI / 2);
    if (dark) {
      const boothGlow = new T.PointLight(0xffdfb0, 5.5, 4.5);
      boothGlow.position.set(0, 2.9, 0.1);
      booth.add(boothGlow);
    }
    return booth;
  }

  /** 1:1 Life-Size Mecha / Designer Bot Figure on illuminated pedestal */
  function mechaFigure(x, z, rotY = 0.58) {
    const fig = group(office, x, 0, z);
    fig.rotation.y = rotY;
    ball(fig, navy, 0, 0.16, 0, 1.48, 0.2, 1.48);
    ball(fig, '!#6bd4ff', 0, 0.3, 0, 1.32, 0.06, 1.32);
    ball(fig, ink, 0, 0.4, 0, 1.26, 0.14, 1.26);
    ball(fig, sun, 0, 0.49, 0, 1.18, 0.03, 1.18);
    for (const side of [-1, 1]) {
      const sx = side * 0.34;
      box(fig, navy, sx, 0.62, 0.08, 0.36, 0.22, 0.6, 0.06);
      box(fig, white, sx, 1.05, 0.02, 0.32, 0.72, 0.34, 0.07);
      box(fig, coral, sx, 1.38, 0.17, 0.26, 0.22, 0.12, 0.04);
      box(fig, navy, sx, 1.62, 0, 0.28, 0.42, 0.28, 0.06);
    }
    box(fig, ink, 0, 1.88, 0, 0.88, 0.34, 0.48, 0.08);
    box(fig, white, 0, 2.34, 0, 1.06, 0.72, 0.58, 0.12);
    box(fig, cobalt, 0, 2.42, 0.26, 0.74, 0.42, 0.12, 0.05);
    ball(fig, '!#7ae6ff', 0, 2.42, 0.34, 0.16, 0.16, 0.05);
    box(fig, navy, 0, 2.38, -0.4, 0.76, 0.66, 0.28, 0.08);
    for (const side of [-1, 1]) {
      box(fig, cobalt, side * 0.76, 2.52, 0, 0.48, 0.46, 0.52, 0.1);
      box(fig, sun, side * 0.76, 2.74, 0, 0.5, 0.08, 0.48, 0.03);
      const armG = group(fig, side * 0.78, 2.28, 0.04);
      armG.rotation.z = side * 0.12;
      armG.rotation.x = side === 1 ? -0.35 : -0.1;
      box(armG, white, 0, -0.34, 0, 0.26, 0.66, 0.26, 0.06);
      box(armG, coral, 0, -0.68, 0.06, 0.28, 0.24, 0.28, 0.06);
    }
    const fHead = group(fig, 0, 2.98, 0.02);
    box(fHead, white, 0, 0, 0, 0.72, 0.62, 0.68, 0.16);
    box(fHead, navy, 0, -0.02, 0.24, 0.58, 0.28, 0.24, 0.06);
    box(fHead, '!#ffe082', 0, -0.02, 0.37, 0.46, 0.11, 0.03, 0.02);
    box(fHead, coral, 0, 0.32, 0.06, 0.18, 0.16, 0.56, 0.04);
    for (const side of [-1, 1]) {
      const vfin = box(fHead, sun, side * 0.28, 0.38, 0.32, 0.52, 0.07, 0.05, 0.02);
      vfin.rotation.z = side * 0.42;
    }
    if (dark) {
      const figGlow = new T.PointLight(0x7ae6ff, 5.2, 4.8);
      figGlow.position.set(0, 2.3, 1.0);
      fig.add(figGlow);
    }
    return fig;
  }

  /** Oscillating standing studio fan (returns { head, blades, phase } for animation) */
  function standingFan(x, z, rotY) {
    const f = group(office, x, 0, z);
    f.rotation.y = rotY;
    ball(f, navy, 0, 0.08, 0, 0.46, 0.08, 0.46);
    box(f, metal, 0, 0.96, 0, 0.08, 1.72, 0.08);
    const head = group(f, 0, 1.88, 0);
    box(head, navy, 0, 0, -0.14, 0.28, 0.26, 0.34, 0.08);
    for (let r = 0; r < 12; r++) {
      const ang = (r / 12) * Math.PI * 2;
      box(head, metal, Math.cos(ang) * 0.44, Math.sin(ang) * 0.44, 0.12, 0.05, 0.25, 0.1, 0.02).rotation.z = ang;
    }
    const blades = group(head, 0, 0, 0.12);
    ball(blades, sun, 0, 0, 0.04, 0.11, 0.11, 0.08);
    for (let b = 0; b < 4; b++) {
      const blade = box(blades, skyBlue, 0, 0, 0, 0.14, 0.38, 0.025, 0.01);
      const a = (b * Math.PI) / 2;
      blade.position.set(Math.cos(a) * 0.2, Math.sin(a) * 0.2, 0);
      blade.rotation.z = a + Math.PI / 2;
    }
    return { head, blades, phase: x * 0.37 };
  }

  /** Hot/Cold Water Dispenser */
  function waterDispenser(x, z, rotY = 0) {
    const wd = group(office, x, 0, z);
    wd.rotation.y = rotY;
    box(wd, white, 0, 0.85, 0, 0.66, 1.62, 0.66, 0.07);
    box(wd, navy, 0, 0.42, 0.28, 0.54, 0.62, 0.14, 0.04);
    box(wd, ink, 0, 1.15, 0.24, 0.52, 0.46, 0.22, 0.04);
    box(wd, coral, -0.12, 1.28, 0.36, 0.07, 0.1, 0.08, 0.02);
    box(wd, cobalt, 0.12, 1.28, 0.36, 0.07, 0.1, 0.08, 0.02);
    box(wd, metal, 0, 0.96, 0.34, 0.48, 0.05, 0.16, 0.01);
    ball(wd, skyBlue, 0, 1.98, 0, 0.26, 0.34, 0.26);
    ball(wd, 'glass', 0, 2.02, 0, 0.3, 0.4, 0.3);
    box(wd, cobalt, 0, 1.68, 0, 0.34, 0.12, 0.34, 0.04);
    box(wd, white, 0.38, 1.25, 0.08, 0.14, 0.42, 0.14, 0.04);
    return wd;
  }

  /** Hexagonal Honeycomb Wall Shelf + Trophy Credenza underneath */
  function honeycombShowcase(x, zWall) {
    const honey = group(office, x, 2.85, zWall);
    const hexCenters = [
      [0, 0],
      [-0.92, 0],
      [0.92, 0],
      [-0.46, 0.8],
      [0.46, 0.8],
      [-0.46, -0.8],
      [0.46, -0.8],
    ];
    for (const [idx, [hx, hy]] of hexCenters.entries()) {
      const cell = group(honey, hx, hy, 0);
      for (let s = 0; s < 6; s++) {
        const a = (s * Math.PI) / 3;
        const edge = box(cell, idx % 2 ? sun : top, Math.cos(a) * 0.44, Math.sin(a) * 0.44, 0.14, 0.06, 0.52, 0.34, 0.015);
        edge.rotation.z = a;
      }
      if (idx === 0) trophy(cell, 0, -0.34, 0.16, 0.82, sun);
      else if (idx === 1) box(cell, coral, 0, -0.22, 0.16, 0.26, 0.26, 0.26, 0.05);
      else if (idx === 2) ball(cell, skyBlue, 0, -0.2, 0.16, 0.18, 0.18, 0.18);
      else if (idx === 3) trophy(cell, 0, -0.34, 0.16, 0.72, '#cfd8e3');
      else if (idx === 4) box(cell, cobalt, 0, -0.2, 0.16, 0.34, 0.22, 0.2, 0.04);
      else if (idx === 5) trophy(cell, 0, -0.34, 0.16, 0.72, '#d68c59');
    }
    const cab = group(office, x, 0, zWall + 0.6);
    box(cab, ink, 0, 0.65, 0, 3.6, 1.25, 1.05, 0.07);
    box(cab, top, 0, 1.32, 0, 3.72, 0.12, 1.15, 0.04);
    trophy(cab, -1.1, 1.38, 0.05, 1.25, sun);
    trophy(cab, -0.35, 1.38, 0.05, 1.05, '#cfd8e3');
    trophy(cab, 0.35, 1.38, 0.05, 0.95, '#d68c59');
    trophy(cab, 1.1, 1.38, 0.05, 1.15, sun);
    return { honey, cab };
  }

  /**
   * Redesigned architectural studio bookcase (replaces old boxy shelf):
   * - tall=false (~1.62m): under-window low console with asymmetric cubby bays & curated styling
   * - tall=true  (~3.18m): full-height 4-tier executive library wall unit with LED accent
   */
  function studioBookcase(x, z, w, tall = false) {
    const shelf = group(office, x, 0, z);
    const tiers = tall ? 4 : 2;
    const tierH = 0.72;
    const totalH = 0.16 + tiers * tierH + 0.1;
    const d = tall ? 0.92 : 0.96;
    const cols = Math.max(2, Math.round(w / 1.55));
    const colW = (w - 0.16) / cols;

    // Back panel + plinth base + brass feet shadow recess
    box(shelf, navy, 0, 0.09, 0, w - 0.12, 0.16, d - 0.12, 0.02);
    box(shelf, ink, 0, 0.16 + (tiers * tierH) / 2, -d / 2 + 0.06, w, tiers * tierH, 0.12, 0.03);
    // Outer side walls & internal architectural bay dividers
    for (let c = 0; c <= cols; c++) {
      const cx = -w / 2 + 0.08 + c * colW;
      box(shelf, ink, cx, 0.16 + (tiers * tierH) / 2, 0.02, 0.1, tiers * tierH, d - 0.06, 0.02);
    }
    // Horizontal shelves with thin brass front lip trim
    for (let t = 0; t <= tiers; t++) {
      const sy = 0.16 + t * tierH;
      const isTop = t === tiers;
      box(shelf, isTop ? top : white, 0, sy, 0.04, w + (isTop ? 0.12 : 0.02), isTop ? 0.11 : 0.065, d + (isTop ? 0.12 : 0.04), 0.025);
      if (!isTop && t > 0) box(shelf, sun, 0, sy, d / 2 + 0.05, w - 0.08, 0.02, 0.02);
    }
    if (tall && dark) {
      box(shelf, '!#ffe0a6', 0, 0.16 + tiers * tierH - 0.08, 0.08, w - 0.3, 0.04, 0.06);
    }

    // Curated mixed styling per bay (book clusters + angled book + horizontal stack + art objects)
    const bookPalette = [cobalt, white, sun, coral, skyBlue, navy];
    for (let t = 0; t < tiers; t++) {
      const baseY = 0.195 + t * tierH;
      for (let c = 0; c < cols; c++) {
        const bayX = -w / 2 + 0.08 + (c + 0.5) * colW;
        const style = (t * 3 + c) % 4;
        if (style === 0) {
          // Vertical book cluster + leaning book
          const nBooks = Math.max(3, Math.floor((colW - 0.35) / 0.16));
          for (let b = 0; b < nBooks; b++) {
            const bh = 0.36 + 0.11 * Math.abs(Math.sin(b * 2.1 + t + c));
            box(
              shelf,
              bookPalette[(b + t + c) % bookPalette.length],
              bayX - colW * 0.34 + b * 0.145,
              baseY + bh / 2,
              0.16,
              0.115,
              bh,
              0.38,
              0.015,
            );
          }
          const leaner = box(shelf, coral, bayX + colW * 0.24, baseY + 0.21, 0.16, 0.11, 0.42, 0.36, 0.015);
          leaner.rotation.z = 0.26;
        } else if (style === 1) {
          // Horizontal art-book stack + ceramic orb / trophy
          for (let s = 0; s < 3; s++) {
            box(shelf, [white, cobalt, sun][s], bayX - colW * 0.14, baseY + 0.045 + s * 0.075, 0.14, 0.52, 0.068, 0.36, 0.015);
          }
          ball(shelf, skyBlue, bayX - colW * 0.14, baseY + 0.34, 0.14, 0.11, 0.11, 0.11);
          trophy(shelf, bayX + colW * 0.25, baseY, 0.16, 0.72, (t + c) % 2 ? sun : '#cfd8e3');
        } else if (style === 2) {
          // Storage box + small vertical book pair
          box(shelf, navy, bayX + colW * 0.14, baseY + 0.17, 0.12, 0.48, 0.32, 0.44, 0.04);
          box(shelf, sun, bayX + colW * 0.14, baseY + 0.18, 0.35, 0.14, 0.035, 0.03);
          for (let b = 0; b < 3; b++) {
            const bh = 0.42 - b * 0.04;
            box(shelf, bookPalette[(b + c + 2) % bookPalette.length], bayX - colW * 0.32 + b * 0.13, baseY + bh / 2, 0.16, 0.105, bh, 0.36, 0.015);
          }
        } else {
          // Sculptural gallery bay: framed mini print + vertical books
          box(shelf, white, bayX - colW * 0.16, baseY + 0.24, 0.04, 0.42, 0.46, 0.05, 0.015);
          ball(shelf, coral, bayX - colW * 0.16, baseY + 0.27, 0.08, 0.11, 0.11, 0.015);
          for (let b = 0; b < 3; b++) {
            const bh = 0.38 + (b % 2) * 0.08;
            box(shelf, bookPalette[(b + t) % bookPalette.length], bayX + colW * 0.12 + b * 0.13, baseY + bh / 2, 0.16, 0.105, bh, 0.36, 0.015);
          }
        }
      }
    }
    return { shelf, topY: totalH };
  }

  /**
   * Sculpted Studio Grand Piano (Đại dương cầm) with curved tail rim, propped-open wing lid,
   * golden inner harp/soundboard + strings, 2-3 keyboard, brass pedal lyre & tufted bench.
   */
  function grandPiano(x, z, rotY = 0.62) {
    const p = group(office, x, 0, z);
    p.rotation.y = rotY;
    // Circular studio music rug beneath the grand piano
    ball(p, dark ? '#8493ab' : '#d2dceb', 0, 0.075, -0.3, 3.6, 0.035, 3.6);

    // 3 sculpted grand piano legs with brass casters
    const legs = [
      [-1.08, 0.95],
      [1.08, 0.95],
      [-0.25, -1.75],
    ];
    for (const [lx, lz] of legs) {
      box(p, navy, lx, 0.52, lz, 0.18, 0.94, 0.18, 0.05);
      ball(p, sun, lx, 0.08, lz, 0.11, 0.07, 0.11);
    }
    // Central pedal lyre + 3 brass pedals
    for (const dx of [-0.18, 0.18]) box(p, navy, dx, 0.48, 0.68, 0.06, 0.82, 0.06, 0.02);
    box(p, navy, 0, 0.14, 0.68, 0.56, 0.12, 0.18, 0.03);
    for (const px of [-0.15, 0, 0.15]) box(p, sun, px, 0.14, 0.84, 0.055, 0.04, 0.2, 0.015);

    // Sculpted Grand Piano body: wide front keyboard case + sweeping curved bass tail
    box(p, navy, 0, 1.18, 0.58, 2.52, 0.46, 1.38, 0.1);
    box(p, navy, -0.34, 1.18, -0.58, 1.84, 0.46, 1.48, 0.14);
    ball(p, navy, -0.26, 1.18, -1.32, 0.95, 0.23, 1.05);
    // Curved treble cheek bridge smoothly joining front to tail
    const curve = box(p, navy, 0.62, 1.18, -0.45, 0.72, 0.46, 1.15, 0.14);
    curve.rotation.y = 0.52;

    // Golden cast-iron harp / soundboard & strings inside the open rim
    box(p, sun, -0.18, 1.38, -0.28, 1.85, 0.06, 1.85, 0.08);
    ball(p, sun, -0.26, 1.38, -1.18, 0.78, 0.03, 0.84);
    for (let s = 0; s < 10; s++) {
      const sx = -0.92 + s * 0.17;
      const len = 1.95 - s * 0.11;
      box(p, '#f5d98e', sx, 1.43, 0.35 - len / 2, 0.018, 0.018, len);
    }

    // Propped-open Grand Wing Lid hinged along the left bass spine (x = -1.24)
    const lidHinge = group(p, -1.24, 1.44, -0.22);
    lidHinge.rotation.z = 0.54; // ~31 degrees open
    box(lidHinge, ink, 1.24, 0.04, 0.74, 2.52, 0.08, 1.38, 0.04);
    box(lidHinge, ink, 0.9, 0.04, -0.38, 1.86, 0.08, 1.48, 0.06);
    ball(lidHinge, ink, 0.98, 0.04, -1.1, 0.94, 0.04, 1.02);
    // Brass lid prop stick supporting the raised treble edge
    const propStick = box(p, sun, 0.82, 1.92, -0.02, 0.045, 1.24, 0.045, 0.01);
    propStick.rotation.z = 0.24;

    // Protruding keyboard deck + full 2-3 white & black keys + music stand with open score
    box(p, navy, 0, 1.04, 1.42, 2.48, 0.2, 0.58, 0.05);
    box(p, white, 0, 1.15, 1.44, 2.24, 0.06, 0.42, 0.015);
    for (let k = 0; k < 21; k++) {
      if (k % 7 === 2 || k % 7 === 6) continue;
      box(p, '#141b29', -1.02 + k * 0.102, 1.2, 1.34, 0.055, 0.055, 0.22, 0.01);
    }
    // Open sheet music stand
    const stand = group(p, 0, 1.56, 1.08);
    stand.rotation.x = -0.26;
    box(stand, navy, 0, 0, 0, 1.18, 0.46, 0.04, 0.015);
    box(stand, white, -0.22, 0.02, 0.035, 0.38, 0.4, 0.02, 0.008);
    box(stand, white, 0.22, 0.02, 0.035, 0.38, 0.4, 0.02, 0.008);

    // Matching tufted studio piano bench
    const bench = group(p, 0, 0, 2.28);
    for (const dx of [-0.58, 0.58])
      for (const dz of [-0.26, 0.26]) box(bench, navy, dx, 0.36, dz, 0.1, 0.7, 0.1, 0.02);
    box(bench, coral, 0, 0.76, 0, 1.42, 0.19, 0.72, 0.07);
    return p;
  }

  /** Designer Pool / Billiards Table with raised cushion rails, 6 pockets, balls & cues */
  function poolTable(x, z) {
    const pool = group(office, x, 0, z);
    // Soft zone rug underneath
    box(pool, dark ? '#8493ab' : '#cfdbe9', 0, 0.082, 0, 5.6, 0.045, 3.7, 0.03);
    for (const dx of [-1.7, 1.7])
      for (const dz of [-0.85, 0.85]) {
        box(pool, navy, dx, 0.56, dz, 0.26, 1.08, 0.26, 0.05);
        box(pool, sun, dx, 0.12, dz, 0.28, 0.16, 0.28, 0.03);
      }
    // Lower apron + recessed emerald slate bed + 4 raised cushion rim rails
    box(pool, ink, 0, 1.06, 0, 4.02, 0.22, 2.2, 0.05);
    box(pool, '#256d5b', 0, 1.2, 0, 3.72, 0.08, 1.9, 0.02);
    for (const rz of [-1.04, 1.04]) box(pool, ink, 0, 1.26, rz, 4.18, 0.2, 0.24, 0.05);
    for (const rx of [-1.97, 1.97]) box(pool, ink, rx, 1.26, 0, 0.24, 0.2, 2.32, 0.05);
    // 6 pockets recessed into the rail corners & side centers
    for (const px of [-1.82, 0, 1.82])
      for (const pz of [-0.91, 0.91]) ball(pool, '#111827', px, 1.32, pz, 0.14, 0.05, 0.14);
    ball(pool, white, -1.05, 1.32, 0.08, 0.082);
    const rackCols = [sun, cobalt, coral, '#1e293b', skyBlue, coral, sun, cobalt, white, '#a855f7'];
    let bIdx = 0;
    for (let row = 0; row < 4; row++) {
      for (let j = 0; j <= row; j++) {
        ball(pool, rackCols[bIdx++ % rackCols.length], 0.58 + row * 0.155, 1.32, (j - row / 2) * 0.175, 0.08);
      }
    }
    const cue1 = box(pool, sun, -0.35, 1.38, 1.04, 2.3, 0.045, 0.045, 0.015);
    cue1.rotation.y = 0.08;
    const cue2 = box(pool, top, 0.3, 1.38, -1.04, 2.2, 0.045, 0.045, 0.015);
    cue2.rotation.y = -0.12;
    return pool;
  }

  /**
   * Designer Foosball Table with PROPER raised 4-wall rim, recessed green pitch,
   * goal cutouts, metallic rod bushings, abacus scoreboards, 2 teams & ball.
   */
  function foosballTable(x, z) {
    const foos = group(office, x, 0, z);
    // Sturdy angled-feel legs with brass feet & crossbars
    for (const dx of [-1.14, 1.14]) {
      for (const dz of [-0.66, 0.66]) {
        box(foos, navy, dx, 0.52, dz, 0.16, 1.02, 0.16, 0.03);
        box(foos, sun, dx, 0.1, dz, 0.18, 0.14, 0.18, 0.02);
      }
      box(foos, metal, dx, 0.34, 0, 0.08, 0.08, 1.22);
    }
    // Recessed pitch base + white pitch markings
    box(foos, navy, 0, 1.04, 0, 2.52, 0.12, 1.4, 0.03);
    box(foos, '#347858', 0, 1.12, 0, 2.38, 0.05, 1.28, 0.01);
    box(foos, white, 0, 1.15, 0, 0.035, 0.01, 1.24);
    for (const gx of [-1.02, 1.02]) {
      box(foos, white, gx, 1.15, 0, 0.025, 0.01, 0.64);
      box(foos, white, gx + (gx < 0 ? -0.12 : 0.12), 1.15, 0.32, 0.24, 0.01, 0.025);
      box(foos, white, gx + (gx < 0 ? -0.12 : 0.12), 1.15, -0.32, 0.24, 0.01, 0.025);
    }

    // RAISED 4-WALL RIM rising 0.34m above the pitch (1.12 -> 1.46) with sleek top rail caps
    for (const rz of [-0.71, 0.71]) {
      box(foos, ink, 0, 1.26, rz, 2.74, 0.42, 0.14, 0.04);
      box(foos, top, 0, 1.48, rz, 2.78, 0.055, 0.17, 0.02);
    }
    // End walls split around recessed goal mouths + crossbar top rail
    for (const rx of [-1.3, 1.3]) {
      for (const gz of [-0.47, 0.47]) box(foos, ink, rx, 1.26, gz, 0.14, 0.42, 0.46, 0.03);
      // Goal header bar & recessed dark goal cavity
      box(foos, ink, rx, 1.4, 0, 0.14, 0.14, 0.54, 0.02);
      box(foos, '#131b2c', rx + (rx < 0 ? -0.02 : 0.02), 1.22, 0, 0.1, 0.22, 0.46, 0.02);
      box(foos, top, rx, 1.48, 0, 0.17, 0.055, 1.58, 0.02);
      // Abacus scoreboard beads above each goal
      box(foos, metal, rx, 1.54, 0, 0.03, 0.03, 0.62);
      for (let b = 0; b < 5; b++) {
        box(foos, rx < 0 ? coral : cobalt, rx, 1.54, -0.22 + b * 0.11, 0.06, 0.075, 0.06, 0.015);
      }
    }

    // 6 steel rods passing cleanly through metallic rim bushings + handles + 2 teams
    const rodXs = [-0.96, -0.58, -0.19, 0.19, 0.58, 0.96];
    rodXs.forEach((rx, rIdx) => {
      const isRed = rIdx % 2 === 0;
      box(foos, metal, rx, 1.34, 0, 0.036, 0.036, 2.28);
      // Rim grommet bushings on both long walls
      for (const bz of [-0.71, 0.71]) box(foos, sun, rx, 1.34, bz, 0.08, 0.08, 0.17, 0.02);
      box(foos, isRed ? coral : cobalt, rx, 1.34, isRed ? 1.18 : -1.18, 0.085, 0.085, 0.24, 0.025);
      const players = rIdx === 0 || rIdx === 5 ? [0] : [-0.36, 0, 0.36];
      for (const pz of players) {
        box(foos, isRed ? coral : cobalt, rx, 1.31, pz, 0.09, 0.21, 0.09, 0.02);
        ball(foos, white, rx, 1.44, pz, 0.055);
      }
    });
    ball(foos, white, 0, 1.19, 0, 0.055);
    return foos;
  }

  /** Podcast / TikTok Filming Rig (Ring Light + Cinema Camera + Clapperboard Cart) */
  function filmingRig(x, z, rotY = 0.55) {
    const rig = group(office, x, 0, z);
    rig.rotation.y = rotY;
    for (let l = 0; l < 3; l++) {
      const a = (l * Math.PI * 2) / 3;
      const leg = box(rig, metal, Math.cos(a) * 0.34, 0.42, Math.sin(a) * 0.34, 0.06, 0.96, 0.06);
      leg.rotation.z = Math.cos(a) * 0.35;
      leg.rotation.x = -Math.sin(a) * 0.35;
    }
    box(rig, metal, 0, 1.48, 0, 0.07, 1.5, 0.07);
    for (let r = 0; r < 14; r++) {
      const a = (r / 14) * Math.PI * 2;
      box(rig, '!#fff4d9', Math.cos(a) * 0.44, 2.38 + Math.sin(a) * 0.44, 0, 0.12, 0.21, 0.08, 0.03).rotation.z = a;
    }
    box(rig, navy, 0, 2.35, -0.12, 0.32, 0.24, 0.38, 0.05);
    ball(rig, metal, 0, 2.35, 0.12, 0.11, 0.11, 0.16);
    const cart = group(office, x - 2.2, 0, z - 0.3);
    box(cart, ink, 0, 0.58, 0, 1.55, 1.05, 0.95, 0.08);
    box(cart, top, 0, 1.14, 0, 1.62, 0.1, 1.0, 0.03);
    box(cart, navy, -0.25, 1.46, 0, 0.62, 0.5, 0.08, 0.02).rotation.y = 0.3;
    box(cart, white, -0.25, 1.72, 0, 0.62, 0.1, 0.08, 0.01).rotation.y = 0.3;
    box(cart, coral, 0.42, 1.36, 0.1, 0.3, 0.36, 0.3, 0.06);
    return rig;
  }

  /**
   * Whisper-subtle interior studio walkway along the foreground (flush tonal runner
   * with hairline brass inlays and widely spaced minimalist bamboo troughs — no outdoor bollards).
   */
  function subtlePathway(z = 13.4) {
    const path = group(office, 0, 0, z);
    // Flush low-contrast floor runner (~4% tone shift from floor planks)
    box(path, dark ? '#929eb3' : '#d8dfe9', 0, 0.066, 0, 72, 0.016, 2.5, 0);
    // Ultra-thin inlaid brass hairline strips flush with the floor
    for (const dz of [-1.25, 1.25]) {
      box(path, dark ? '#8693a8' : '#c6d0df', 0, 0.072, dz, 72, 0.012, 0.055);
      box(path, sun, 0, 0.076, dz, 72, 0.008, 0.022);
    }
    // Subtle flush terrazzo seam accents every 4.5m
    for (let s = -7; s <= 7; s++) {
      box(path, dark ? '#8a96ab' : '#cfd8e5', s * 4.5, 0.073, 0, 0.035, 0.01, 2.42);
    }
    // Three widely spaced, refined bamboo troughs anchoring the far-front edge
    for (const bx of [-12.5, 0.2, 13.0]) {
      plants.bambooTrough(bx, z + 2.15, 2.7, 0.06);
    }
    return path;
  }

  return {
    studioChair,
    studioBookcase,
    trophy,
    deskPhone,
    certificate,
    executiveLCabinet,
    teamTableProps,
    wineCabinet,
    conferenceRoom,
    acousticBooth,
    mechaFigure,
    standingFan,
    waterDispenser,
    honeycombShowcase,
    grandPiano,
    poolTable,
    foosballTable,
    filmingRig,
    subtlePathway,
  };
}
