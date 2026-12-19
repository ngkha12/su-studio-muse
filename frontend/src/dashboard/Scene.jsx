import { useEffect, useRef, useState } from 'react';
import { RotateCcw, RotateCw, Crown, Maximize, Minimize } from 'lucide-react';
import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import Sky from './Sky';
import { createPlants } from './scene/plants';
import { createProps } from './scene/props';

function build(canvas, staff, onSelect, labels, control, dark) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  // Furniture and lights stay static; reuse the shadow map while bots, clock & fans animate.
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  renderer.shadowMap.type = T.PCFShadowMap;

  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-10, 10, 7, -7, 0.1, 140);

  // Day: warm sunlight through windows. Night: cool moonlight + warm interior accent lamps.
  const light = new T.DirectionalLight(dark ? 0xa9bcff : 0xfff4e2, dark ? 0.85 : 2.25);
  light.position.set(-8, 14, 9);
  light.castShadow = true;
  light.shadow.mapSize.set(2048, 2048);
  Object.assign(light.shadow.camera, { left: -25, right: 25, top: 19, bottom: -19, near: 0.1, far: 58 });
  light.shadow.normalBias = 0.035;
  light.shadow.radius = 3;
  const rim = new T.DirectionalLight(dark ? 0x6f86d6 : 0xcfe3ff, dark ? 0.7 : 1);
  rim.position.set(6, 6, -8);
  scene.add(
    light,
    rim,
    new T.HemisphereLight(dark ? 0x5a6bb0 : 0xe6f1ff, dark ? 0x1b2036 : 0xd2ccc2, dark ? 1.05 : 1.7),
  );

  const geometry = new Map();
  const materials = new Map();
  const sphere = new T.SphereGeometry(1, 16, 12);

  function group(parent, x, y, z) {
    const g = new T.Group();
    g.position.set(x, y, z);
    parent.add(g);
    return g;
  }

  function mesh(parent, shape, color, x, y, z) {
    if (!materials.has(color)) {
      const mat =
        color === 'shade'
          ? new T.MeshBasicMaterial({ color: 0x0b1230, transparent: true, opacity: 0.2, depthWrite: false })
          : color === 'glass'
            ? new T.MeshStandardMaterial({
                color: dark ? '#8eb4df' : '#d5e9fb',
                roughness: 0.18,
                metalness: 0.12,
                transparent: true,
                opacity: dark ? 0.22 : 0.28,
                depthWrite: false,
              })
            : color.startsWith('!')
              ? new T.MeshBasicMaterial({ color: color.slice(1) })
              : new T.MeshStandardMaterial({ color, roughness: 0.72 });
      materials.set(color, mat);
    }
    const obj = new T.Mesh(shape, materials.get(color));
    obj.castShadow = obj.receiveShadow = !obj.material.isMeshBasicMaterial && color !== 'glass';
    obj.position.set(x, y, z);
    parent.add(obj);
    return obj;
  }

  function box(parent, color, x, y, z, w, h, d, r = 0) {
    const key = [w, h, d, r].join();
    if (!geometry.has(key))
      geometry.set(key, r ? new RoundedBoxGeometry(w, h, d, 2, r) : new T.BoxGeometry(w, h, d));
    return mesh(parent, geometry.get(key), color, x, y, z);
  }

  function ball(parent, color, x, y, z, w, h = w, d = w) {
    const obj = mesh(parent, sphere, color, x, y, z);
    obj.scale.set(w, h, d);
    return obj;
  }

  // Su Studio color system: deep ink/navy, crisp white, cool slate, sun brass, cobalt, coral.
  const palette = {
    navy: '#22324a',
    metal: '#5a6272',
    white: '#f3f5f8',
    ink: '#2a3d5c',
    sun: '#d9a441',
    cobalt: '#3a6db5',
    coral: '#d0614a',
    skyBlue: '#9cc3e6',
    top: dark ? '#c9d3df' : '#dfe7f0',
    plaster: dark ? '#b8c1d0' : '#f1f4f8',
  };
  const { navy, metal, white, ink, sun, cobalt, coral, skyBlue, top, plaster } = palette;
  const kit = { group, box, ball, palette };

  const office = group(scene, 0, 0, 0);
  const plants = createPlants(kit, office);
  const props = createProps(kit, plants, office, dark);

  // --- ARCHITECTURE: EXPANDED FLOOR (72m × 38.4m), BACK WALL & TWO SKY WINDOWS ---
  for (let i = 0; i < 96; i++) {
    box(
      office,
      (dark ? ['#9ea9ba', '#96a2b5'] : ['#e4e8ed', '#dde2e8'])[i % 2],
      0.75 * i - 35.625,
      0.02,
      13.2,
      0.742,
      0.08,
      38.4,
    );
  }
  // Back wall spans -36..+36 with cut-outs for win1 (x=4.7, w=5.16) & win2 (x=20.6, w=4.8)
  box(office, plaster, -16.94, 2.13, -5.55, 38.12, 4.3, 0.3, 0.04);
  box(office, plaster, 4.7, 0.93, -5.55, 5.16, 1.9, 0.3, 0.02);
  box(office, plaster, 4.7, 4.1, -5.55, 5.16, 0.36, 0.3, 0.02);
  box(office, plaster, 12.74, 2.13, -5.55, 10.92, 4.3, 0.3, 0.04);
  box(office, plaster, 20.6, 0.93, -5.55, 4.8, 1.9, 0.3, 0.02);
  box(office, plaster, 20.6, 4.1, -5.55, 4.8, 0.36, 0.3, 0.02);
  box(office, plaster, 29.5, 2.13, -5.55, 13.0, 4.3, 0.3, 0.04);
  box(office, ink, 0, 0.23, -5.35, 72, 0.3, 0.14);
  // Left slatted architectural wall spanning Executive & Left Studio wings (-36..-1.8)
  box(office, ink, -18.9, 2.19, -5.33, 34.2, 4.23, 0.16);
  for (let i = 0; i < 120; i++) box(office, '#344a6d', -30.5 + i * 0.24, 2.19, -5.2, 0.165, 4.22, 0.12);

  function windowFrame(cx, w) {
    const win = group(office, cx, 2.9, -5.55);
    for (const y of [-0.99, 0.99]) box(win, white, 0, y, 0, w, 0.1, 0.34, 0.02);
    for (const x of [-w / 2 + 0.05, w / 2 - 0.05]) box(win, white, x, 0, 0, 0.1, 2.04, 0.34, 0.02);
    for (const x of [-w / 6, w / 6]) box(win, white, x, 0, 0.04, 0.08, 1.94, 0.12, 0.02);
    box(win, white, 0, -1.06, 0.14, w + 0.2, 0.09, 0.38, 0.02);
  }
  windowFrame(4.7, 5.16);
  windowFrame(20.6, 4.8);

  // Real-Time Vietnam Wall Clock (UTC+7) centered between Executive Wing & Team Bullpen
  const clock = group(office, -0.35, 3.05, -5.06);
  ball(clock, sun, 0, 0, 0, 0.78, 0.78, 0.08);
  ball(clock, white, 0, 0, 0.04, 0.71, 0.71, 0.08);
  for (let m = 0; m < 12; m++) {
    const a = (m / 12) * Math.PI * 2;
    const major = m % 3 === 0;
    const tick = box(
      clock,
      major ? navy : metal,
      Math.sin(a) * 0.57,
      Math.cos(a) * 0.57,
      0.11,
      major ? 0.045 : 0.025,
      major ? 0.12 : 0.075,
      0.02,
    );
    tick.rotation.z = -a;
  }
  const hourHand = group(clock, 0, 0, 0.13);
  box(hourHand, navy, 0, 0.17, 0, 0.06, 0.38, 0.025, 0.01);
  const minuteHand = group(clock, 0, 0, 0.15);
  box(minuteHand, navy, 0, 0.24, 0, 0.042, 0.54, 0.025, 0.01);
  const secondHand = group(clock, 0, 0, 0.17);
  box(secondHand, coral, 0, 0.22, 0, 0.022, 0.62, 0.018);
  ball(clock, sun, 0, 0, 0.19, 0.068);
  function updateClockVN() {
    const vnMs = Date.now() + 7 * 3600000;
    const sec = (vnMs / 1000) % 60;
    const min = (vnMs / 60000) % 60;
    const hr = (vnMs / 3600000) % 12;
    secondHand.rotation.z = -(sec / 60) * Math.PI * 2;
    minuteHand.rotation.z = -(min / 60) * Math.PI * 2;
    hourHand.rotation.z = -(hr / 12) * Math.PI * 2;
  }
  updateClockVN();

  function lamp(x, z, s = 0.96) {
    const g = group(office, x, 0, z);
    g.scale.setScalar(s);
    ball(g, metal, 0, 0.12, 0, 0.49, 0.09, 0.49);
    box(g, sun, 0, 1.58, 0, 0.09, 3, 0.09);
    ball(g, '!#ffe7b1', 0, 3.17, 0, 0.53, 0.53, 0.53);
    ball(g, sun, 0, 2.78, 0, 0.32, 0.15, 0.32);
    const bulb = new T.PointLight(0xffc98a, dark ? 10 : 2.5, 5.2);
    bulb.position.set(0, 3.05, 0.17);
    g.add(bulb);
  }

  function table(x, z, w, d, angle) {
    const t = group(office, x, 0.055, z);
    t.rotation.y = angle;
    for (const dx of [-1, 1])
      for (const dz of [-1, 1]) {
        box(t, navy, dx * (w / 2 - 0.32), 0.59, dz * (d / 2 - 0.29), 0.16, 1.18, 0.16, 0.035);
        box(t, sun, dx * (w / 2 - 0.32), 0.12, dz * (d / 2 - 0.29), 0.18, 0.23, 0.18, 0.035);
      }
    box(t, ink, 0, 1.1, 0, w - 0.13, 0.13, d - 0.13, 0.06);
    box(t, top, 0, 1.23, 0, w, 0.2, d, 0.095);
    return t;
  }

  // ============================================================================
  // MASTER FLOOR PLAN — 6 ARCHITECTURAL ZONES
  // ============================================================================

  // --- ZONE A: EXECUTIVE SUITE (Head Muse 0 + Left-Arm L-Shaped Library, open toward Team) ---
  props.executiveLCabinet();
  props.certificate(-10.75, 3.12, -5.12, sun, true); // Golden Play Button
  props.certificate(-10.75, 2.0, -5.12, coral, false);

  const lead = table(-5.45, -0.88, 4.67, 1.92, 0.16);
  box(lead, ink, 0, 0.74, 0.84, 4.2, 0.71, 0.12, 0.04);
  box(lead, sun, 0, 0.95, 0.91, 4.1, 0.044, 0.04);
  props.deskPhone(lead, 1.68, 1.33, -0.25, -0.3);
  plants.deskSucculent(-3.65, -0.61, 1.39, white);

  plants.snakePlant(-9.22, 0.48);

  // Executive Reading Lounge (front of Head's desk)
  box(office, dark ? '#8d9bb3' : '#c4d2e3', -7.25, 0.091, 3.4, 5.6, 0.055, 4.25, 0.03);
  const sofa = group(office, -8.45, 0.17, 3.4);
  box(sofa, cobalt, 0, 0.42, 0, 1.86, 0.61, 3.4, 0.21);
  box(sofa, cobalt, -0.76, 0.96, 0, 0.45, 1.59, 3.42, 0.19);
  for (const side of [-1, 1]) {
    box(sofa, cobalt, 0, 0.74, side * 1.54, 1.85, 0.95, 0.37, 0.16);
    box(sofa, '#5b86c6', 0.18, 0.77, side * 0.66, 1.42, 0.37, 1.3, 0.15);
    box(sofa, side === 1 ? '#e7b35a' : white, -0.29, 1.25, side * 0.92, 0.37, 0.85, 0.83, 0.15).rotation.z = 0.27;
  }
  box(office, ink, -6.2, 0.46, 3.4, 0.64, 0.76, 1.26, 0.16);
  box(office, top, -6.2, 0.89, 3.4, 1.35, 0.15, 2.27, 0.07);
  plants.deskSucculent(-6.18, 2.95, 0.96, white);
  box(office, coral, -6.18, 1.0, 3.88, 0.84, 0.085, 0.47, 0.025).rotation.y = -0.23;
  const chair = group(office, -6.15, 0.17, 6.25);
  chair.rotation.y = Math.PI * 0.92;
  box(chair, cobalt, 0, 0.4, 0, 1.65, 0.56, 1.55, 0.18);
  box(chair, cobalt, 0, 0.92, -0.62, 1.65, 1.35, 0.38, 0.16);
  box(chair, '#5b86c6', 0, 0.74, 0.12, 1.25, 0.32, 1.15, 0.14);
  box(chair, '#e7b35a', 0, 1.12, -0.32, 0.68, 0.62, 0.26, 0.12);
  plants.monstera(-10.15, 2.2);
  lamp(-9.75, 5.2, 0.96);

  // --- ZONE B: OPEN TEAM BULLPEN (Muses 1–4) ---
  const bc1 = props.studioBookcase(4.7, -4.74, 5.16, false);
  props.trophy(office, 3.15, bc1.topY, -4.72, 1.08, sun);
  props.trophy(office, 3.8, bc1.topY, -4.72, 0.9, '#cfd8e3');
  plants.deskSucculent(6.65, -4.62, bc1.topY, white);
  plants.fiddleTree(8.35, -4.15);

  box(office, dark ? '#8796ad' : '#d2dceb', 3.0, 0.085, 1.15, 10.6, 0.05, 7.2, 0.03);
  table(3.0, 0.84, 7.64, 4.46, 0);
  props.teamTableProps(3.0, 0.84, 1.385);
  lamp(8.8, -1.75, 0.98);
  plants.monstera(8.75, 4.55);

  // --- ZONE C: LEFT STUDIO (Call Booth, Honeycomb Trophy Wall, 1:1 Figure & Grand Piano Lounge) ---
  props.acousticBooth(-14.6, -3.55); // Tucked snugly against back wall (no dead space behind!)
  props.waterDispenser(-11.95, -4.35, 0);
  props.honeycombShowcase(-19.8, -5.1);
  plants.snakePlant(-22.3, -4.2);

  props.mechaFigure(-13.8, 1.8, 0.52);
  plants.fiddleTree(-17.4, -0.1);
  props.grandPiano(-19.4, 5.8, 0.58);
  lamp(-22.3, 3.3, 0.96);
  plants.monstera(-22.5, 7.5);
  const rig = props.filmingRig(-12.2, 8.6, 0.55);
  props.deskPhone(office, -14.2, 1.19, 8.3, 0.35);

  // --- ZONE D: RIGHT WING (Coffee Bar, Wine Cabinet & Glass Conference Room) ---
  const bar = group(office, 10.6, 0, -4.45);
  box(bar, ink, 0, 0.82, 0, 3.2, 1.52, 1.15, 0.07);
  box(bar, top, 0, 1.62, 0, 3.32, 0.14, 1.26, 0.04);
  box(bar, navy, -0.75, 2.1, -0.05, 0.65, 0.85, 0.65, 0.08);
  box(bar, metal, -0.75, 2.1, 0.28, 0.42, 0.45, 0.12, 0.03);
  box(bar, coral, -0.75, 1.82, 0.34, 0.18, 0.22, 0.18, 0.04);
  box(bar, white, 0.15, 1.84, 0.15, 0.2, 0.24, 0.2, 0.05);
  box(bar, sun, 0.52, 1.84, 0.05, 0.2, 0.24, 0.2, 0.05);
  for (let j = 0; j < 2; j++) {
    const frame = group(office, 9.75 + j * 1.9, 2.95, -5.36);
    box(frame, ink, 0, 0, 0, 1.55, 1.85, 0.1, 0.03);
    box(frame, white, 0, 0, 0.06, 1.4, 1.7, 0.04);
    ball(frame, j ? coral : cobalt, 0, 0.22, 0.1, 0.4, 0.4, 0.02);
    box(frame, j ? sun : skyBlue, 0, -0.4, 0.1, 1.0, 0.52, 0.02);
  }
  for (const bx of [10.0, 11.3]) {
    const stool = group(office, bx, 0, -2.55);
    ball(stool, navy, 0, 0.08, 0, 0.36, 0.06, 0.36);
    box(stool, metal, 0, 0.54, 0, 0.09, 0.92, 0.09);
    ball(stool, sun, 0, 0.38, 0, 0.26, 0.035, 0.26);
    ball(stool, coral, 0, 1.04, 0, 0.42, 0.13, 0.42);
  }
  props.waterDispenser(12.75, -4.45, 0);
  props.wineCabinet(15.1, -4.55);

  const bc2 = props.studioBookcase(20.6, -4.74, 4.8, false);
  props.trophy(office, 19.3, bc2.topY, -4.72, 1.15, sun);
  props.trophy(office, 20.05, bc2.topY, -4.72, 0.95, '#cfd8e3');
  props.trophy(office, 20.75, bc2.topY, -4.72, 0.85, '#d68c59');
  plants.deskSucculent(22.35, -4.62, bc2.topY, white);
  plants.snakePlant(23.8, -4.15);

  props.certificate(24.6, 3.15, -5.36, sun, true);
  props.certificate(26.2, 3.15, -5.36, coral, false);
  props.certificate(24.6, 2.05, -5.36, cobalt, false);
  props.certificate(26.2, 2.05, -5.36, sun, false);

  props.conferenceRoom(16.4, 2.8);
  plants.fiddleTree(21.4, 4.8);
  lamp(21.2, -0.6, 0.96);

  // --- ZONE E: FRONT RECREATION & BREAKOUT STRIP ---
  props.poolTable(-1.8, 8.9);
  ball(office, coral, -5.2, 0.42, 8.8, 0.76, 0.42, 0.76);
  ball(office, sun, 1.9, 0.42, 6.2, 0.72, 0.4, 0.72);
  plants.monstera(-5.8, 10.4);

  const lounge2 = group(office, 5.6, 0, 8.9);
  ball(lounge2, dark ? '#8796ad' : '#d2dceb', 0, 0.085, 0, 3.15, 0.04, 3.15);
  ball(lounge2, navy, 0, 0.14, 0, 0.72, 0.1, 0.72);
  box(lounge2, metal, 0, 0.64, 0, 0.2, 1.0, 0.2);
  ball(lounge2, top, 0, 1.16, 0, 1.55, 0.12, 1.55);
  box(lounge2, cobalt, -0.45, 1.27, 0.25, 0.62, 0.05, 0.45, 0.02).rotation.y = 0.4;
  box(lounge2, sun, 0.45, 1.34, -0.22, 0.2, 0.24, 0.2, 0.05);
  box(lounge2, coral, 0.18, 1.34, -0.48, 0.2, 0.24, 0.2, 0.05);
  plants.deskSucculent(5.6, 8.9, 1.23, white);
  props.studioChair(lounge2, -2.0, -0.2, Math.PI / 2, skyBlue);
  props.studioChair(lounge2, 2.0, 0.2, -Math.PI / 2, coral);
  props.studioChair(lounge2, 0.1, 2.0, Math.PI, sun);

  props.foosballTable(13.8, 9.0);
  plants.snakePlant(10.3, 8.7);
  plants.fiddleTree(18.5, 9.1);
  lamp(10.6, 6.4, 0.94);

  // Two oscillating studio fans
  const fans = [
    props.standingFan(9.05, 0.75, -0.95),
    props.standingFan(-11.4, 3.8, 0.78),
  ];

  // --- ZONE F: SUBTLE FOREGROUND STUDIO PATHWAY ---
  props.subtlePathway(13.4);
  void rig;

  // ============================================================================
  // 5 ANIMATED MUSE BOTS & DESKS
  // ============================================================================
  const desks = staff.map(({ color }, i) => {
    const [x, z, angle] = [
      [-5.62, -1.74, 0.16],
      [1.09, -1.42, 0],
      [4.98, -1.42, 0],
      [-0.88, 1.73, Math.PI / 2],
      [6.88, 1.71, -Math.PI / 2],
    ][i];
    const desk = group(office, x, 0.055, z);
    desk.rotation.y = angle;
    desk.userData.agent = i;
    ball(desk, 'shade', 0, 0.034, -0.77, 1.1, 0.016, 0.8);
    box(desk, navy, -0.18, 0.52, -0.75, 0.2, 0.93, 0.2);
    ball(desk, navy, -0.18, 0.11, -0.75, 0.66, 0.08, 0.54);
    box(desk, color, -0.16, 1.345, 0.88, 1.65, 0.028, 1.16, 0.014);
    const hands = [],
      arms = [];
    box(desk, metal, -0.18, 1, -1.14, 1.56, 1.75, 0.36, 0.18);
    box(desk, color, -0.18, 0.97, -0.7, 1.22, 1.1, 0.78, 0.25);
    const head = group(desk, -0.18, 2.12, -0.64);
    head.rotation.order = 'YXZ';
    box(head, white, 0, 0, 0, 1.39, 1.08, 1.06, 0.32);
    box(head, '#1c2638', 0, 0, 0.41, 1.22, 0.83, 0.4, 0.19);
    for (const j of [-1, 1]) {
      box(head, '!' + color, j * 0.235, 0.02, 0.62, 0.11, 0.28, 0.06, 0.03);
      ball(head, color, j * 0.71, 0, -0.04, 0.16, 0.29, 0.28);
      const arm = ball(desk, color, -0.18 + j * 0.45, 1.49, 0.01, 0.127, 0.125, 0.53);
      arm.rotation.y = -j * 0.14;
      arms.push(arm);
      hands.push(ball(desk, white, -0.18 + j * 0.34, 1.556, 0.61, 0.19, 0.155, 0.34));
    }
    if (i === 0) {
      box(head, color, 0, 0.53, 0, 1.4, 0.14, 0.18, 0.06);
      for (const side of [-1, 1]) box(head, color, side * 0.7, 0.32, 0, 0.12, 0.48, 0.18, 0.05);
      box(head, navy, -0.66, -0.16, 0.36, 0.065, 0.06, 0.72);
      box(head, navy, -0.51, -0.16, 0.7, 0.32, 0.06, 0.07);
      ball(head, color, -0.35, -0.16, 0.7, 0.09);
    } else if (i === 3) {
      box(head, color, 0, 0.56, 0, 0.85, 0.18, 0.4, 0.04);
      for (const j of [-1, 0, 1]) box(head, color, j * 0.33, 0.71, 0, 0.2, 0.2, 0.4, 0.025);
    } else if (i === 4) {
      ball(head, '!' + color, 0, 0.83, 0, 0.22);
      box(head, metal, 0, 0.61, 0, 0.23, 0.17, 0.23, 0.04);
      for (const j of [-1, 1]) box(head, '!' + color, j * 0.36, 0.94, 0, 0.06, 0.16, 0.06).rotation.z = -j;
    } else {
      box(head, metal, 0, 0.64, 0, 0.05, 0.34, 0.05);
      ball(head, '!' + color, 0, 0.83, 0, 0.12);
      if (i === 2) {
        for (const j of [-1, 1]) box(head, color, j * 0.25, 0.02, 0.636, 0.43, 0.41, 0.04, 0.02);
        for (const j of [-1, 1]) box(head, navy, j * 0.25, 0.02, 0.66, 0.34, 0.32, 0.04, 0.02);
        for (const j of [-1, 1]) box(head, '!' + color, j * 0.25, 0.02, 0.686, 0.1, 0.21, 0.02);
        box(head, color, 0, 0.05, 0.66, 0.15, 0.06, 0.05);
      }
    }
    box(desk, navy, -0.18, 1.36, 0.81, 1.21, 0.07, 0.42, 0.03);
    for (let j = 0; j < 3; j++) box(desk, metal, -0.18, 1.405, 0.69 + 0.12 * j, 1, 0.02, 0.06);
    const monitor = group(desk, -0.18, 1.36, 1.3);
    monitor.rotation.y = Math.PI;
    monitor.scale.setScalar(0.82);
    box(monitor, navy, 0, 0.012, 0, 0.62, 0.025, 0.38, 0.01);
    box(monitor, navy, 0, 0.27, 0.04, 0.12, 0.54, 0.1);
    box(monitor, navy, 0, 0.65, 0, 1.38, 0.91, 0.13, 0.06);
    box(monitor, '!#1d2a44', 0, 0.65, 0.075, 1.23, 0.76, 0.02);
    box(monitor, metal, 0, 0.65, -0.08, 0.6, 0.42, 0.04, 0.04);
    ball(monitor, '!' + color, 0, 0.66, -0.105, 0.075, 0.075, 0.02);
    if (dark) {
      const glow = new T.PointLight(color, 1.4, 1.9);
      glow.position.set(0, 0.65, 0.4);
      monitor.add(glow);
    }
    if (i === 3) {
      for (let j = 0; j < 4; j++)
        for (let k = 0; k < 4; k++)
          box(monitor, (j + k) % 2 ? '!' + color : navy, j * 0.16 - 0.24, k * 0.16 + 0.41, 0.1, 0.16, 0.16, 0.03);
    } else if (i === 2) {
      for (let j = 0; j < 5; j++) {
        const h = 0.15 + 0.4 * Math.abs(Math.sin(j + i));
        box(monitor, '!' + color, j * 0.21 - 0.42, 0.34 + h / 2, 0.1, 0.125, h, 0.03);
      }
    } else if (i === 4) {
      for (const j of [-1, 1])
        for (const k of [-1, 1])
          box(monitor, k === j ? '!' + color : white, j * 0.26, k * 0.15 + 0.65, 0.1, 0.44, 0.2, 0.03);
    } else {
      for (const j of [-1, 1]) {
        ball(monitor, '!' + color, -0.42, 0.65 + j * 0.17, 0.1, 0.09);
        box(monitor, white, 0.06, 0.69 + j * 0.17, 0.1, 0.72, 0.05, 0.03);
        box(monitor, '!' + color, -0.06, 0.58 + j * 0.17, 0.1, 0.48, 0.05, 0.03);
      }
    }
    box(desk, color, -1.26, 1.54, 0.75, 0.34, 0.44, 0.34, 0.085);
    box(desk, navy, -1.26, 1.764, 0.75, 0.25, 0.014, 0.25);
    for (let j = 0; j < 3; j++)
      box(desk, j === 1 ? color : white, 0.95, 1.38 + 0.07 * j, 0.95, 0.62, 0.065, 0.4).rotation.y =
        -0.2 + j * 0.12;
    const screen = new T.Vector3(0, 0.65, 0.075);
    monitor.updateMatrix();
    screen.applyMatrix4(monitor.matrix);
    const screenPitch = Math.atan2(head.position.y - screen.y, screen.z - head.position.z);
    head.rotation.x = screenPitch;
    return { desk, head, hands, arms, screenPitch };
  });

  // ============================================================================
  // INTERACTION, CAMERA & RENDER LOOP
  // ============================================================================
  const ray = new T.Raycaster();
  function hit(e) {
    const rect = canvas.getBoundingClientRect();
    ray.setFromCamera(
      {
        x: ((e.clientX - rect.left) / rect.width) * 2 - 1,
        y: 1 - ((e.clientY - rect.top) / rect.height) * 2,
      },
      camera,
    );
    let obj = ray.intersectObjects(
      desks.map((d) => d.desk),
      true,
    )[0]?.object;
    while (obj && obj.userData.agent == null) obj = obj.parent;
    return obj?.userData.agent;
  }
  canvas.onclick = (e) => {
    if (!didDrag) onSelect(hit(e) ?? null);
  };
  canvas.onpointermove = (e) => {
    canvas.style.cursor = hit(e) == null ? 'grab' : 'pointer';
  };

  let angle = control.current.angle ?? -0.1,
    target = angle,
    zoom = control.current.fullscreen ? 1.28 : 1.0,
    targetZoom = zoom,
    dragging,
    didDrag = false,
    width,
    height,
    frame,
    previous = -100;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let dirty = true,
    previousIndex,
    visible = true;
  const visibility = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
  });
  visibility.observe(canvas);

  canvas.onpointerdown = (e) => {
    didDrag = false;
    if (hit(e) == null) dragging = [e.clientX, target];
  };
  canvas.addEventListener('pointermove', drag);
  function drag(e) {
    if (!e.buttons || !dragging) return;
    const dx = e.clientX - dragging[0];
    if (Math.abs(dx) > 4) didDrag = true;
    const maxAngle = control.current.fullscreen ? 0.52 : 0.34;
    if (didDrag) target = T.MathUtils.clamp(dragging[1] + dx * 0.004, -maxAngle, maxAngle);
  }
  function onWheel(e) {
    if (!control.current.fullscreen) return;
    e.preventDefault();
    targetZoom = T.MathUtils.clamp(targetZoom + e.deltaY * 0.0012, 0.72, 1.72);
    dirty = true;
  }
  canvas.addEventListener('wheel', onWheel, { passive: false });
  canvas.onpointerup = canvas.onpointerleave = () => {
    dragging = null;
  };
  control.current.rotate = (d) => {
    const maxAngle = control.current.fullscreen ? 0.52 : 0.34;
    target = T.MathUtils.clamp(target + d, -maxAngle, maxAngle);
  };
  control.current.setFullscreen = (isFs) => {
    control.current.fullscreen = isFs;
    targetZoom = isFs ? 1.28 : 1.0;
    if (!isFs) target = T.MathUtils.clamp(target, -0.34, 0.34);
    dirty = true;
  };

  const size = new ResizeObserver(() => {
    dirty = true;
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    renderer.setSize(width, height, false);
  });
  size.observe(canvas);
  const tagSize = new ResizeObserver(() => {
    dirty = true;
  });
  labels.current.forEach((label) => label && tagSize.observe(label));

  function placeTags() {
    const tags = desks
      .map(({ desk }, i) => {
        const element = labels.current[i];
        const p = desk.localToWorld(new T.Vector3(-0.18, 3.53, -0.64)).project(camera);
        return {
          element,
          x: ((p.x + 1) * width) / 2,
          y: ((1 - p.y) * height) / 2,
          half: element.offsetWidth / 2,
          h: element.offsetHeight,
        };
      })
      .sort((a, b) => a.x - b.x);
    for (let pass = 0; pass < 5; pass++) {
      for (const [i, a] of tags.entries()) {
        a.x = T.MathUtils.clamp(a.x, a.half + 3, width - a.half - 3);
        for (const b of tags.slice(i + 1)) {
          if (a.y - a.h > b.y + 4 || b.y - b.h > a.y + 4) continue;
          const gap = a.x + a.half + 4 - (b.x - b.half);
          if (gap > 0) {
            const shift = Math.min(gap * 0.5, width - b.half - 3 - b.x);
            a.x -= gap - shift;
            b.x += shift;
          }
        }
      }
    }
    for (const { element, x, y } of tags)
      element.style.transform = 'translate(-50%,-100%) translate(' + x + 'px,' + y + 'px)';
  }

  function render(t) {
    frame = requestAnimationFrame(render);
    if (!visible || !width || !height || t - previous < 33) return;
    const reduce = motion.matches;
    if (!dirty && angle === target && zoom === targetZoom && reduce && previousIndex === control.current.index) return;
    if (angle !== target || zoom !== targetZoom) dirty = true;
    previousIndex = control.current.index;
    previous = t;
    angle = reduce ? target : T.MathUtils.lerp(angle, target, 0.13);
    if (Math.abs(angle - target) < 0.0001) angle = target;
    zoom = reduce ? targetZoom : T.MathUtils.lerp(zoom, targetZoom, 0.12);
    if (Math.abs(zoom - targetZoom) < 0.0005) zoom = targetZoom;
    control.current.angle = angle;
    const half = Math.max(((10.3 + Math.abs(angle) * 2.2) * height) / width, 7.1 + Math.abs(angle) * 2.2) * zoom;
    camera.top = half;
    camera.bottom = -half;
    camera.right = (half * width) / height;
    camera.left = -camera.right;
    camera.position.set(22 * Math.sin(angle), 17.5, 22 * Math.cos(angle));
    camera.lookAt(-0.35, 1.7, T.MathUtils.clamp((zoom - 1) / 0.28, 0, 1) * 1.5);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    const cameraPitch = -Math.atan2(camera.position.y - 1.7, 22);
    updateClockVN();
    if (!reduce) {
      for (const fan of fans) {
        fan.blades.rotation.z = t * 0.011 + fan.phase;
        fan.head.rotation.y = Math.sin(t * 0.00075 + fan.phase) * 0.42;
      }
    }
    desks.forEach(({ head, desk, hands, arms, screenPitch }, i) => {
      const active = control.current.index === i;
      const phase = t * 0.001 + i * 1.71;
      const typing = reduce ? 0 : T.MathUtils.smoothstep(Math.sin(phase * 1.15), -0.45, 0.35);
      hands.forEach((hand, j) => {
        const stroke = typing * (0.5 + 0.5 * Math.sin(phase * 15 + j * Math.PI));
        hand.position.y = 1.56 + 0.105 * stroke;
        arms[j].position.y = 1.49 + 0.05 * stroke;
        arms[j].rotation.x = -0.14 - 0.095 * stroke;
        hand.rotation.x = -0.22 * stroke;
      });
      head.position.y = 2.12 + (reduce ? 0 : 0.028 * Math.sin(phase * 2.1));
      const pitch = active ? cameraPitch : screenPitch + typing * 0.035;
      const yaw = active ? angle - desk.rotation.y : 0;
      const turn = reduce ? 1 : 0.18;
      head.rotation.x = T.MathUtils.lerp(head.rotation.x, pitch, turn);
      head.rotation.y = T.MathUtils.lerp(head.rotation.y, yaw, turn);
    });
    if (dirty) {
      placeTags();
      dirty = false;
    }
    renderer.render(scene, camera);
  }
  render(0);

  return () => {
    size.disconnect();
    tagSize.disconnect();
    visibility.disconnect();
    cancelAnimationFrame(frame);
    canvas.onclick =
      canvas.onpointermove =
      canvas.onpointerdown =
      canvas.onpointerup =
      canvas.onpointerleave =
        null;
    canvas.removeEventListener('pointermove', drag);
    canvas.removeEventListener('wheel', onWheel);
    geometry.forEach((g) => g.dispose());
    sphere.dispose();
    materials.forEach((m) => m.dispose());
    light.shadow.dispose();
    renderer.dispose();
  };
}

export default function Scene({ staff, select, counts, dark }) {
  const roomRef = useRef(),
    ref = useRef(),
    labels = useRef([]),
    control = useRef({ fullscreen: false });
  const [fallback, setFallback] = useState(false);
  const [focused, setFocused] = useState(null);
  const [fullscreen, setFullscreen] = useState(false);

  function toggleFocus(i) {
    const next = i === focused ? null : i;
    setFocused(next);
    if (next !== null) select(next);
  }

  async function toggleFullscreen() {
    const el = roomRef.current;
    if (!el) return;
    const nativeEl = document.fullscreenElement || document.webkitFullscreenElement;
    if (fullscreen || nativeEl) {
      if (nativeEl) {
        try {
          await (document.exitFullscreen?.() || document.webkitExitFullscreen?.());
        } catch {
          // Ignore if browser already exited fullscreen
        }
      }
      setFullscreen(false);
      return;
    }
    const req = el.requestFullscreen || el.webkitRequestFullscreen;
    if (req) {
      try {
        await req.call(el);
        setFullscreen(true);
        return;
      } catch {
        // Fallback to CSS fixed fullscreen on browsers restricting Fullscreen API
      }
    }
    setFullscreen(true);
  }

  useEffect(() => {
    control.current.setFullscreen?.(fullscreen);
  }, [fullscreen]);

  useEffect(() => {
    const syncNative = () => {
      const active =
        document.fullscreenElement === roomRef.current || document.webkitFullscreenElement === roomRef.current;
      setFullscreen(active);
    };
    const onKey = (e) => {
      const tag = e.target?.tagName;
      const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable;
      if (e.key === 'Escape' && fullscreen && !document.fullscreenElement && !document.webkitFullscreenElement) {
        setFullscreen(false);
        return;
      }
      if (!typing && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
        e.preventDefault();
        control.current.rotate?.(e.key === 'ArrowRight' ? 0.18 : -0.18);
      }
    };
    document.addEventListener('fullscreenchange', syncNative);
    document.addEventListener('webkitfullscreenchange', syncNative);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('fullscreenchange', syncNative);
      document.removeEventListener('webkitfullscreenchange', syncNative);
      window.removeEventListener('keydown', onKey);
    };
  }, [fullscreen]);

  control.current.index = focused;
  control.current.select = toggleFocus;
  const colors = staff.map((p) => p.color).join();
  useEffect(() => {
    if (!ref.current.getContext('webgl2', { alpha: true, antialias: true })) {
      setFallback(true);
      return;
    }
    return build(ref.current, staff, (i) => control.current.select(i), labels, control, dark);
  }, [colors, dark]);

  return (
    <div ref={roomRef} className={'room' + (fallback ? ' fallback' : '') + (fullscreen ? ' is-fullscreen' : '')}>
      <Sky dark={dark} compact count={95} />
      <canvas ref={ref} hidden={fallback} aria-label="Văn phòng 3D, chọn Muse bằng bảng tên" />
      {fallback && <p>Chọn Muse để xem báo cáo</p>}
      {staff.map((p, i) => (
        <button
          key={p.id}
          className="tag"
          aria-label={p.name + (counts[i] > 0 ? ', ' + counts[i] + ' báo cáo chưa đọc' : ', đã đọc hết')}
          title={p.name + (counts[i] > 0 ? ' · ' + counts[i] + ' chưa đọc' : ' · Đã đọc hết')}
          ref={(el) => {
            labels.current[i] = el;
          }}
          aria-pressed={i === focused}
          onClick={() => toggleFocus(i)}
        >
          {i === 0 && <Crown />}
          <span>{p.name}</span>
          {counts[i] > 0 && <b className="unread">{counts[i]}</b>}
        </button>
      ))}
      {!fallback && (
        <div className="camera">
          {[
            [-0.22, RotateCcw],
            [0.22, RotateCw],
          ].map(([step, Icon]) => (
            <button
              key={step}
              className="icon"
              aria-label={step > 0 ? 'Xoay phải' : 'Xoay trái'}
              title={step > 0 ? 'Xoay phải' : 'Xoay trái'}
              onClick={() => control.current.rotate(step)}
            >
              <Icon />
            </button>
          ))}
          <button
            className="icon fs-btn"
            aria-label={fullscreen ? 'Thu nhỏ màn hình' : 'Toàn màn hình'}
            title={fullscreen ? 'Thoát toàn màn hình (Esc)' : 'Toàn màn hình'}
            aria-pressed={fullscreen}
            onClick={toggleFullscreen}
          >
            {fullscreen ? <Minimize /> : <Maximize />}
          </button>
        </div>
      )}
    </div>
  );
}
