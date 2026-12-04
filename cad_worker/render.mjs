/* Offscreen render: the same fixed views the Studio shows, drawn from the kernel mesh.
 *
 * No GPU and no image library: every triangle is projected orthographically, sorted back to front, shaded by its
 * normal and filled into an RGB buffer, and the buffer is encoded as a PNG. "Same angle, same size" is the point:
 * the visual check compares what the solver built, and a moving camera would make two rounds incomparable.
 */
import { encodePNG } from "./png.mjs";

export const VIEWS = ["iso", "front", "top", "right"];
export const SIZE = { width: 900, height: 675 };

const norm = (v) => {
  const l = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / l, v[1] / l, v[2] / l];
};
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/* camera: right, up and the direction towards the viewer */
const CAMERAS = {
  iso: { right: norm([1, 0.55, 0]), up: norm([-0.45, 1, 0.75]), look: norm([0.55, -0.6, 0.58]) },
  front: { right: [1, 0, 0], up: [0, 0, 1], look: [0, -1, 0] },
  top: { right: [1, 0, 0], up: [0, 1, 0], look: [0, 0, 1] },
  right: { right: [0, 1, 0], up: [0, 0, 1], look: [1, 0, 0] },
};

const BACKGROUND = [244, 243, 240];
const AMBIENT = 0.42;
const LIGHT = norm([0.35, -0.5, 0.8]);
const BASE = [178, 183, 189];

export function renderPNG(mesh, view = "iso", size = SIZE) {
  const cam = CAMERAS[view] || CAMERAS.iso;
  const { vertices: v, triangles: t } = mesh;
  const W = size.width, H = size.height;
  const px = new Float64Array(v.length / 3), py = new Float64Array(v.length / 3), pz = new Float64Array(v.length / 3);
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (let i = 0; i < v.length; i += 3) {
    const p = [v[i], v[i + 1], v[i + 2]];
    const x = dot(p, cam.right), y = dot(p, cam.up), z = dot(p, cam.look);
    px[i / 3] = x; py[i / 3] = y; pz[i / 3] = z;
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
  }
  const w = Math.max(1e-6, maxX - minX), h = Math.max(1e-6, maxY - minY);
  const scale = 0.86 * Math.min(W / w, H / h);
  const ox = W / 2 - scale * (minX + maxX) / 2, oy = H / 2 + scale * (minY + maxY) / 2;

  const rgb = new Uint8Array(W * H * 3);
  for (let i = 0; i < W * H; i++) {
    rgb[3 * i] = BACKGROUND[0]; rgb[3 * i + 1] = BACKGROUND[1]; rgb[3 * i + 2] = BACKGROUND[2];
  }

  const tris = [];
  for (let k = 0; k < t.length; k += 3) {
    const a = t[k], b = t[k + 1], c = t[k + 2];
    tris.push({ a, b, c, depth: (pz[a] + pz[b] + pz[c]) / 3 });
  }
  tris.sort((p, q) => p.depth - q.depth);          // farthest (smallest towards viewer) first

  for (const tri of tris) {
    const A = [ox + scale * px[tri.a], oy - scale * py[tri.a]];
    const B = [ox + scale * px[tri.b], oy - scale * py[tri.b]];
    const C = [ox + scale * px[tri.c], oy - scale * py[tri.c]];
    const ux = v[3 * tri.b] - v[3 * tri.a], uy = v[3 * tri.b + 1] - v[3 * tri.a + 1], uz = v[3 * tri.b + 2] - v[3 * tri.a + 2];
    const wx = v[3 * tri.c] - v[3 * tri.a], wy = v[3 * tri.c + 1] - v[3 * tri.a + 1], wz = v[3 * tri.c + 2] - v[3 * tri.a + 2];
    const n = norm(cross([ux, uy, uz], [wx, wy, wz]));
    if (dot(n, cam.look) < 0) n[0] = -n[0], n[1] = -n[1], n[2] = -n[2];
    const shade = AMBIENT + (1 - AMBIENT) * Math.abs(dot(n, LIGHT));
    const r = Math.min(255, Math.round(BASE[0] * shade));
    const g = Math.min(255, Math.round(BASE[1] * shade));
    const bl = Math.min(255, Math.round(BASE[2] * shade));
    fillTriangle(rgb, W, H, A, B, C, r, g, bl);
  }
  return encodePNG(W, H, rgb);
}

function fillTriangle(rgb, W, H, A, B, C, r, g, b) {
  const minX = Math.max(0, Math.floor(Math.min(A[0], B[0], C[0])));
  const maxX = Math.min(W - 1, Math.ceil(Math.max(A[0], B[0], C[0])));
  const minY = Math.max(0, Math.floor(Math.min(A[1], B[1], C[1])));
  const maxY = Math.min(H - 1, Math.ceil(Math.max(A[1], B[1], C[1])));
  const area = (B[0] - A[0]) * (C[1] - A[1]) - (C[0] - A[0]) * (B[1] - A[1]);
  if (Math.abs(area) < 1e-9) return;
  for (let y = minY; y <= maxY; y++) {
    for (let x = minX; x <= maxX; x++) {
      const w0 = ((B[0] - A[0]) * (y + 0.5 - A[1]) - (x + 0.5 - A[0]) * (B[1] - A[1])) / area;
      const w1 = ((x + 0.5 - A[0]) * (C[1] - A[1]) - (C[0] - A[0]) * (y + 0.5 - A[1])) / area;
      const w2 = 1 - w0 - w1;
      if (w0 < 0 || w1 < 0 || w2 < 0) continue;
      const o = 3 * (y * W + x);
      rgb[o] = r; rgb[o + 1] = g; rgb[o + 2] = b;
    }
  }
}
