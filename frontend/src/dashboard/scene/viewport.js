import { MathUtils } from 'three';
import { plan } from './layout.js';

export const turnStep = 0.19;
export const officeAngle = 3 * turnStep;

export function officeZoom(width, fullscreen) {
  // Both the dashboard card and portrait fullscreen should frame the same desks.
  return MathUtils.lerp(0.88, fullscreen ? 1.55 : 1.4, MathUtils.smoothstep(width, 430, 800));
}

export function frameOffice(camera, aspect, angle, zoom, pan = 0, garden = 0) {
  // The garden view looks down more steeply so the near bank doesn't mask the koi.
  const wide = MathUtils.smoothstep(zoom, 1.75, 3.65);
  const turn = Math.abs(angle) * 2.2;
  const portrait = 1 - MathUtils.smoothstep(aspect, 0.48, 1.18);
  const officeHalf = Math.max((13.55 + turn) / aspect, 7.72 + turn) * Math.min(zoom, Math.max(1.55, 6.2 / aspect));
  const gardenHalf = Math.max(10.2, (14.45 - 8.3 * portrait) / aspect) * zoom;
  const half = MathUtils.lerp(officeHalf * (1 - 0.1 * portrait * wide), gardenHalf, garden);
  camera.top = half;
  camera.bottom = -half;
  camera.right = half * aspect;
  camera.left = -camera.right;
  const centre = MathUtils.lerp(5.45 + wide * 14.7 + portrait * (2.4 + 16.6 * wide), plan.garden + 15.6, garden);
  // At high yaw the far lower corner can look behind the rear wall.
  // Limit pitch only when the projected ground rectangle would cross it.
  // The camera aims above the floor. Reserve this height at the closest pinch zoom.
  const eyeHeight = 1.7;
  const limit = ((half - eyeHeight) * Math.cos(angle)) / (camera.right * Math.abs(Math.sin(angle)) - centre + plan.back);
  const pitch = Math.atan2(17.3 + 7 * garden + wide * 4, 22);
  const safePitch = limit > 0 && limit < Math.sin(pitch) ? Math.asin(limit) : pitch;
  camera.position.set(22 * Math.sin(angle), eyeHeight + 22 * Math.tan(safePitch), 22 * Math.cos(angle));
  camera.lookAt(0, eyeHeight, 0);
  camera.updateMatrixWorld();
  const sinPitch = camera.matrixWorld.elements[9];
  const groundHalf = half / sinPitch;
  const retreat = groundHalf * Math.sqrt(1 - sinPitch * sinPitch);
  camera.translateZ(retreat);
  // Orbit around the team in close-up, even when the portrait frame includes the park.
  const focus = portrait * (1 - wide) * (1 - garden);
  camera.position.x += pan + focus * (centre - 3.4) * Math.tan(angle);
  camera.position.z += centre;
  camera.far = 2 * retreat + 100;
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
  return Math.hypot(camera.right, groundHalf) + centre + 6;
}

export const panDistance = 20;
export function turnLimit(fullscreen) {
  return (fullscreen ? 5 : 4) * turnStep;
}
export function nextPan(pan, direction) {
  return MathUtils.clamp(pan + Math.sign(direction) * panDistance, -panDistance, panDistance);
}
export function nextTurn(current, direction, fullscreen) {
  const limit = turnLimit(fullscreen);
  const notch = Math.round(current / turnStep) + Math.sign(direction);
  return MathUtils.clamp(notch * turnStep, -limit, limit);
}
