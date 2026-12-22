import { falloffTexture, makeFinishes } from './scene/finishes';
import { createGarden } from './scene/garden';
import { useEffect, useRef, useState } from 'react';
import {
  ArrowCounterClockwiseIcon,
  ArrowClockwiseIcon,
  MapTrifoldIcon,
  TreeIcon,
  CaretLeftIcon,
  CaretRightIcon,
  CrownSimpleIcon,
  PlayIcon,
  PauseIcon,
  CornersOutIcon,
  CornersInIcon,
} from '@phosphor-icons/react';
import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import Sky from './Sky';
import Vinyl from './Vinyl';
import { batchFurniture, buildStudio } from './scene/studio';
import { createWings } from './scene/wings';
import { materials as colors, plan, occupied, teamSeat } from './scene/layout';
import { frameOffice, nextPan, nextTurn, officeAngle, officeZoom, panDistance, turnLimit } from './scene/viewport';
import { createPerimeter } from './scene/perimeter';
import { createPlants } from './scene/plants';
import { createProps } from './scene/props';

function build(canvas, staff, onSelect, labels, control, dark, vinylAnchor) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  // Furniture and lights stay static; reuse the shadow map while bots, clock & platter animate.
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  renderer.shadowMap.type = T.PCFShadowMap;

  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-10, 10, 7, -7, 0.1, 140);

  // Day: warm sunlight through windows. Night: cool moonlight + warm interior accent lamps.
  const light = new T.DirectionalLight(dark ? 0xbac8ff : 0xfff4e2, dark ? 0.54 : 2.12);
  light.position.set(-17, 46, 39);
  light.target.position.set(0, 0, 17);
  scene.add(light.target);
  light.castShadow = true;
  light.shadow.mapSize.set(2048, 2048);
  Object.assign(light.shadow.camera, { left: -44, right: 44, top: 33, bottom: -33, near: 0.1, far: 99 });
  light.shadow.normalBias = 0.035;
  light.shadow.radius = 3;
  const rim = new T.DirectionalLight(dark ? 0x7d8ab8 : 0xcfe3ff, dark ? 0.32 : 1);
  rim.position.set(6, 6, -8);
  scene.add(
    light,
    rim,
    new T.HemisphereLight(dark ? 0x9da8ad : 0xe6f1ff, dark ? 0x35404a : 0xd2ccc2, dark ? 0.48 : 1.6),
  );

  const geometry = new Map();
  const materials = new Map();
  const finishes = makeFinishes();
  const sphere = new T.SphereGeometry(1, 12, 8);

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
              : finishes.material(color);
      materials.set(color, mat);
    }
    const obj = new T.Mesh(shape, materials.get(color));
    obj.castShadow = obj.receiveShadow = !obj.material.isMeshBasicMaterial && color !== 'glass';
    obj.position.set(x, y, z);
    parent.add(obj);
    return obj;
  }

  function box(parent, color, x, y, z, w, h, d, r = 0) {
    if (!r) {
      if (!geometry.has('unit')) geometry.set('unit', new T.BoxGeometry());
      const result = mesh(parent, geometry.get('unit'), color, x, y, z);
      result.scale.set(w, h, d);
      return result;
    }
    const key = [w, h, d, r].join();
    if (!geometry.has(key)) geometry.set(key, new RoundedBoxGeometry(w, h, d, 1, r));
    return mesh(parent, geometry.get(key), color, x, y, z);
  }

  function ball(parent, color, x, y, z, w, h = w, d = w) {
    const obj = mesh(parent, sphere, color, x, y, z);
    obj.scale.set(w, h, d);
    return obj;
  }

  // Preserve bot colours against the walnut and plaster surfaces.
  const palette = {
    navy: '#22324a',
    metal: '#5a6272',
    white: '#f3f5f8',
    ink: colors.ink,
    sun: '#d9a441',
    cobalt: '#3a6db5',
    coral: '#d0614a',
    skyBlue: '#9cc3e6',
    top: dark ? '#c9d3df' : '#dfe7f0',
    plaster: colors.wall,
  };
  const { navy, metal, white, ink, sun, coral } = palette;
  const kit = { group, box, ball, palette, mesh, geometry, dark };

  const office = group(scene, 0, 0, 0);
  const studio = group(office, 0, 0, 0);
  const plants = createPlants(kit, studio);
  const props = createProps(kit, plants, studio, dark);

  const perimeter = createPerimeter(office, kit);
  const park = createGarden(office, dark);
  // Vietnam time, centred on the mullion between the two window bays.
  const clock = group(office, 0, 2.66, -5.28);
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

  const halo = dark
    ? new T.SpriteMaterial({
        map: falloffTexture(),
        color: 0xffaf50,
        transparent: true,
        opacity: 0.54,
        blending: T.AdditiveBlending,
        depthWrite: false,
      })
    : null;
  function lamp(x, z, s = 0.96) {
    const g = group(office, x, 0, z);
    g.scale.setScalar(s);
    ball(g, metal, 0, 0.12, 0, 0.49, 0.09, 0.49);
    box(g, sun, 0, 1.58, 0, 0.09, 3, 0.09);
    ball(g, '!#ffe7b1', 0, 3.17, 0, 0.53, 0.53, 0.53);
    ball(g, sun, 0, 2.78, 0, 0.32, 0.15, 0.32);
    const bulb = new T.PointLight(0xffc98a, dark ? 16 : 3.5, dark ? 7.1 : 5.2);
    bulb.position.set(0, 3.05, 0.17);
    g.add(bulb);
    if (halo) {
      const glow = new T.Sprite(halo);
      glow.position.copy(bulb.position);
      glow.scale.setScalar(4.55);
      g.add(glow);
    }
  }

  const { vinyl, platter, outline } = buildStudio(studio, kit, plants, props, lamp);
  const wings = createWings(office, kit);
  const releaseFurniture = batchFurniture(studio, vinyl);

  const desks = staff.map(({ color }, i) => {
    const [x, z, angle] = i === 0 ? [0, plan.chiefZ, 0] : teamSeat(occupied[i - 1]);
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
    // Edge trim keeps each bot’s colour visible from side and rear views.
    const tint = new T.Color(color);
    const panel = '!#' + tint.clone().multiplyScalar(dark ? 0.68 : 0.52).getHexString();
    const pixel = '!#' + tint.clone().lerp(new T.Color(0xffffff), 0.68).getHexString();
    box(monitor, panel, 0, 0.65, 0.075, 1.23, 0.76, 0.02);
    box(monitor, '!' + color, 0, 0.65, 0.024, 1.39, 0.9, 0.044, 0.02);
    box(monitor, metal, 0, 0.65, -0.08, 0.6, 0.42, 0.04, 0.04);
    ball(monitor, pixel, 0, 0.66, -0.105, 0.075, 0.075, 0.02);
    box(monitor, '!' + color, 0, 0.96, -0.069, 1.07, 0.042, 0.015);
    // Keep the spill on the bot's side, just ahead of the panel and above the keys.
    const spill = new T.PointLight(tint, dark ? 1.45 : 0.48, 1.86, 1.35);
    spill.position.set(0, 1.08, 0.86);
    monitor.add(spill);
    if (halo) {
      const bloom = new T.SpriteMaterial({
        map: halo.map,
        color: tint,
        opacity: 0.5,
        blending: T.AdditiveBlending,
        depthWrite: false,
      });
      materials.set(`monitor-glow-${i}`, bloom);
      const glow = new T.Sprite(bloom);
      glow.position.set(0, 0.61, 0.29);
      glow.scale.set(2.85, 2.35, 1);
      glow.raycast = () => {};
      monitor.add(glow);
    }
    if (i === 3) {
      for (let j = 0; j < 4; j++)
        for (let k = 0; k < 4; k++)
          box(monitor, (j + k) % 2 ? pixel : navy, j * 0.16 - 0.24, k * 0.16 + 0.41, 0.1, 0.16, 0.16, 0.03);
    } else if (i === 2) {
      for (let j = 0; j < 5; j++) {
        const h = 0.15 + 0.4 * Math.abs(Math.sin(j + i));
        box(monitor, pixel, j * 0.21 - 0.42, 0.34 + h / 2, 0.1, 0.125, h, 0.03);
      }
    } else if (i === 4) {
      for (const j of [-1, 1])
        for (const k of [-1, 1])
          box(monitor, k === j ? pixel : navy, j * 0.26, k * 0.15 + 0.65, 0.1, 0.44, 0.2, 0.03);
    } else {
      for (const j of [-1, 1]) {
        ball(monitor, pixel, -0.42, 0.65 + j * 0.17, 0.1, 0.09);
        box(monitor, pixel, 0.06, 0.69 + j * 0.17, 0.1, 0.72, 0.05, 0.03);
        box(monitor, pixel, -0.06, 0.58 + j * 0.17, 0.1, 0.48, 0.05, 0.03);
      }
    }
    box(desk, color, -1.06, 1.54, 0.75, 0.34, 0.44, 0.34, 0.085);
    box(desk, navy, -1.06, 1.764, 0.75, 0.25, 0.014, 0.25);
    for (let j = 0; j < 3; j++)
      box(desk, j === 1 ? color : white, 0.8, 1.38 + 0.07 * j, 0.95, 0.62, 0.065, 0.4).rotation.y = -0.2 + j * 0.12;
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
  const targets = [...desks.map(({ desk }) => desk), vinyl];
  vinyl.userData.agent = 'vinyl';
  function hit(e) {
    const rect = canvas.getBoundingClientRect();
    ray.setFromCamera(
      {
        x: ((e.clientX - rect.left) / rect.width) * 2 - 1,
        y: 1 - ((e.clientY - rect.top) / rect.height) * 2,
      },
      camera,
    );
    let obj = ray.intersectObjects(targets, true)[0]?.object;
    while (obj && obj.userData.agent == null) obj = obj.parent;
    return obj?.userData.agent;
  }
  canvas.onclick = (e) => {
    if (didDrag) return;
    const target = hit(e);
    if (target === 'vinyl') control.current.toggleVinyl?.();
    else {
      control.current.closeVinyl?.();
      onSelect(target ?? null);
    }
  };
  // Isolate the finish so hover affects only the gramophone,
  // even though the rest of the office shares its walnut and brass.
  const haze = new Map();
  vinyl.traverse((part) => {
    if (!part.isMesh || part === outline) return;
    const base = part.material;
    if (!haze.has(base)) {
      const veil = base.clone();
      veil.color.multiplyScalar(0.55);
      if (veil.emissive) veil.emissive.set('#92887e').multiplyScalar(0.48);
      haze.set(base, veil);
    }
  });
  let highlighted = false;
  function highlight(active) {
    if (active === highlighted) return;
    highlighted = active;
    outline.visible = active;
    vinyl.traverse((part) => {
      if (!part.isMesh || part === outline) return;
      if (active) {
        part.userData.rest = part.material;
        part.material = haze.get(part.material);
      } else part.material = part.userData.rest;
    });
    dirty = true;
  }
  control.current.highlightVinyl = highlight;
  canvas.onpointermove = (e) => {
    if (e.pointerType === 'touch') return;
    const target = hit(e);
    canvas.style.cursor = target == null ? 'grab' : 'pointer';
    highlight(target === 'vinyl' && !e.buttons);
  };

  const defaultZoom = () => officeZoom(canvas.clientWidth, control.current.fullscreen);
  let garden = control.current.garden ?? 0,
    targetGarden = garden,
    angle = control.current.angle ?? officeAngle,
    target = angle,
    pan = control.current.panTarget ?? 0,
    targetPan = pan,
    zoom = garden ? 2.52 : defaultZoom(),
    targetZoom = zoom,
    dragging,
    didDrag = false,
    width,
    height,
    frame,
    previous = -100;
  let previousReduce;
  let dirty = true,
    previousIndex,
    visible = true;
  const visibility = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
  });
  visibility.observe(canvas);

  const touches = new Map();
  let pinch;
  function fingerDistance() {
    const [a, b] = touches.values();
    return Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY));
  }
  canvas.onpointerdown = (e) => {
    const touch = e.pointerType === 'touch';
    if (touch) {
      touches.set(e.pointerId, e);
      if (touches.size > 1) {
        if (touches.size === 2) pinch = { distance: fingerDistance(), zoom: targetZoom };
        dragging = null;
        didDrag = true;
        return;
      }
    }
    didDrag = false;
    if (touch || hit(e) == null) dragging = [e.clientX, target];
  };
  canvas.addEventListener('pointermove', drag);
  function drag(e) {
    if (touches.has(e.pointerId)) {
      touches.set(e.pointerId, e);
      if (pinch && touches.size === 2) {
        targetZoom = T.MathUtils.clamp((pinch.zoom * pinch.distance) / fingerDistance(), 0.55, 3.65);
        return;
      }
    }
    if (!e.buttons || !dragging) return;
    const dx = e.clientX - dragging[0];
    if (Math.abs(dx) > 4) didDrag = true;
    const maxAngle = turnLimit(control.current.fullscreen);
    const speed = e.pointerType === 'touch' ? Math.max(0.004, 2.4 / width) : 0.004;
    if (didDrag) target = T.MathUtils.clamp(dragging[1] + dx * speed, -maxAngle, maxAngle);
  }
  function onWheel(e) {
    if (!control.current.fullscreen) return;
    e.preventDefault();
    targetZoom = T.MathUtils.clamp(targetZoom + e.deltaY * 0.0012, 0.86, 3.65);
    dirty = true;
  }
  canvas.addEventListener('wheel', onWheel, { passive: false });
  canvas.onpointerup = canvas.onpointerleave = canvas.onpointercancel = (e) => {
    touches.delete(e.pointerId);
    if (touches.size < 2) pinch = null;
    if (e.type === 'pointerleave') highlight(false);
    dragging = null;
  };
  control.current.rotate = (direction) => {
    target = nextTurn(target, direction, control.current.fullscreen);
  };
  function setPan(value) {
    targetPan = value;
    control.current.panTarget = value;
    control.current.onPan(value);
    dirty = true;
  }
  control.current.shift = (direction) => setPan(nextPan(targetPan, direction));
  control.current.park = () => {
    targetGarden = targetGarden ? 0 : 1;
    setPan(0);
    target = targetGarden ? 0 : officeAngle;
    targetZoom = targetGarden ? 2.52 : defaultZoom();
    dirty = true;
  };
  control.current.overview = () => {
    const overview = targetGarden || targetZoom <= 2.4;
    targetGarden = 0;
    setPan(0);
    targetZoom = overview ? 3.65 : defaultZoom();
    target = overview ? 0 : officeAngle;
    dirty = true;
  };
  control.current.setFullscreen = (isFs) => {
    control.current.fullscreen = isFs;
    targetZoom = targetGarden ? 2.52 : defaultZoom();
    if (!isFs) target = T.MathUtils.clamp(target, -turnLimit(false), turnLimit(false));
    dirty = true;
  };

  const size = new ResizeObserver(() => {
    dirty = true;
    const wasDefault = width && targetZoom === officeZoom(width, control.current.fullscreen);
    width = canvas.clientWidth;
    if (wasDefault) targetZoom = defaultZoom();
    height = canvas.clientHeight;
    renderer.setSize(width, height, false);
  });
  size.observe(canvas);
  const tagSize = new ResizeObserver(() => {
    dirty = true;
  });
  labels.current.forEach((label) => label && tagSize.observe(label));

  function placeTags() {
    // Keep a touch-sized handle attached to the platter, even on narrow screens.
    const point = platter.getWorldPosition(new T.Vector3()).project(camera);
    const x = ((point.x + 1) * width) / 2;
    const y = ((1 - point.y) * height) / 2;
    const anchor = vinylAnchor.current;
    const hidden = garden > 0.5 || Math.abs(point.x) > 1 || Math.abs(point.y) > 1;
    anchor.style.visibility = hidden ? 'hidden' : '';
    anchor.style.transform = 'translate(' + x + 'px,' + y + 'px)';
    // Keep the three actions in frame without moving the hit target.
    anchor.style.setProperty('--actions-x', T.MathUtils.clamp(x, 68, width - 68) - x + 'px');
    const lift = Math.max(49, (1.52 * width) / camera.right + 19);
    const below = (width < 540 || y <= lift + 24) && y + lift + 24 <= height;
    anchor.style.setProperty('--actions-y', (below ? lift : -lift) + 'px');
    const tags = desks
      .map(({ desk }, i) => {
        const element = labels.current[i];
        const p = desk.localToWorld(new T.Vector3(-0.18, 3.53, -0.64)).project(camera);
        // Leave the clock visible above the Chief, including when orbiting.
        if (i === 0)
          p.y = Math.max(p.y, clock.localToWorld(new T.Vector3(0, 1.17, 0)).project(camera).y + 14 / height);
        element.style.visibility =
          garden > 0.5 || Math.abs(p.x) > 1.03 || (i !== 0 && Math.abs(p.y) > 1.03) ? 'hidden' : '';
        return {
          element,
          origin: ((p.x + 1) * width) / 2,
          x: ((p.x + 1) * width) / 2,
          y: Math.max(
            element.offsetHeight + 4,
            ((1 - p.y) * height) / 2 - (i === 0 ? 0 : T.MathUtils.smoothstep(zoom, 2.2, 3.4) * 28),
          ),
          half: element.offsetWidth / 2,
          h: element.offsetHeight,
        };
      })
      .filter(({ element }) => !element.style.visibility)
      .sort((a, b) => a.x - b.x);
    const spacing = width < 640 ? 13 : 6;
    // Spread diagonal neighbours too: a lower tag can cover the other bot's monitor.
    for (let pass = 0; pass < tags.length; pass++) {
      for (const [i, a] of tags.entries()) {
        a.x = T.MathUtils.clamp(a.x, a.half + 3, width - a.half - 3);
        for (const b of tags.slice(i + 1)) {
          const dy = Math.max(a.y - a.h - b.y, b.y - b.h - a.y);
          if (dy > spacing + 26) continue;
          const gap = a.x + a.half + spacing - (b.x - b.half) - Math.max(0, dy - spacing);
          if (gap > 0) {
            const shift = Math.min(gap * 0.5, width - b.half - 3 - b.x);
            a.x -= gap - shift;
            b.x += shift;
          }
        }
      }
    }
    // Keep labels inside the viewport, staggering long names in the overview.
    for (const [i, tag] of tags.entries()) {
      tag.x = T.MathUtils.clamp(tag.x, tag.half + 3, width - tag.half - 3);
      for (const prior of tags.slice(0, i)) {
        if (tag.x - prior.x >= tag.half + prior.half + 4) continue;
        if (tag.y - tag.h > prior.y + 6 || prior.y - prior.h > tag.y + 6) continue;
        const above = prior.y - prior.h - 8;
        tag.y = above >= tag.h + 4 ? above : prior.y + tag.h + 8;
      }
      const offset = Math.max(0, tag.half - 10);
      const tip = T.MathUtils.clamp(tag.origin - tag.x, -offset, offset);
      tag.element.style.setProperty('--tip', tip + 'px');
      tag.element.style.transform = 'translate(-50%,-100%) translate(' + tag.x + 'px,' + tag.y + 'px)';
    }
  }

  function render(t) {
    frame = requestAnimationFrame(render);
    if (!visible || document.hidden || !width || !height) return;
    const moving = garden !== targetGarden || pan !== targetPan || angle !== target || zoom !== targetZoom;
    const elapsed = t - previous;
    if (elapsed < (moving ? 15 : 32)) return;
    // Time-based damping keeps swipes consistent across refresh rates and slower phones.
    const reduce = control.current.reduce;
    const ease = (rate) => (reduce ? 1 : 1 - (1 - rate) ** (Math.min(elapsed, 80) * 0.03));
    if (!dirty && !moving && reduce && previousReduce && previousIndex === control.current.index) return;
    previousReduce = reduce;
    if (moving) dirty = true;
    pan = T.MathUtils.lerp(pan, targetPan, ease(0.19));
    if (Math.abs(pan - targetPan) < 0.01) pan = targetPan;

    previousIndex = control.current.index;
    previous = t;
    angle = T.MathUtils.lerp(angle, target, ease(0.13));
    if (Math.abs(angle - target) < 0.0001) angle = target;
    zoom = T.MathUtils.lerp(zoom, targetZoom, ease(0.12));
    if (Math.abs(zoom - targetZoom) < 0.0005) zoom = targetZoom;
    control.current.angle = angle;
    garden = T.MathUtils.lerp(garden, targetGarden, ease(0.12));
    if (Math.abs(garden - targetGarden) < 0.0005) garden = targetGarden;
    control.current.garden = garden;
    const radius = frameOffice(camera, width / height, angle, zoom, pan, garden);
    const span = camera.right + (Math.abs(Math.sin(angle)) * camera.top) / camera.matrixWorld.elements[9];
    park.cover(pan, span);
    if (!reduce && Math.abs(pan) < span + 28) park.update(t * 0.001);
    perimeter.cover(radius, pan);
    // The occupied strip is shallow even when portrait mode shows a long garden.
    const cosYaw = Math.abs(camera.matrixWorld.elements[0]);
    const sinYaw = Math.abs(camera.matrixWorld.elements[2]);
    wings.update(pan, Math.min(radius, (camera.right + 39 * sinYaw) / cosYaw));
    const cameraPitch = -Math.asin(camera.matrixWorld.elements[9]);
    updateClockVN();
    if (!reduce && control.current.playing) platter.rotation.y = -t * 0.00349;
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
      const yaw = active ? angle - desk.rotation.y : -desk.rotation.y * 0.28;
      const turn = ease(0.18);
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
      canvas.onpointercancel =
      canvas.onpointerup =
      canvas.onpointerleave =
        null;
    canvas.removeEventListener('pointermove', drag);
    canvas.removeEventListener('wheel', onWheel);
    geometry.forEach((g) => g.dispose());
    sphere.dispose();
    delete control.current.highlightVinyl;
    haze.forEach((m) => m.dispose());
    materials.forEach((m) => m.dispose());
    wings.dispose();
    releaseFurniture();
    perimeter.dispose();
    halo?.map.dispose();
    halo?.dispose();
    finishes.dispose();
    park.dispose();
    light.shadow.dispose();
    // A theme change reuses this canvas and its WebGL context.
    renderer.resetState();
    renderer.dispose();
  };
}

export default function Scene({ staff, select, counts, dark }) {
  const roomRef = useRef(),
    ref = useRef(),
    labels = useRef([]),
    control = useRef({ fullscreen: false });
  const [motion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)'));
  const [reduced, setReduced] = useState(motion.matches);
  const [allowMotion, setAllowMotion] = useState(false);
  control.current.reduce = reduced && !allowMotion;
  useEffect(() => {
    function syncMotion() {
      setReduced(motion.matches);
      setAllowMotion(false);
    }
    motion.addEventListener('change', syncMotion);
    return () => motion.removeEventListener('change', syncMotion);
  }, [motion]);
  const [fallback, setFallback] = useState(false);
  const [focused, setFocused] = useState(null);
  const [fullscreen, setFullscreen] = useState(false);
  const vinylAnchor = useRef(null);
  const [panTarget, setPanTarget] = useState(0);
  control.current.onPan = setPanTarget;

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
        control.current.rotate?.(e.key === 'ArrowRight' ? 1 : -1);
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
    return build(ref.current, staff, (i) => control.current.select(i), labels, control, dark, vinylAnchor);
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
          {i === 0 && <CrownSimpleIcon />}
          <span>{p.name}</span>
          {counts[i] > 0 && <b className="unread">{counts[i]}</b>}
        </button>
      ))}
      <Vinyl anchor={vinylAnchor} control={control} />
      {reduced && !fallback && (
        <button
          type="button"
          className="icon motion-toggle"
          aria-label={allowMotion ? 'Giảm chuyển động' : 'Bật chuyển động văn phòng'}
          title={allowMotion ? 'Giảm chuyển động' : 'Bật chuyển động văn phòng'}
          onClick={() => setAllowMotion((value) => !value)}
        >
          {allowMotion ? <PauseIcon /> : <PlayIcon />}
        </button>
      )}
      {!fallback && (
        <div className="camera">
          {[
            [-1, CaretLeftIcon, 'Dọc hành lang trái'],
            [1, CaretRightIcon, 'Dọc hành lang phải'],
          ].map(([dir, Icon, label]) => (
            <button
              type="button"
              className="icon"
              key={label}
              aria-label={label}
              title={label}
              disabled={panTarget === dir * panDistance}
              onClick={() => control.current.shift?.(dir)}
            >
              <Icon />
            </button>
          ))}
          <button
            className="icon"
            type="button"
            aria-label="Xem sân vườn"
            title="Sân vườn / Văn phòng"
            onClick={() => control.current.park?.()}
          >
            <TreeIcon />
          </button>
          <button
            className="icon"
            type="button"
            aria-label="Xem toàn cảnh"
            title="Toàn cảnh / Cận cảnh"
            onClick={() => control.current.overview?.()}
          >
            <MapTrifoldIcon />
          </button>
          {[
            [-1, ArrowCounterClockwiseIcon],
            [1, ArrowClockwiseIcon],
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
            {fullscreen ? <CornersInIcon /> : <CornersOutIcon />}
          </button>
        </div>
      )}
    </div>
  );
}
