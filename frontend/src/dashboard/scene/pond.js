import * as T from 'three';

// Pond profile in local park coordinates, drawn from the bridge clockwise.
export const shoreline = [
  [0, 11.59],
  [4.6, 8.8],
  [8, 9],
  [13.7, 10.3],
  [19.5, 9.7],
  [24, 11.4],
  [25.5, 15.1],
  [23.3, 18.6],
  [19.3, 20.2],
  [14.4, 22.1],
  [9.1, 21.8],
  [5, 20.6],
  [2.4, 18.35],
  [0, 17.27],
  [-2.4, 18.3],
  [-6, 21],
  [-10, 21.6],
  [-14, 20.25],
  [-19, 20],
  [-22.9, 17.8],
  [-24.3, 14.5],
  [-23.2, 11.8],
  [-19.3, 10.8],
  [-16.1, 10],
  [-12.4, 7.9],
  [-9.1, 7.85],
  [-5, 9.75],
];
export function curveXZ(points, closed = false) {
  return new T.CatmullRomCurve3(
    points.map(([x, z]) => new T.Vector3(x, 0, z)),
    closed,
  );
}

// Bake distance to the irregular shore into a tiny depth map once, off the
// render loop. The two passes spread distance inland from every edge pixel.
function depthMap(points) {
  const w = 256,
    h = 128;
  const a = new Uint8Array(w * h).fill(255);
  for (const { x, z } of points) {
    const i = Math.round(((x + 26) / 52) * (w - 1)),
      j = Math.round(((z - 6) / 18) * (h - 1));
    a[j * w + i] = 0;
  }
  for (const sign of [1, -1]) {
    for (let k = 0; k < a.length; k++) {
      const i = sign === 1 ? k : a.length - 1 - k;
      a[i] = Math.min(
        a[i],
        (a[i - sign] ?? 255) + 10,
        (a[i - w * sign] ?? 255) + 7,
        (a[i - sign * (w + 1)] ?? 255) + 12,
        (a[i - sign * (w - 1)] ?? 255) + 12,
      );
    }
  }
  const map = new T.DataTexture(a, w, h, T.RedFormat);
  map.minFilter = map.magFilter = T.LinearFilter;
  map.needsUpdate = true;
  return map;
}

export function createPond(root, dark) {
  const shore = curveXZ(shoreline, true);
  const depth = depthMap(shore.getPoints(1400));
  const outline = shore.getPoints(208).map((p) => new T.Vector2(p.x, -p.z));
  const shape = new T.ShapeGeometry(new T.Shape(outline));
  shape.rotateX(-Math.PI / 2);
  const vertexShader = `
    varying vec2 p;
    void main(){p=position.xz;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}
  `;
  const uniforms = { time: { value: 0 }, depthTex: { value: depth }, brightness: { value: dark ? 0.25 : 1 } };
  const bed = new T.ShaderMaterial({
    vertexShader,
    uniforms,
    fragmentShader: `
    varying vec2 p;
    uniform sampler2D depthTex;
    uniform float brightness;
    void main(){
      float depth = texture2D(depthTex,(p+vec2(26.,-6.))/vec2(52.,18.)).r;
      float sand = .98+.02*sin(p.x*11.+sin(p.y*27.))*cos(p.y*19.);
      vec3 base=mix(vec3(.18,.35,.24),vec3(.012,.10,.12),smoothstep(0.,1.,depth));
      gl_FragColor=vec4(base*brightness*sand,1.);
      #include <colorspace_fragment>
    }`,
  });
  const ripples = new T.ShaderMaterial({
    vertexShader,
    uniforms,
    transparent: true,
    depthWrite: false,
    fragmentShader: `
    varying vec2 p;
    uniform float time,brightness;
    void main(){
      float u=p.x*2.7+time*.65;
      float v=p.y*10.+sin(u)+sin(p.x*1.7+p.y*1.4-time);
      float wave=sin(v+time)+.62*cos(u*1.35+v*.42-time*.8)+.34*sin(p.y*21.-u);
      float glint=smoothstep(1.45,1.93,wave);
      vec3 tint=mix(vec3(.048,.38,.43),vec3(.74,.91,.84),glint);
      gl_FragColor=vec4(tint*brightness,.24+.33*glint+.028*wave);
      #include <colorspace_fragment>
    }`,
  });
  for (const [mat, y] of [
    [bed, 0.084],
    [ripples, 0.38],
  ]) {
    const surface = new T.Mesh(shape, mat);
    surface.position.y = y;
    root.add(surface);
  }
  // One low-poly instanced school. The tail sweeps independently of the
  // head, and each body follows the tangent of its own elliptical orbit.
  const routes = [
    [-13, 14.4, 5.7, 3.8],
    [-13, 14.4, 5.4, 3],
    [-15, 15, 5.3, 2],
    [-8, 14.8, 3, 2.9],
    [-7, 14.7, 3.5, 2.5],
    [7.5, 15, 3.4, 3.4],
    [8, 14, 3.9, 2.6],
    [15, 12.9, 4.1, 1.6],
    [18, 14.7, 3, 2.2],
    [13, 19.4, 3.8, 1.22],
    [12, 19.4, 4, 1.09],
  ];
  const school = new T.InstancedMesh(
    new T.SphereGeometry(1, 8, 6),
    new T.MeshBasicMaterial({ color: dark ? 0xc4c4cc : 0xffffff }),
    routes.length * 7,
  );
  school.frustumCulled = false;
  root.add(school);
  const orange = new T.Color('#ff7226'),
    white = new T.Color('#fff2d5'),
    gold = new T.Color('#ffba3a');
  const pivot = new T.Object3D(),
    local = new T.Object3D(),
    matrix = new T.Matrix4();
  routes.forEach((_, i) => {
    const base = i % 3 === 2 ? gold : white;
    [base, orange, orange, base, base, white, white].forEach((color, j) => school.setColorAt(i * 7 + j, color));
  });
  function update(t) {
    uniforms.time.value = t;
    let id = 0;
    function part(x, y, z, sx, sy, sz, angle = 0) {
      local.position.set(x, y, z);
      local.scale.set(sx, sy, sz);
      local.rotation.y = angle;
      local.updateMatrix();
      school.setMatrixAt(id++, matrix.multiplyMatrices(pivot.matrix, local.matrix));
    }
    routes.forEach(([x, z, a, b], i) => {
      const phase = i * 2.24 + t * (0.18 + 0.009 * i) * (i % 3 === 0 ? -1 : 1);
      const dx = Math.cos(phase),
        dz = Math.sin(phase),
        wag = 0.38 * Math.sin(t * 4 + i);
      pivot.position.set(x + a * dx, 0.218, z + b * dz);
      pivot.rotation.y = Math.atan2(-a * dz, b * dx) + (i % 3 === 0 ? Math.PI : 0);
      pivot.updateMatrix();
      part(0, 0, 0, 0.213, 0.096, 0.64);
      part(0, 0.05, 0.31, 0.186, 0.07, 0.22);
      part(0.04, 0.04, -0.16, 0.158, 0.07, 0.18);
      for (const side of [-1, 1])
        part(wag * -0.22 + side * 0.068, 0, -0.69, 0.089, 0.035, 0.229, wag - side * 0.31);
      for (const side of [-1, 1]) part(side * 0.218, 0, 0.06, 0.099, 0.035, 0.157, -side * 0.5);
    });
    school.instanceMatrix.needsUpdate = true;
  }
  update(0);
  return {
    shore,
    update,
    dispose() {
      school.geometry.dispose();
      school.material.dispose();
      school.dispose();
      shape.dispose();
      bed.dispose();
      ripples.dispose();
      depth.dispose();
    },
  };
}
