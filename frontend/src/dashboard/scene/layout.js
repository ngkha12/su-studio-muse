// X runs along the façade. Positive Z points from the office into the park.
export const plan = {
  back: -5.4,
  hallBack: 12.15,
  hallFront: 16,
  garden: 16,
  studio: 19.5,
  meeting: -34,
  services: -48,
  pantry: 34,
  directorPitch: 10,
  deskPitch: 10,
  deskZ: 4.6,
  chiefZ: -3.1,
};
export const materials = {
  ink: '#1F2022',
  wall: '#E8E4DF',
  floor: '#D6D2CC',
  oak: '#4A3728',
  slate: '#514944',
  linen: '#f4ebd8',
  jade: '#594334',
  brass: '#dbac65',
  sage: '#79836a',
  rust: '#9E5B34',
  leather: '#d5b994',
  rug: '#a49481',
};
export const seatsPerBank = 6;
export const bankCenters = [-6.7, 6.7];
// Muse is the Chief. Staff slot numbers alternate sides down each table.
export const occupied = [0, 7, 3, 8];
export function localSeat(index) {
  const side = index % 2 === 0 ? -1 : 1;
  return [side * 1.73, (Math.floor(index / 2) - 1) * 2.85, (-side * Math.PI) / 2];
}
export function teamSeat(slot) {
  const [x, z, angle] = localSeat(slot % seatsPerBank);
  return [bankCenters[Math.floor(slot / seatsPerBank)] + x, plan.deskZ + z, angle];
}
export function visibleModules(pan, radius, start, pitch, sign) {
  const near = sign * (pan - start) - radius;
  const far = sign * (pan - start) + radius;
  const first = Math.max(0, Math.floor(near / pitch));
  return { first, count: Math.max(0, Math.ceil(far / pitch) - first) };
}
