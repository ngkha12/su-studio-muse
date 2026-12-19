import { useEffect, useRef, useState } from 'react';
import { RotateCcw, RotateCw, Crown } from 'lucide-react';
import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import Sky from './Sky';

function build(canvas, staff, onSelect, labels, control, dark) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  // The furniture and lights stay fixed. Reuse the shadow map while the hands move.
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-10, 10, 7, -7, 0.1, 100);
  // Ban ngày: nắng trắng ấm từ cửa sổ. Ban đêm: ánh trăng lạnh, đèn bàn ấm hơn.
  const light = new T.DirectionalLight(dark ? 0xa9bcff : 0xfff4e2, dark ? 0.85 : 2.25);
  light.position.set(-6, 10, 6);
  light.castShadow = true;
  light.shadow.mapSize.set(1536, 1536);
  Object.assign(light.shadow.camera, { left: -12, right: 12, top: 11, bottom: -11, near: 0.1, far: 35 });
  light.shadow.normalBias = 0.035;
  light.shadow.radius = 3;
  const rim = new T.DirectionalLight(dark ? 0x6f86d6 : 0xcfe3ff, dark ? 0.7 : 1);
  rim.position.set(6, 6, -8);
  scene.add(
    light,
    rim,
    new T.HemisphereLight(dark ? 0x5a6bb0 : 0xe6f1ff, dark ? 0x1b2036 : 0xd2ccc2, dark ? 1.05 : 1.7),
  );
  const geometry = new Map(),
    materials = new Map();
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
          ? new T.MeshBasicMaterial({
              color: 0x0b1230,
              transparent: true,
              opacity: 0.2,
              depthWrite: false,
            })
          : color.startsWith('!')
            ? new T.MeshBasicMaterial({ color: color.slice(1) })
            : new T.MeshStandardMaterial({ color, roughness: 0.72 });
      materials.set(color, mat);
    }
    const obj = new T.Mesh(shape, materials.get(color));
    obj.castShadow = obj.receiveShadow = !obj.material.isMeshBasicMaterial;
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
  const sphere = new T.SphereGeometry(1, 16, 12);
  function ball(parent, color, x, y, z, w, h = w, d = w) {
    const obj = mesh(parent, sphere, color, x, y, z);
    obj.scale.set(w, h, d);
    return obj;
  }
  // Bảng màu văn phòng: mực xanh đậm, trắng, xám xanh nhạt, vàng nắng. Không dùng gỗ nâu và xanh lá.
  const navy = '#22324a',
    metal = '#5a6272',
    white = '#f3f5f8',
    ink = '#2a3d5c',
    sun = '#d9a441',
    cobalt = '#3a6db5',
    coral = '#d0614a',
    skyBlue = '#9cc3e6',
    top = dark ? '#c9d3df' : '#dfe7f0';
  const office = group(scene, 0, 0, 0);
  // Mở rộng sàn gỗ/gạch phủ kín toàn bộ khung hình ở mọi góc xoay để không lộ mép phòng.
  for (let i = 0; i < 64; i++)
    box(
      office,
      (dark ? ['#9ea9ba', '#96a2b5'] : ['#e4e8ed', '#dde2e8'])[i % 2],
      0.75 * i - 23.625,
      0.02,
      7.2,
      0.742,
      0.08,
      25.6,
    );
  const plaster = dark ? '#b8c1d0' : '#f1f4f8';
  // Tường sau cao 4.3m (cho phép thấy bầu trời phía trên), kéo dài rộng hai bên và khoét ô cửa sổ xuyên thấu căn thẳng tủ sách phải (x = 4.7, w = 5.16).
  box(office, plaster, -10.94, 2.13, -5.55, 26.12, 4.3, 0.3, 0.04);
  box(office, plaster, 15.64, 2.13, -5.55, 16.72, 4.3, 0.3, 0.04);
  box(office, plaster, 4.7, 0.93, -5.55, 5.16, 1.9, 0.3, 0.02);
  box(office, plaster, 4.7, 4.1, -5.55, 5.16, 0.36, 0.3, 0.02);
  box(office, ink, 0, 0.23, -5.35, 48, 0.3, 0.14);
  // Mảng tường ốp nan màu mực bên trái kéo dài tới hết mép trái.
  box(office, ink, -12.8, 2.19, -5.33, 22.3, 4.23, 0.16);
  for (let i = 0; i < 68; i++) box(office, '#344a6d', -18.0 + i * 0.24, 2.19, -5.2, 0.165, 4.22, 0.12);
  const clock = group(office, -2.83, 3.02, -5.06);
  ball(clock, sun, 0, 0, 0, 0.76, 0.76, 0.08);
  ball(clock, white, 0, 0, 0.04, 0.7, 0.7, 0.08);
  box(clock, navy, 0.17, 0.065, 0.14, 0.42, 0.05, 0.03).rotation.z = 0.4;
  box(clock, navy, -0.14, 0.21, 0.14, 0.05, 0.56, 0.03).rotation.z = 0.62;
  ball(clock, sun, 0, 0, 0.17, 0.068);
  function bookcase(x, z, w) {
    const shelf = group(office, x, 0, z);
    box(shelf, ink, 0, 0.82, 0, w, 1.52, 0.82, 0.07);
    for (let i = 0; i < 2; i++) {
      box(shelf, white, 0, 0.22 + i * 0.68, 0.1, w, 0.075, 1);
      for (let j = 0; j < Math.floor(w / 0.23) - 1; j++) {
        if (j % 7 === 1) continue;
        const h = 0.4 + 0.15 * Math.cos(j * 3.5 + i);
        box(
          shelf,
          [cobalt, white, sun, coral, skyBlue][(i + j) % 5],
          0.23 * (j + 1) - w / 2,
          0.26 + i * 0.68 + h / 2,
          0.48,
          0.19,
          h,
          0.19,
          0.01,
        );
      }
    }
    box(shelf, white, 0, 1.6, 0, w + 0.12, 0.13, 1.15, 0.04);
  }
  bookcase(-5.34, -4.66, 6.55);
  bookcase(4.7, -4.75, 5.16);
  // Khung cửa sổ xuyên thấu căn thẳng với tủ sách phải (x = 4.7, rộng 5.16) để nhìn thẳng ra bầu trời nền.
  const win = group(office, 4.7, 2.9, -5.55);
  for (const y of [-0.99, 0.99]) box(win, white, 0, y, 0, 5.16, 0.1, 0.34, 0.02);
  for (const x of [-2.53, 2.53]) box(win, white, x, 0, 0, 0.1, 2.04, 0.34, 0.02);
  for (const x of [-0.84, 0.84]) box(win, white, x, 0, 0.04, 0.08, 1.94, 0.12, 0.02);
  box(win, white, 0, -1.06, 0.14, 5.36, 0.09, 0.38, 0.02);
  function plant(x, z, s, y = 0.06) {
    const p = group(office, x, y, z);
    p.scale.setScalar(s);
    ball(p, 'shade', 0, 0.02, 0, 0.57, 0.018, 0.54);
    box(p, white, 0, 0.38, 0, 0.74, 0.74, 0.74, 0.18);
    for (let j = 0; j < 9; j++) {
      const leaf = ball(
        p,
        ['#4f7a5c', '#6a8f66', '#89a079'][j % 3],
        0.3 * Math.cos(j * 2.4),
        1.16 + 0.12 * Math.sin(j * 2.27),
        0.32 * Math.sin(j * 2.4),
        0.17,
        0.69,
        0.12,
      );
      leaf.rotation.z = -0.72 * Math.cos(j * 2.4);
      leaf.rotation.x = 0.73 * Math.sin(j * 2.4);
    }
  }
  plant(8.01, -4.27, 1.34);
  plant(-8.1, -2.9, 1.23);
  plant(-7.8, -4.4, 0.69, 1.67);
  plant(6.85, -4.61, 0.56, 1.67);
  plant(-0.12, -4.6, 1.04);
  function lamp(x, z, s) {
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
  lamp(-8.1, 0.95, 0.96);
  lamp(8.07, -1.83, 0.98);
  // Góc đọc
  box(office, dark ? '#8d9bb3' : '#c4d2e3', -5.59, 0.091, 3.1, 5.8, 0.055, 4.29, 0.03);
  const sofa = group(office, -6.67, 0.17, 3);
  box(sofa, cobalt, 0, 0.42, 0, 1.86, 0.61, 3.4, 0.21);
  box(sofa, cobalt, -0.76, 0.96, 0, 0.45, 1.59, 3.42, 0.19);
  for (const side of [-1, 1]) {
    box(sofa, cobalt, 0, 0.74, side * 1.54, 1.85, 0.95, 0.37, 0.16);
    box(sofa, '#5b86c6', 0.18, 0.77, side * 0.66, 1.42, 0.37, 1.3, 0.15);
    box(sofa, side === 1 ? '#e7b35a' : white, -0.29, 1.25, side * 0.92, 0.37, 0.85, 0.83, 0.15).rotation.z =
      0.27;
  }
  box(office, ink, -4.47, 0.46, 3, 0.64, 0.76, 1.26, 0.16);
  box(office, top, -4.47, 0.89, 3, 1.35, 0.15, 2.27, 0.07);
  plant(-4.45, 2.58, 0.45, 0.98);
  box(office, coral, -4.45, 1, 3.49, 0.84, 0.085, 0.47, 0.025).rotation.y = -0.23;
  plant(7.99, 4.57, 0.87);
  // Các nội thất mở rộng xung quanh để căn phòng liền mạch không lộ giới hạn.
  // 1) Thảm lớn dưới bàn làm việc chính
  box(office, dark ? '#8796ad' : '#d2dceb', 3.0, 0.085, 1.15, 10.6, 0.05, 7.2, 0.03);
  // 2) Quầy pha cà phê & tủ đồ bên phải
  const bar = group(office, 10.6, 0, -4.45);
  box(bar, ink, 0, 0.82, 0, 3.2, 1.52, 1.15, 0.07);
  box(bar, top, 0, 1.62, 0, 3.32, 0.14, 1.26, 0.04);
  // Máy pha cà phê & tách
  box(bar, navy, -0.75, 2.1, -0.05, 0.65, 0.85, 0.65, 0.08);
  box(bar, metal, -0.75, 2.1, 0.28, 0.42, 0.45, 0.12, 0.03);
  box(bar, coral, -0.75, 1.82, 0.34, 0.18, 0.22, 0.18, 0.04);
  box(bar, white, 0.15, 1.84, 0.15, 0.2, 0.24, 0.2, 0.05);
  box(bar, sun, 0.52, 1.84, 0.05, 0.2, 0.24, 0.2, 0.05);
  // Tranh treo tường bên phải cửa sổ
  for (let j = 0; j < 2; j++) {
    const frame = group(office, 9.75 + j * 1.95, 2.95, -5.36);
    box(frame, ink, 0, 0, 0, 1.55, 1.85, 0.1, 0.03);
    box(frame, white, 0, 0, 0.06, 1.4, 1.7, 0.04);
    ball(frame, j ? coral : cobalt, 0, 0.22, 0.1, 0.4, 0.4, 0.02);
    box(frame, j ? sun : skyBlue, 0, -0.4, 0.1, 1.0, 0.52, 0.02);
  }
  // 3) Kệ thiết bị & loa bên trái ngoài cùng
  const credenza = group(office, -10.8, 0, -2.6);
  box(credenza, ink, 0, 0.72, 0, 1.35, 1.35, 4.4, 0.08);
  box(credenza, top, 0, 1.44, 0, 1.45, 0.12, 4.55, 0.04);
  for (const dz of [-1.45, 1.45]) {
    box(credenza, navy, 0, 1.95, dz, 0.65, 0.9, 0.65, 0.06);
    ball(credenza, metal, 0.34, 2.08, dz, 0.05, 0.18, 0.18);
    ball(credenza, sun, 0.34, 1.76, dz, 0.05, 0.11, 0.11);
  }
  // 4) Ghế đơn & đôn nghỉ phía trước góc đọc
  const chair = group(office, -5.0, 0.17, 6.2);
  chair.rotation.y = Math.PI * 0.92;
  box(chair, cobalt, 0, 0.4, 0, 1.65, 0.56, 1.55, 0.18);
  box(chair, cobalt, 0, 0.92, -0.62, 1.65, 1.35, 0.38, 0.16);
  box(chair, '#5b86c6', 0, 0.74, 0.12, 1.25, 0.32, 1.15, 0.14);
  box(chair, '#e7b35a', 0, 1.12, -0.32, 0.68, 0.62, 0.26, 0.12);
  // Đôn tròn gần khu bàn nhóm
  ball(office, coral, -1.8, 0.42, 5.5, 0.78, 0.42, 0.78);
  ball(office, sun, 1.8, 0.42, 6.1, 0.72, 0.4, 0.72);
  // 5) Đèn studio & cây xanh bổ sung quanh chu vi
  plant(10.8, 1.6, 1.18);
  plant(-10.2, 3.6, 1.15);
  plant(9.4, 6.4, 1.05);
  plant(-8.8, 6.6, 0.95);
  lamp(10.4, -1.4, 0.95);
  lamp(-10.4, 0.8, 0.95);
  // Kệ sách phụ nối tiếp bên trái
  bookcase(-11.8, -4.66, 5.2);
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
  const lead = table(-5, -0.91, 4.67, 1.92, 0.21);
  box(lead, ink, 0, 0.74, 0.84, 4.2, 0.71, 0.12, 0.04);
  box(lead, sun, 0, 0.95, 0.91, 4.1, 0.044, 0.04);
  table(3, 0.84, 7.64, 4.46, 0);
  plant(3, 1.46, 0.56, 1.39);
  const desks = staff.map(({ color }, i) => {
    const [x, z, angle] = [
      [-5.18, -1.77, 0.21],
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
      // The editor's headset and microphone
      box(head, color, 0, 0.53, 0, 1.4, 0.14, 0.18, 0.06);
      for (const side of [-1, 1]) box(head, color, side * 0.7, 0.32, 0, 0.12, 0.48, 0.18, 0.05);
      box(head, navy, -0.66, -0.16, 0.36, 0.065, 0.06, 0.72);
      box(head, navy, -0.51, -0.16, 0.7, 0.32, 0.06, 0.07);
      ball(head, color, -0.35, -0.16, 0.7, 0.09);
    } else if (i === 3) {
      // Three points like the top of a chess rook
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
    // Màn hình đặt chính giữa, sau bàn phím và quay mặt về phía robot.
    // Người xem thấy mặt lưng có đèn màu của từng Muse, robot vẫn lộ mặt phía trên.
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
          box(
            monitor,
            (j + k) % 2 ? '!' + color : navy,
            j * 0.16 - 0.24,
            k * 0.16 + 0.41,
            0.1,
            0.16,
            0.16,
            0.03,
          );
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
    // The screen and the head share the same local X axis at every desk.
    const screen = new T.Vector3(0, 0.65, 0.075);
    monitor.updateMatrix();
    screen.applyMatrix4(monitor.matrix);
    const screenPitch = Math.atan2(head.position.y - screen.y, screen.z - head.position.z);
    head.rotation.x = screenPitch;
    return { desk, head, hands, arms, screenPitch };
  });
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
    if (didDrag) target = T.MathUtils.clamp(dragging[1] + dx * 0.004, -0.34, 0.34);
  }
  canvas.onpointerup = canvas.onpointerleave = () => {
    dragging = null;
  };
  control.current.rotate = (d) => {
    target = T.MathUtils.clamp(target + d, -0.34, 0.34);
  };
  const size = new ResizeObserver(() => {
    dirty = true;
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    renderer.setSize(width, height, false);
  });
  size.observe(canvas);
  // Keep the names apart as their 3D anchor points converge on narrow displays.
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
    if (!dirty && angle === target && reduce && previousIndex === control.current.index) return;
    if (angle !== target) dirty = true;
    previousIndex = control.current.index;
    previous = t;
    angle = reduce ? target : T.MathUtils.lerp(angle, target, 0.13);
    if (Math.abs(angle - target) < 0.0001) angle = target;
    control.current.angle = angle;
    const half = Math.max(((9.8 + Math.abs(angle) * 2.2) * height) / width, 6.8 + Math.abs(angle) * 2.2);
    camera.top = half;
    camera.bottom = -half;
    camera.right = (half * width) / height;
    camera.left = -camera.right;
    camera.position.set(20 * Math.sin(angle), 17, 20 * Math.cos(angle));
    camera.lookAt(0, 1.7, 0);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    const cameraPitch = -Math.atan2(camera.position.y - 1.7, 20);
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
    geometry.forEach((g) => g.dispose());
    sphere.dispose();
    materials.forEach((m) => m.dispose());
    light.shadow.dispose();
    renderer.dispose();
  };
}

export default function Scene({ staff, select, counts, dark }) {
  const ref = useRef(),
    labels = useRef([]),
    control = useRef({});
  const [fallback, setFallback] = useState(false);
  const [focused, setFocused] = useState(null);
  function toggleFocus(i) {
    const next = i === focused ? null : i;
    setFocused(next);
    if (next !== null) select(next);
  }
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
    <div className={fallback ? 'room fallback' : 'room'}>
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
              onClick={() => control.current.rotate(step)}
            >
              <Icon />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
