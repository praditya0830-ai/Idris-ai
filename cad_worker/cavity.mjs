/* Closed internal cavities, read from the built solid itself.
 *
 * A cavity is material's opposite: an empty region that no path from the outside reaches. Cutting a pocket that
 * leaves a lid on it makes one; shelling a box with one face open does not, because the void meets the air at the
 * open face. The difference is not in the recipe - a `cut` with a depth of 20 looks the same either way - so it has
 * to be read from the geometry, which is what this module does:
 *
 *   1. the solid's mesh is sampled on a grid (the cell is reported with every answer);
 *   2. a cell is inside the material when a ray along +x crosses the surface an odd number of times;
 *   3. the empty cells reachable from the grid's border are the outside; empty cells left over are enclosed.
 *
 * The flood fill is exact on the grid, so the answer is "enclosed at this cell size", never "enclosed, period":
 * a hole narrower than a cell can be missed, which is why the cell is part of the answer and why a rule that cares
 * about a small escape hole asks again at a finer cell (see `dfm.mjs`).
 */
const AXIS = { x: 0, y: 1, z: 2 };

function boundsOf(vertices) {
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < vertices.length; i += 3) {
    for (let a = 0; a < 3; a++) {
      const v = vertices[i + a];
      if (v < lo[a]) lo[a] = v;
      if (v > hi[a]) hi[a] = v;
    }
  }
  return { lo, hi };
}

const round6 = (v) => Math.round(v * 1e6) / 1e6;

/**
 * -> {cell_mm, grid, cavities: [{volume_mm3, cells, at, bounds}], cavity_count, method}
 * `mesh` is {vertices: [...], triangles: [...]} in mm, as the kernel's `mesh()` gives it.
 */
export function closedCavities(mesh, opts = {}) {
  const vertices = mesh && mesh.vertices ? mesh.vertices : [];
  const triangles = mesh && mesh.triangles ? mesh.triangles : [];
  if (!vertices.length || !triangles.length) throw new Error("no mesh to look for a cavity in");
  const { lo, hi } = boundsOf(vertices);
  if (![lo[0], hi[0]].every(Number.isFinite) || hi[0] <= lo[0] || hi[2] <= lo[2]) {
    throw new Error("the mesh has no usable bounds");
  }

  // The grid is padded by a cell and a half, so the outside of the part is certainly in it.
  let cell = Math.max(0.05, Number(opts.cell_mm) || 1);
  const maxCells = Math.max(1e4, Number(opts.max_cells) || 4e6);
  let n, total;
  for (let guard = 0; guard < 24; guard++) {
    // The grid is shifted by an irrational-looking fraction of a cell: a cell centre that sits exactly on a face
    // sends its ray along that face, where the crossings are degenerate, and the parity then reads the wall as air.
    const pad = cell * 1.5;
    const skew = cell * 0.1234567;
    const o = [lo[0] - pad + skew, lo[1] - pad + skew, lo[2] - pad + skew];
    const span = [hi[0] + pad - o[0], hi[1] + pad - o[1], hi[2] + pad - o[2]];
    n = span.map((s) => Math.max(3, Math.ceil(s / cell)));
    total = n[0] * n[1] * n[2];
    if (total <= maxCells) {
      const origin = o;
      return fill({ vertices, triangles, origin, span, n, cell });
    }
    cell *= 1.4;
  }
  throw new Error(`the part is too big for the cavity grid at ${cell} mm cells`);
}

function fill({ vertices, triangles, origin, n, cell }) {
  const [nx, ny, nz] = n;
  const total = nx * ny * nz;
  const index = (i, j, k) => (i * ny + j) * nz + k;
  const inside = new Uint8Array(total);

  // Triangles bucketed by the (y, z) rows their bounding box touches: one row is one ray along +x, and a triangle
  // that reaches the row is tested for that ray only.
  const rowCount = ny * nz;
  const buckets = new Array(rowCount);
  const triCount = triangles.length / 3;
  const tx = new Float64Array(triCount * 3), ty = new Float64Array(triCount * 3), tz = new Float64Array(triCount * 3);
  for (let t = 0; t < triCount; t++) {
    for (let e = 0; e < 3; e++) {
      const v = triangles[t * 3 + e] * 3;
      tx[t * 3 + e] = vertices[v];
      ty[t * 3 + e] = vertices[v + 1];
      tz[t * 3 + e] = vertices[v + 2];
    }
    const y0 = Math.min(ty[t * 3], ty[t * 3 + 1], ty[t * 3 + 2]), y1 = Math.max(ty[t * 3], ty[t * 3 + 1], ty[t * 3 + 2]);
    const z0 = Math.min(tz[t * 3], tz[t * 3 + 1], tz[t * 3 + 2]), z1 = Math.max(tz[t * 3], tz[t * 3 + 1], tz[t * 3 + 2]);
    const j0 = Math.max(0, Math.floor((y0 - origin[1]) / cell)), j1 = Math.min(ny - 1, Math.floor((y1 - origin[1]) / cell));
    const k0 = Math.max(0, Math.floor((z0 - origin[2]) / cell)), k1 = Math.min(nz - 1, Math.floor((z1 - origin[2]) / cell));
    for (let j = j0; j <= j1; j++) {
      for (let k = k0; k <= k1; k++) {
        const row = j * nz + k;
        (buckets[row] || (buckets[row] = [])).push(t);
      }
    }
  }

  // A ray that crosses a closed surface an odd number of times grazed a facet (a vertex or an edge between two
  // triangles), so its row cannot be read along x. Those rows are read again along y instead of being guessed at:
  // on a closed solid the crossing count is always even, so an odd one is the test telling you it failed.
  const oddRows = new Uint8Array(ny * nz);
  const xs = [];
  for (let j = 0; j < ny; j++) {
    const y = origin[1] + (j + 0.5) * cell;
    for (let k = 0; k < nz; k++) {
      const row = buckets[j * nz + k];
      if (!row) continue;
      const z = origin[2] + (k + 0.5) * cell;
      xs.length = 0;
      for (const t of row) {
        const ay = ty[t * 3], by = ty[t * 3 + 1], cy = ty[t * 3 + 2];
        const az = tz[t * 3], bz = tz[t * 3 + 1], cz = tz[t * 3 + 2];
        const den = (by - ay) * (cz - az) - (cy - ay) * (bz - az);
        if (Math.abs(den) < 1e-12) continue;                 // the triangle is edge-on to the ray
        const u = ((y - ay) * (cz - az) - (cy - ay) * (z - az)) / den;
        const v = ((by - ay) * (z - az) - (y - ay) * (bz - az)) / den;
        if (u < 0 || v < 0 || u + v > 1) continue;
        xs.push(tx[t * 3] + u * (tx[t * 3 + 1] - tx[t * 3]) + v * (tx[t * 3 + 2] - tx[t * 3]));
      }
      if (!xs.length) continue;
      xs.sort((a, b) => a - b);
      if (xs.length % 2) { oddRows[j * nz + k] = 1; continue; }
      // Toggle from crossing to crossing: the material lies between an odd and the next even crossing.
      let c = 0;
      let on = false;
      for (let i = 0; i < nx; i++) {
        const x = origin[0] + (i + 0.5) * cell;
        while (c < xs.length && xs[c] < x) { on = !on; c++; }
        if (on) inside[index(i, j, k)] = 1;
      }
    }
  }

  for (let j = 0; j < ny; j++) {
    for (let k = 0; k < nz; k++) {
      if (!oddRows[j * nz + k]) continue;
      const zc = origin[2] + (k + 0.5) * cell;
      for (let i = 0; i < nx; i++) {
        const xc = origin[0] + (i + 0.5) * cell;
        const ys = [];
        for (let t = 0; t < triCount; t++) {
          const ax = tx[t * 3], bx = tx[t * 3 + 1], cx = tx[t * 3 + 2];
          const az = tz[t * 3], bz = tz[t * 3 + 1], cz = tz[t * 3 + 2];
          const den = (bx - ax) * (cz - az) - (cx - ax) * (bz - az);
          if (Math.abs(den) < 1e-12) continue;
          const u = ((xc - ax) * (cz - az) - (cx - ax) * (zc - az)) / den;
          const v = ((bx - ax) * (zc - az) - (xc - ax) * (bz - az)) / den;
          if (u < 0 || v < 0 || u + v > 1) continue;
          ys.push(ty[t * 3] + u * (ty[t * 3 + 1] - ty[t * 3]) + v * (ty[t * 3 + 2] - ty[t * 3]));
        }
        // the y ray is read the same way: count crossings below the cell's own centre
        let insideHere = false;
        const yc = origin[1] + (j + 0.5) * cell;
        for (const y of ys) if (y < yc) insideHere = !insideHere;
        inside[index(i, j, k)] = insideHere ? 1 : 0;
      }
    }
  }

  // Flood from every empty cell on the grid's border: that is the air outside the part.
  const reached = new Uint8Array(total);
  const queue = new Int32Array(total);
  let head = 0, tail = 0;
  const push = (i, j, k) => {
    if (i < 0 || j < 0 || k < 0 || i >= nx || j >= ny || k >= nz) return;
    const id = index(i, j, k);
    if (inside[id] || reached[id]) return;
    reached[id] = 1;
    queue[tail++] = id;
  };
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) { push(i, j, 0); push(i, j, nz - 1); }
  for (let i = 0; i < nx; i++) for (let k = 0; k < nz; k++) { push(i, 0, k); push(i, ny - 1, k); }
  for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) { push(0, j, k); push(nx - 1, j, k); }
  while (head < tail) {
    const id = queue[head++];
    const i = Math.floor(id / (ny * nz));
    const rem = id - i * ny * nz;
    const j = Math.floor(rem / nz);
    const k = rem - j * nz;
    push(i + 1, j, k); push(i - 1, j, k);
    push(i, j + 1, k); push(i, j - 1, k);
    push(i, j, k + 1); push(i, j, k - 1);
  }

  // What is left empty is enclosed: one connected group is one cavity.
  const cavities = [];
  const comp = new Uint8Array(total);       // the component being read, so "deep" can tell its cells from air
  let discarded = 0;
  const cellVolume = cell * cell * cell;
  for (let id = 0; id < total; id++) {
    if (inside[id] || reached[id]) continue;
    const members = [];
    const start = id;
    reached[id] = 1;
    comp[id] = 1;
    queue[0] = id;
    let qh = 0, qt = 1;
    let sx = 0, sy = 0, sz = 0;
    const blo = [Infinity, Infinity, Infinity], bhi = [-Infinity, -Infinity, -Infinity];
    while (qh < qt) {
      const cur = queue[qh++];
      members.push(cur);
      const i = Math.floor(cur / (ny * nz));
      const rem = cur - i * ny * nz;
      const j = Math.floor(rem / nz);
      const k = rem - j * nz;
      sx += origin[0] + (i + 0.5) * cell;
      sy += origin[1] + (j + 0.5) * cell;
      sz += origin[2] + (k + 0.5) * cell;
      for (let a = 0; a < 3; a++) {
        const p = [origin[0] + i * cell, origin[1] + j * cell, origin[2] + k * cell][a];
        const q = p + cell;
        if (p < blo[a]) blo[a] = p;
        if (q > bhi[a]) bhi[a] = q;
      }
      const near = [[i + 1, j, k], [i - 1, j, k], [i, j + 1, k], [i, j - 1, k], [i, j, k + 1], [i, j, k - 1]];
      for (const [a, b, c] of near) {
        if (a < 0 || b < 0 || c < 0 || a >= nx || b >= ny || c >= nz) continue;
        const nid = index(a, b, c);
        if (inside[nid] || reached[nid]) continue;
        reached[nid] = 1;
        comp[nid] = 1;
        queue[qt++] = nid;
      }
    }
    const m = members.length;
    // A cavity has to be at least one cell away from the surface: a one-cell sliver against the skin is a reading
    // artefact of a faceted surface (the mesh tolerance), not a void a tool could care about. This also keeps a
    // 1 mm gap at the grid's own scale from being reported as a cavity.
    const deep = members.some((cur) => {
      const i = Math.floor(cur / (ny * nz));
      const rem = cur - i * ny * nz;
      const j = Math.floor(rem / nz);
      const k = rem - j * nz;
      return [[i + 1, j, k], [i - 1, j, k], [i, j + 1, k], [i, j - 1, k], [i, j, k + 1], [i, j, k - 1]]
        .every(([a, b, c]) => {
          if (a < 0 || b < 0 || c < 0 || a >= nx || b >= ny || c >= nz) return false;
          const nid = index(a, b, c);
          return inside[nid] === 1 || comp[nid] === 1;
        });
    });
    if (!deep) { discarded++; continue; }
    cavities.push({
      cells: m,
      volume_mm3: round6(m * cellVolume),
      at: [round6(sx / m), round6(sy / m), round6(sz / m)],
      bounds: [[round6(blo[0]), round6(blo[1]), round6(blo[2])], [round6(bhi[0]), round6(bhi[1]), round6(bhi[2])]],
      first_cell: start,
    });
  }
  cavities.sort((a, b) => b.volume_mm3 - a.volume_mm3);
  let solid = 0;
  for (let id = 0; id < total; id++) if (inside[id]) solid++;
  const enclosed = cavities.reduce((n, c) => n + c.cells, 0);
  return {
    cell_mm: cell,
    cells: { solid, open: total - solid - enclosed, enclosed, total },
    discarded_skin_slivers: discarded,
    resolution_mm: cell,
    grid: [nx, ny, nz],
    cavity_count: cavities.length,
    cavities: cavities.map(({ first_cell, ...rest }) => rest),
    method: (`voxel flood fill on the kernel's own mesh: a ${cell} mm cell is material when a ray along x crosses ` +
             "the surface an odd number of times, and a void no path from the grid's border reaches is enclosed"),
  };
}
