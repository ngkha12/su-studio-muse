import { useEffect, useRef, useState } from 'react';
import { RotateCcw, RotateCw, Crown, Maximize, Minimize } from 'lucide-react';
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
  const camera = new T.OrthographicCamera(-10, 10, 7, -7, 0.1, 140);
  // Ban ngày: nắng trắng ấm từ cửa sổ. Ban đêm: ánh trăng lạnh, đèn bàn ấm hơn.
  const light = new T.DirectionalLight(dark ? 0xa9bcff : 0xfff4e2, dark ? 0.85 : 2.25);
  light.position.set(-8, 14, 9);
  light.castShadow = true;
  light.shadow.mapSize.set(2048, 2048);
  Object.assign(light.shadow.camera, { left: -24, right: 24, top: 18, bottom: -18, near: 0.1, far: 55 });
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
  // Mở rộng mặt bằng sàn phủ kín toàn màn hình ở mọi góc xoay & chế độ fullscreen (72m × 38m).
  for (let i = 0; i < 96; i++)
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
  const plaster = dark ? '#b8c1d0' : '#f1f4f8';
  // Tường sau cao 4.3m trải dài 72m (-36..+36), khoét 2 ô cửa sổ xuyên thấu (cửa chính x=4.7 & cửa phòng họp x=20.6).
  box(office, plaster, -16.94, 2.13, -5.55, 38.12, 4.3, 0.3, 0.04);
  box(office, plaster, 4.7, 0.93, -5.55, 5.16, 1.9, 0.3, 0.02);
  box(office, plaster, 4.7, 4.1, -5.55, 5.16, 0.36, 0.3, 0.02);
  box(office, plaster, 12.74, 2.13, -5.55, 10.92, 4.3, 0.3, 0.04);
  box(office, plaster, 20.6, 0.93, -5.55, 4.8, 1.9, 0.3, 0.02);
  box(office, plaster, 20.6, 4.1, -5.55, 4.8, 0.36, 0.3, 0.02);
  box(office, plaster, 29.5, 2.13, -5.55, 13.0, 4.3, 0.3, 0.04);
  box(office, ink, 0, 0.23, -5.35, 72, 0.3, 0.14);
  // Mảng tường ốp nan màu mực bên trái kéo dài tới hết cánh trái.
  box(office, ink, -18.8, 2.19, -5.33, 34.3, 4.23, 0.16);
  for (let i = 0; i < 118; i++) box(office, '#344a6d', -30.0 + i * 0.24, 2.19, -5.2, 0.165, 4.22, 0.12);
  const clock = group(office, -2.83, 3.02, -5.06);
  ball(clock, sun, 0, 0, 0, 0.78, 0.78, 0.08);
  ball(clock, white, 0, 0, 0.04, 0.71, 0.71, 0.08);
  // 12 vạch giờ quanh mặt đồng hồ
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
  // 3 kim xoay quanh tâm thực tế theo giờ Việt Nam (UTC+7)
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

  // --- MỞ RỘNG MẶT BẰNG STUDIO FULLSCREEN ---
  // Cửa sổ phòng họp cánh phải (x = 20.6, rộng 4.8)
  const win2 = group(office, 20.6, 2.9, -5.55);
  for (const y of [-0.99, 0.99]) box(win2, white, 0, y, 0, 4.8, 0.1, 0.34, 0.02);
  for (const x of [-2.35, 2.35]) box(win2, white, x, 0, 0, 0.1, 2.04, 0.34, 0.02);
  for (const x of [-0.78, 0.78]) box(win2, white, x, 0, 0.04, 0.08, 1.94, 0.12, 0.02);
  box(win2, white, 0, -1.06, 0.14, 5.0, 0.09, 0.38, 0.02);

  // A) Tủ rượu có đèn & ghế bar (x = 15.1, z = -4.55)
  const wine = group(office, 15.1, 0, -4.55);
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
  // Quầy rót rượu & bình decanter + ly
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
  // 2 ghế bar cao trước quầy cà phê & rượu
  for (const bx of [9.9, 11.4]) {
    const stool = group(office, bx, 0, -2.55);
    ball(stool, navy, 0, 0.08, 0, 0.36, 0.06, 0.36);
    box(stool, metal, 0, 0.54, 0, 0.09, 0.92, 0.09);
    ball(stool, sun, 0, 0.38, 0, 0.26, 0.035, 0.26);
    ball(stool, coral, 0, 1.04, 0, 0.42, 0.13, 0.42);
  }

  // B) Phòng họp kính (Conference Room) cánh phải (x = 16.0, z = 2.8)
  const meet = group(office, 16.0, 0, 2.8);
  box(meet, dark ? '#8291aa' : '#cdd8e8', 0, 0.085, 0, 8.2, 0.05, 7.6, 0.03);
  // Khung vách kính kiến trúc mặt trái & sau (trong suốt, không che tầm nhìn)
  box(meet, metal, -4.05, 1.85, -3.75, 0.12, 3.6, 0.12);
  box(meet, metal, -4.05, 1.85, 0.0, 0.12, 3.6, 0.12);
  box(meet, metal, -4.05, 1.85, 3.75, 0.12, 3.6, 0.12);
  box(meet, metal, -4.05, 3.62, 0, 0.12, 0.12, 7.6);
  box(meet, metal, -4.05, 0.14, 0, 0.12, 0.16, 7.6);
  box(meet, 'glass', -4.05, 1.88, -1.87, 0.05, 3.36, 3.6);
  box(meet, 'glass', -4.05, 1.88, 1.87, 0.05, 3.36, 3.6);
  // Bàn họp chữ nhật lớn
  for (const dx of [-1.85, 1.85])
    for (const dz of [-0.75, 0.75]) {
      box(meet, navy, dx, 0.62, dz, 0.16, 1.18, 0.16, 0.03);
      box(meet, sun, dx, 0.14, dz, 0.18, 0.2, 0.18, 0.03);
    }
  box(meet, ink, 0, 1.14, 0, 4.5, 0.12, 2.1, 0.06);
  box(meet, top, 0, 1.26, 0, 4.7, 0.18, 2.28, 0.09);
  // Laptop, tài liệu & bình nước giữa bàn họp
  box(meet, navy, -1.1, 1.38, -0.35, 0.72, 0.04, 0.5, 0.02);
  box(meet, navy, -1.1, 1.62, -0.58, 0.72, 0.48, 0.04, 0.02).rotation.x = -0.18;
  box(meet, '!#2c4975', -1.1, 1.62, -0.55, 0.64, 0.4, 0.015);
  box(meet, white, 0.35, 1.38, 0.25, 0.58, 0.04, 0.42, 0.01);
  box(meet, coral, 0.95, 1.38, -0.25, 0.48, 0.05, 0.34, 0.01).rotation.y = 0.25;
  box(meet, skyBlue, 0, 1.56, 0, 0.24, 0.44, 0.24, 0.06);
  // 6 ghế họp gọn gàng quanh bàn
  function studioChair(parent, x, z, rotY, seatCol) {
    const ch = group(parent, x, 0, z);
    ch.rotation.y = rotY;
    ball(ch, navy, 0, 0.1, 0, 0.42, 0.07, 0.42);
    box(ch, metal, 0, 0.42, 0, 0.12, 0.62, 0.12);
    box(ch, seatCol, 0, 0.78, 0.05, 0.86, 0.18, 0.82, 0.08);
    box(ch, seatCol, 0, 1.28, -0.34, 0.86, 0.92, 0.16, 0.07);
  }
  for (const cx of [-1.25, 0, 1.25]) {
    studioChair(meet, cx, -1.78, 0, cobalt);
    studioChair(meet, cx, 1.78, Math.PI, cobalt);
  }
  studioChair(meet, -2.95, 0, Math.PI / 2, coral);
  studioChair(meet, 2.95, 0, -Math.PI / 2, sun);
  // Bảng trắng / màn hình thuyết trình phòng họp (phía trên bên phải bàn)
  const board = group(meet, 0.3, 0, -3.35);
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

  // C) Booth họp cách âm (Acoustic Call / Meeting Booth) góc trái sau (x = -16.8, z = -2.2)
  const booth = group(office, -16.8, 0, -2.2);
  box(booth, ink, 0, 0.16, 0, 3.3, 0.22, 2.95, 0.06);
  box(booth, ink, 0, 3.55, 0, 3.3, 0.26, 2.95, 0.08);
  box(booth, navy, -1.55, 1.86, 0, 0.22, 3.35, 2.88, 0.05);
  box(booth, navy, 1.55, 1.86, 0, 0.22, 3.35, 2.88, 0.05);
  box(booth, navy, 0, 1.86, -1.36, 3.24, 3.35, 0.22, 0.05);
  // Nan tiêu âm trong booth
  for (let s = 0; s < 10; s++) box(booth, '#445d85', -1.2 + s * 0.265, 1.85, -1.22, 0.15, 3.1, 0.08);
  // Cửa kính mặt trước + tay nắm đồng + đèn ON AIR
  box(booth, 'glass', 0, 1.86, 1.38, 2.88, 3.15, 0.06);
  box(booth, metal, -0.52, 1.86, 1.4, 0.07, 3.18, 0.09);
  box(booth, sun, -0.34, 1.72, 1.46, 0.06, 0.55, 0.08, 0.02);
  box(booth, '!#ff5d5d', 0, 3.56, 1.49, 0.72, 0.16, 0.05, 0.03);
  // Nội thất trong booth: đèn trần, băng ghế đỏ san hô, bàn nổi & laptop
  box(booth, '!#ffe7b1', 0, 3.38, 0, 1.4, 0.08, 0.55, 0.03);
  box(booth, coral, -0.82, 0.58, -0.15, 0.92, 0.74, 1.85, 0.14);
  box(booth, coral, -1.22, 1.12, -0.15, 0.28, 0.95, 1.85, 0.1);
  box(booth, top, 0.75, 1.24, -0.1, 1.12, 0.12, 1.75, 0.04);
  box(booth, navy, 0.75, 1.34, -0.1, 0.55, 0.04, 0.68, 0.02);
  box(booth, '!#6fb7ff', 0.96, 1.54, -0.1, 0.04, 0.4, 0.62, 0.01);
  if (dark) {
    const boothGlow = new T.PointLight(0xffdfb0, 5.5, 4.5);
    boothGlow.position.set(0, 2.9, 0.1);
    booth.add(boothGlow);
  }

  // D) Figure 1:1 (Tượng Mecha / Designer Bot tỷ lệ 1:1 trên bục trưng bày) cánh trái (x = -14.8, z = 3.2)
  const fig = group(office, -14.8, 0, 3.2);
  fig.rotation.y = 0.58;
  // Bục trưng bày tròn 2 tầng có viền phát sáng
  ball(fig, navy, 0, 0.16, 0, 1.48, 0.2, 1.48);
  ball(fig, '!#6bd4ff', 0, 0.3, 0, 1.32, 0.06, 1.32);
  ball(fig, ink, 0, 0.4, 0, 1.26, 0.14, 1.26);
  ball(fig, sun, 0, 0.49, 0, 1.18, 0.03, 1.18);
  // Đôi chân & giáp gối
  for (const side of [-1, 1]) {
    const sx = side * 0.34;
    box(fig, navy, sx, 0.62, 0.08, 0.36, 0.22, 0.6, 0.06);
    box(fig, white, sx, 1.05, 0.02, 0.32, 0.72, 0.34, 0.07);
    box(fig, coral, sx, 1.38, 0.17, 0.26, 0.22, 0.12, 0.04);
    box(fig, navy, sx, 1.62, 0, 0.28, 0.42, 0.28, 0.06);
  }
  // Thân giáp, lò phản ứng ngực & giáp vai
  box(fig, ink, 0, 1.88, 0, 0.88, 0.34, 0.48, 0.08);
  box(fig, white, 0, 2.34, 0, 1.06, 0.72, 0.58, 0.12);
  box(fig, cobalt, 0, 2.42, 0.26, 0.74, 0.42, 0.12, 0.05);
  ball(fig, '!#7ae6ff', 0, 2.42, 0.34, 0.16, 0.16, 0.05);
  // Ba lô phản lực sau lưng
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
  // Đầu mũ giáp + visor phát sáng + ăng-ten chữ V vàng đồng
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

  // E) Quạt cây đứng (2 chiếc, cánh quay & lắc đầu nhẹ trong render loop)
  const fans = [];
  function standingFan(x, z, rotY) {
    const f = group(office, x, 0, z);
    f.rotation.y = rotY;
    ball(f, navy, 0, 0.08, 0, 0.46, 0.08, 0.46);
    box(f, metal, 0, 0.96, 0, 0.08, 1.72, 0.08);
    const head = group(f, 0, 1.88, 0);
    box(head, navy, 0, 0, -0.14, 0.28, 0.26, 0.34, 0.08);
    // Vành lồng quạt + nan bảo vệ mảnh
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
    fans.push({ head, blades, baseY: rotY, phase: x * 0.37 });
  }
  standingFan(9.1, 0.7, -0.95);
  standingFan(-9.2, 4.8, 0.75);

  // F) Góc quay studio / Podcast (chân máy Ring Light + camera + xe đẩy) phía trước trái (x = -10.8, z = 8.4)
  const rig = group(office, -10.8, 0, 8.4);
  rig.rotation.y = 0.55;
  for (let l = 0; l < 3; l++) {
    const a = (l * Math.PI * 2) / 3;
    const leg = box(rig, metal, Math.cos(a) * 0.34, 0.42, Math.sin(a) * 0.34, 0.06, 0.96, 0.06);
    leg.rotation.z = Math.cos(a) * 0.35;
    leg.rotation.x = -Math.sin(a) * 0.35;
  }
  box(rig, metal, 0, 1.48, 0, 0.07, 1.5, 0.07);
  // Đèn vòng Ring Light phát sáng
  for (let r = 0; r < 14; r++) {
    const a = (r / 14) * Math.PI * 2;
    box(rig, '!#fff4d9', Math.cos(a) * 0.44, 2.38 + Math.sin(a) * 0.44, 0, 0.12, 0.21, 0.08, 0.03).rotation.z = a;
  }
  box(rig, navy, 0, 2.35, -0.12, 0.32, 0.24, 0.38, 0.05);
  ball(rig, metal, 0, 2.35, 0.12, 0.11, 0.11, 0.16);
  // Kệ phụ kiện studio & clapperboard
  const cart = group(office, -13.2, 0, 8.0);
  box(cart, ink, 0, 0.58, 0, 1.55, 1.05, 0.95, 0.08);
  box(cart, top, 0, 1.14, 0, 1.62, 0.1, 1.0, 0.03);
  box(cart, navy, -0.25, 1.46, 0, 0.62, 0.5, 0.08, 0.02).rotation.y = 0.3;
  box(cart, white, -0.25, 1.72, 0, 0.62, 0.1, 0.08, 0.01).rotation.y = 0.3;
  box(cart, coral, 0.42, 1.36, 0.1, 0.3, 0.36, 0.3, 0.06);

  // G) Bàn tròn sáng tạo & khu nghỉ phía trước phải (x = 5.4, z = 8.6)
  const lounge2 = group(office, 5.4, 0, 8.6);
  ball(lounge2, dark ? '#8796ad' : '#d2dceb', 0, 0.085, 0, 3.2, 0.04, 3.2);
  ball(lounge2, navy, 0, 0.14, 0, 0.72, 0.1, 0.72);
  box(lounge2, metal, 0, 0.64, 0, 0.2, 1.0, 0.2);
  ball(lounge2, top, 0, 1.16, 0, 1.55, 0.12, 1.55);
  box(lounge2, cobalt, -0.35, 1.27, 0.2, 0.62, 0.05, 0.45, 0.02).rotation.y = 0.4;
  box(lounge2, sun, 0.42, 1.34, -0.22, 0.2, 0.24, 0.2, 0.05);
  box(lounge2, coral, 0.15, 1.34, -0.45, 0.2, 0.24, 0.2, 0.05);
  studioChair(lounge2, -2.05, -0.2, Math.PI / 2, skyBlue);
  studioChair(lounge2, 2.05, 0.2, -Math.PI / 2, coral);
  studioChair(lounge2, 0.1, 2.05, Math.PI, sun);

  // Cây xanh & đèn sàn bổ sung quanh chu vi mở rộng
  plant(23.8, -4.1, 1.32);
  plant(21.0, 4.6, 1.22);
  plant(11.4, 8.4, 1.15);
  plant(-21.8, 1.4, 1.28);
  plant(-16.2, 8.8, 1.18);
  plant(0.6, 9.6, 1.08);
  lamp(19.4, -0.6, 0.98);
  lamp(-15.0, 0.8, 0.96);
  lamp(10.8, 6.2, 0.94);

  // --- CÁC HẠNG MỤC LẤP KÍN KHOẢNG TRỐNG & CHI TIẾT STUDIO ---
  // Helper: Cúp giải thưởng (vàng / bạc / đồng)
  function trophy(parent, x, y, z, s = 1, col = sun) {
    const tr = group(parent, x, y, z);
    tr.scale.setScalar(s);
    box(tr, navy, 0, 0.06, 0, 0.24, 0.12, 0.24, 0.02);
    box(tr, col, 0, 0.17, 0, 0.08, 0.14, 0.08);
    box(tr, col, 0, 0.34, 0, 0.24, 0.24, 0.2, 0.06);
    for (const side of [-1, 1]) {
      box(tr, col, side * 0.16, 0.36, 0, 0.07, 0.14, 0.04, 0.015);
    }
  }

  // Helper: Điện thoại bàn văn phòng
  function deskPhone(parent, x, y, z, rotY = 0) {
    const ph = group(parent, x, y, z);
    ph.rotation.y = rotY;
    box(ph, navy, 0, 0.07, 0, 0.44, 0.11, 0.36, 0.03);
    box(ph, '!#8cd1ff', 0.08, 0.135, -0.06, 0.18, 0.02, 0.11, 0.01);
    for (let r = 0; r < 3; r++)
      for (let c = 0; c < 3; c++)
        box(ph, white, 0.02 + c * 0.055, 0.132, 0.04 + r * 0.042, 0.036, 0.02, 0.028);
    // Ống nghe đặt ngang bên trái máy
    box(ph, ink, -0.14, 0.15, 0, 0.1, 0.08, 0.36, 0.035);
    box(ph, navy, -0.14, 0.13, -0.13, 0.11, 0.09, 0.09, 0.03);
    box(ph, navy, -0.14, 0.13, 0.13, 0.11, 0.09, 0.09, 0.03);
  }

  // Helper: Khung bằng chứng nhận / giải thưởng treo tường
  function certificate(x, y, z, accentCol = sun, isAward = false) {
    const cf = group(office, x, y, z);
    box(cf, isAward ? sun : ink, 0, 0, 0, 1.15, 0.88, 0.08, 0.025);
    box(cf, isAward ? navy : white, 0, 0, 0.045, 1.0, 0.74, 0.025);
    if (isAward) {
      // Nút Play thưởng kênh
      box(cf, sun, 0, 0.05, 0.07, 0.44, 0.3, 0.03, 0.06);
      box(cf, white, 0.02, 0.05, 0.09, 0.14, 0.14, 0.02);
      box(cf, white, 0, -0.22, 0.07, 0.56, 0.06, 0.02);
    } else {
      box(cf, ink, 0, 0.2, 0.065, 0.58, 0.06, 0.015);
      box(cf, metal, 0, 0.06, 0.065, 0.74, 0.035, 0.015);
      box(cf, metal, 0, -0.04, 0.065, 0.68, 0.035, 0.015);
      box(cf, metal, -0.12, -0.14, 0.065, 0.46, 0.035, 0.015);
      // Con dấu sáp & ruy-băng
      ball(cf, accentCol, 0.28, -0.18, 0.072, 0.09, 0.09, 0.02);
      box(cf, coral, 0.28, -0.27, 0.068, 0.06, 0.12, 0.015);
    }
  }

  // H) Kệ sách thứ 3 dưới cửa sổ phòng họp + dàn cúp trên các tủ sách
  bookcase(20.6, -4.75, 4.8);
  trophy(office, -6.9, 1.67, -4.65, 1.15, sun);
  trophy(office, -6.2, 1.67, -4.65, 0.95, '#cfd8e3');
  trophy(office, -5.6, 1.67, -4.65, 0.85, '#d68c59');
  trophy(office, 3.2, 1.67, -4.75, 1.1, sun);
  trophy(office, 3.85, 1.67, -4.75, 0.92, '#cfd8e3');
  trophy(office, 19.3, 1.67, -4.75, 1.2, sun);
  trophy(office, 20.1, 1.67, -4.75, 1.0, '#cfd8e3');
  trophy(office, 20.85, 1.67, -4.75, 0.9, '#d68c59');
  trophy(office, -10.8, 1.67, -4.65, 1.05, sun);

  // I) Chứng nhận & Bằng khen / Nút Play treo tường (cánh trái & cánh phải)
  certificate(-9.9, 3.1, -5.12, coral, false);
  certificate(-8.2, 3.1, -5.12, sun, true);
  certificate(-6.5, 3.1, -5.12, cobalt, false);
  certificate(24.2, 3.15, -5.36, sun, true);
  certificate(25.9, 3.15, -5.36, coral, false);
  certificate(24.2, 2.05, -5.36, cobalt, false);
  certificate(25.9, 2.05, -5.36, sun, false);

  // J) Khu sau / trái Booth họp: Kệ tổ ong lục giác treo tường + tủ cúp phía dưới
  const honey = group(office, -20.8, 2.85, -5.1);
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
  // Tủ trưng bày cúp ngay dưới kệ tổ ong (lấp khoảng trống sau booth)
  const trophyCab = group(office, -20.8, 0, -4.5);
  box(trophyCab, ink, 0, 0.65, 0, 3.6, 1.25, 1.05, 0.07);
  box(trophyCab, top, 0, 1.32, 0, 3.72, 0.12, 1.15, 0.04);
  trophy(trophyCab, -1.1, 1.38, 0.05, 1.25, sun);
  trophy(trophyCab, -0.35, 1.38, 0.05, 1.05, '#cfd8e3');
  trophy(trophyCab, 0.35, 1.38, 0.05, 0.95, '#d68c59');
  trophy(trophyCab, 1.1, 1.38, 0.05, 1.15, sun);

  // K) Bình nước nóng lạnh (2 máy: 1 cạnh booth trái & 1 cạnh quầy cà phê phải)
  function waterDispenser(x, z, rotY = 0) {
    const wd = group(office, x, 0, z);
    wd.rotation.y = rotY;
    box(wd, white, 0, 0.85, 0, 0.66, 1.62, 0.66, 0.07);
    box(wd, navy, 0, 0.42, 0.28, 0.54, 0.62, 0.14, 0.04);
    box(wd, ink, 0, 1.15, 0.24, 0.52, 0.46, 0.22, 0.04);
    // 2 vòi nóng (đỏ) & lạnh (xanh) + khay hứng
    box(wd, coral, -0.12, 1.28, 0.36, 0.07, 0.1, 0.08, 0.02);
    box(wd, cobalt, 0.12, 1.28, 0.36, 0.07, 0.1, 0.08, 0.02);
    box(wd, metal, 0, 0.96, 0.34, 0.48, 0.05, 0.16, 0.01);
    // Bình nước 20L úp ngược phía trên
    ball(wd, skyBlue, 0, 1.98, 0, 0.26, 0.34, 0.26);
    ball(wd, 'glass', 0, 2.02, 0, 0.3, 0.4, 0.3);
    box(wd, cobalt, 0, 1.68, 0, 0.34, 0.12, 0.34, 0.04);
    // Ống đựng cốc giấy bên hông
    box(wd, white, 0.38, 1.25, 0.08, 0.14, 0.42, 0.14, 0.04);
  }
  waterDispenser(-19.5, -1.6, Math.PI / 2);
  waterDispenser(12.75, -4.45, 0);

  // L) Đàn Piano đứng (Upright Studio Piano) & ghế đàn ở cánh trái (x = -19.6, z = 4.6)
  const piano = group(office, -19.6, 0, 4.6);
  piano.rotation.y = 0.72;
  box(piano, navy, 0, 1.05, -0.22, 2.7, 2.05, 0.72, 0.08);
  box(piano, ink, 0, 2.1, -0.22, 2.78, 0.1, 0.78, 0.03);
  box(piano, navy, 0, 1.06, 0.24, 2.66, 0.26, 0.56, 0.05);
  for (const sx of [-1.22, 1.22]) box(piano, navy, sx, 0.52, 0.36, 0.18, 1.0, 0.22, 0.04);
  // Hàng phím trắng & nhóm phím đen chuẩn 2-3
  box(piano, white, 0, 1.21, 0.34, 2.38, 0.06, 0.34, 0.015);
  for (let k = 0; k < 18; k++) {
    if (k % 7 === 2 || k % 7 === 6) continue;
    box(piano, '#151c2b', -1.04 + k * 0.124, 1.26, 0.25, 0.065, 0.06, 0.2, 0.01);
  }
  // Giá nhạc + bản nhạc + 3 pedal vàng đồng
  box(piano, white, 0, 1.56, 0.17, 0.86, 0.52, 0.03, 0.01).rotation.x = -0.18;
  for (const px of [-0.22, 0, 0.22]) box(piano, sun, px, 0.14, 0.22, 0.07, 0.05, 0.2, 0.015);
  // Ghế đàn piano bọc nệm san hô
  const bench = group(piano, 0, 0, 1.25);
  for (const dx of [-0.52, 0.52])
    for (const dz of [-0.24, 0.24]) box(bench, navy, dx, 0.36, dz, 0.1, 0.7, 0.1, 0.02);
  box(bench, coral, 0, 0.76, 0, 1.26, 0.18, 0.66, 0.06);
  // Máy đếm nhịp nhỏ trên nóc đàn
  box(piano, sun, 0.88, 2.32, -0.18, 0.18, 0.34, 0.16, 0.03);

  // M) Bàn Bida (Pool Table) ở khu giải trí trung tâm-trước (x = -3.4, z = 9.4)
  const pool = group(office, -3.4, 0, 9.4);
  for (const dx of [-1.7, 1.7])
    for (const dz of [-0.85, 0.85]) {
      box(pool, navy, dx, 0.56, dz, 0.26, 1.08, 0.26, 0.05);
      box(pool, sun, dx, 0.12, dz, 0.28, 0.16, 0.28, 0.03);
    }
  box(pool, ink, 0, 1.12, 0, 4.15, 0.34, 2.32, 0.08);
  box(pool, '#256d5b', 0, 1.27, 0, 3.68, 0.08, 1.86, 0.02);
  // 6 lỗ bi
  for (const px of [-1.78, 0, 1.78])
    for (const pz of [-0.88, 0.88]) ball(pool, '#111827', px, 1.31, pz, 0.14, 0.03, 0.14);
  // Cụm bi tam giác + bi cái trắng
  ball(pool, white, -1.05, 1.38, 0.08, 0.085);
  const rackCols = [sun, cobalt, coral, '#1e293b', skyBlue, coral, sun, cobalt, white, '#a855f7'];
  let bIdx = 0;
  for (let row = 0; row < 4; row++) {
    for (let j = 0; j <= row; j++) {
      ball(pool, rackCols[bIdx++ % rackCols.length], 0.58 + row * 0.155, 1.38, (j - row / 2) * 0.175, 0.082);
    }
  }
  // 2 cây cơ bida đặt trên thành bàn
  const cue1 = box(pool, sun, -0.35, 1.36, 1.02, 2.3, 0.045, 0.045, 0.015);
  cue1.rotation.y = 0.08;
  const cue2 = box(pool, top, 0.3, 1.36, -1.02, 2.2, 0.045, 0.045, 0.015);
  cue2.rotation.y = -0.12;

  // N) Bàn Bi-lắc (Foosball Table) ở khu giải trí cánh phải-trước (x = 14.6, z = 9.4)
  const foos = group(office, 14.6, 0, 9.4);
  for (const dx of [-1.1, 1.1])
    for (const dz of [-0.62, 0.62]) box(foos, navy, dx, 0.52, dz, 0.16, 1.02, 0.16, 0.03);
  box(foos, ink, 0, 1.12, 0, 2.65, 0.38, 1.52, 0.07);
  box(foos, '#3a7d5c', 0, 1.23, 0, 2.38, 0.06, 1.28, 0.01);
  box(foos, white, 0, 1.265, 0, 0.04, 0.01, 1.26);
  // Khung thành 2 đầu
  for (const gx of [-1.24, 1.24]) box(foos, navy, gx, 1.24, 0, 0.12, 0.22, 0.48, 0.02);
  // 6 thanh thép ngang + tay cầm + cầu thủ 2 đội (san hô vs xanh dương)
  const rodXs = [-0.95, -0.57, -0.19, 0.19, 0.57, 0.95];
  rodXs.forEach((rx, rIdx) => {
    const isRed = rIdx % 2 === 0;
    box(foos, metal, rx, 1.36, 0, 0.035, 0.035, 2.18);
    box(foos, isRed ? coral : cobalt, rx, 1.36, isRed ? 1.12 : -1.12, 0.08, 0.08, 0.22, 0.02);
    const players = rIdx === 0 || rIdx === 5 ? [0] : [-0.36, 0, 0.36];
    for (const pz of players) {
      box(foos, isRed ? coral : cobalt, rx, 1.35, pz, 0.09, 0.2, 0.09, 0.02);
      ball(foos, white, rx, 1.48, pz, 0.055);
    }
  });
  ball(foos, white, 0, 1.29, 0, 0.055);

  // O) Lối đi lát gạch / Pathway gần camera nhất chạy ngang toàn studio (z = 13.4)
  const path = group(office, 0, 0, 13.4);
  box(path, dark ? '#7e8ba4' : '#cbd6e6', 0, 0.075, 0, 72, 0.05, 2.8, 0.02);
  for (const dz of [-1.42, 1.42]) {
    box(path, ink, 0, 0.095, dz, 72, 0.07, 0.14);
    box(path, sun, 0, 0.135, dz, 72, 0.025, 0.05);
  }
  // Các phiến đá bước chân dọc pathway & cột đèn lùn dẫn lối
  for (let p = -14; p <= 14; p++) {
    box(path, dark ? '#99a7be' : '#e8eef5', p * 2.35, 0.105, 0, 1.75, 0.03, 2.15, 0.04);
  }
  for (const bx of [-18, -10.5, -3, 4.5, 12, 19.5]) {
    const bol = group(path, bx, 0.08, 1.78);
    box(bol, navy, 0, 0.38, 0, 0.22, 0.72, 0.22, 0.05);
    box(bol, '!#ffe6ad', 0, 0.64, 0, 0.24, 0.14, 0.24, 0.03);
    box(bol, sun, 0, 0.75, 0, 0.24, 0.05, 0.24, 0.02);
  }
  // Bồn cây dài trang trí dọc rìa ngoài lối đi
  for (const px of [-14.2, -6.8, 0.8, 8.2, 15.8]) {
    const pl = group(path, px, 0.08, 2.05);
    box(pl, white, 0, 0.32, 0, 3.2, 0.58, 0.72, 0.1);
    box(pl, ink, 0, 0.58, 0, 3.0, 0.08, 0.56, 0.03);
    for (let j = 0; j < 7; j++) {
      ball(pl, ['#4f7a5c', '#6a8f66', '#89a079'][j % 3], -1.2 + j * 0.4, 0.86 + (j % 2) * 0.12, 0, 0.26, 0.32, 0.24);
    }
  }

  // Đặt điện thoại bàn ở phòng họp, booth cách âm & kệ thiết bị trái
  deskPhone(meet, 1.55, 1.35, 0.42, -0.35);
  deskPhone(booth, 0.75, 1.3, 0.55, -Math.PI / 2);
  deskPhone(credenza, 0.12, 1.5, 0, Math.PI / 2);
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
  deskPhone(lead, 1.68, 1.33, -0.25, -0.3);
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
    if (!dirty && angle === target && zoom === targetZoom && reduce && previousIndex === control.current.index) return;
    if (angle !== target || zoom !== targetZoom) dirty = true;
    previousIndex = control.current.index;
    previous = t;
    angle = reduce ? target : T.MathUtils.lerp(angle, target, 0.13);
    if (Math.abs(angle - target) < 0.0001) angle = target;
    zoom = reduce ? targetZoom : T.MathUtils.lerp(zoom, targetZoom, 0.12);
    if (Math.abs(zoom - targetZoom) < 0.0005) zoom = targetZoom;
    control.current.angle = angle;
    const half = Math.max(((9.8 + Math.abs(angle) * 2.2) * height) / width, 6.8 + Math.abs(angle) * 2.2) * zoom;
    camera.top = half;
    camera.bottom = -half;
    camera.right = (half * width) / height;
    camera.left = -camera.right;
    camera.position.set(22 * Math.sin(angle), 17.5, 22 * Math.cos(angle));
    camera.lookAt(0, 1.7, T.MathUtils.clamp((zoom - 1) / 0.28, 0, 1) * 1.5);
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
          // Bỏ qua nếu trình duyệt đã tự thoát fullscreen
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
        // Fallback sang CSS fullscreen nếu trình duyệt chặn Fullscreen API (vd iOS Safari)
      }
    }
    setFullscreen(true);
  }
  useEffect(() => {
    control.current.setFullscreen?.(fullscreen);
  }, [fullscreen]);
  useEffect(() => {
    const syncNative = () => {
      const active = document.fullscreenElement === roomRef.current || document.webkitFullscreenElement === roomRef.current;
      if (!active) setFullscreen(false);
      else setFullscreen(true);
    };
    const onKey = (e) => {
      if (e.key === 'Escape' && fullscreen && !document.fullscreenElement && !document.webkitFullscreenElement) {
        setFullscreen(false);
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
    <div
      ref={roomRef}
      className={
        'room' + (fallback ? ' fallback' : '') + (fullscreen ? ' is-fullscreen' : '')
      }
    >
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
