/* The kernel's manufacturability rules that need the solid, not the recipe.
 *
 * The first one is a closed internal cavity. A pocket with a lid left on it is a perfectly valid solid and a
 * perfectly impossible machined part: no cutter reaches inside, and no code path noticed, because the numbers were
 * right. So the rule reads the built geometry (`cavity.mjs`), and the process decides what a cavity means:
 *
 *   machining (3-axis, 5-axis, turning), sheet metal, casting without a core
 *       a closed cavity cannot be made: no tool access. Red.
 *   laser powder bed fusion (LPBF / SLM / DMLS)
 *       a closed cavity is fine when powder can leave it, so it needs an escape hole. Red without one.
 *
 * The powder-escape limit is not invented here: it is the LPBF row that `design_flow.LPBF_LIMITS` and
 * `physics/dfm_rules.py` already carry ("a closed cavity needs powder removal holes", ISO/ASTM 52911-1:2019 and
 * Ceccanti et al. 2021), with the smallest hole the PBF-LB/M guidance gives as printable - 0.5 mm, the same figure
 * as `WALL_SOURCE["lpbf"]`. The Python side passes its own numbers in the request, so both sides cannot drift apart
 * silently; `POWDER_ESCAPE_MIN_MM` below is the default when a caller sends none.
 */
import { closedCavities } from "./cavity.mjs";

export const POWDER_ESCAPE_MIN_MM = 0.5;

export const CAVITY_SOURCE = {
  no_tool_access: ("Machining, sheet-metal and cored-less casting guidelines: a pocket only a cutter can reach is " +
    "made from an open face. A closed internal cavity has no tool access, so it cannot be machined (turning, 3-axis " +
    "or 5-axis milling), formed from sheet, or cast without a core. A workshop rule, not a clause in a standard."),
  powder_bed: ("ISO/ASTM 52911-1:2019 (design recommendations, powder removal) and Ceccanti et al., IOP Conf. Ser. " +
    "Mater. Sci. Eng. 1038 (2021) 012065: every closed cavity in a PBF-LB/M part needs powder exit holes. The " +
    "smallest hole PBF-LB/M prints reliably is 0.5 mm (physics/dfm_rules.py WALL_SOURCE[\"lpbf\"])."),
};

const norm = (v) => String(v || "").toLowerCase().trim().replace(/[\s_]+/g, "-");

// The process words the rest of IDRIS already uses (`design_flow._process_of` answers cnc, sheet, cast, lpbf, ...),
// plus the shop-floor synonyms a recipe may write.
export const MACHINED_PROCESSES = ["cnc", "cnc-3-axis", "3-axis", "3axis", "cnc-5-axis", "5-axis", "5axis",
  "milling", "mill", "turning", "lathe", "drilling", "drill", "sheet", "sheet-metal", "sheetmetal", "laser-cut",
  "waterjet"];
export const POWDER_BED_PROCESSES = ["lpbf", "slm", "dmls", "pbf-lb", "pbf-lbm", "pbf-lb-m", "metal-am"];
// Casting is judged with the machined parts (no core, no way in), but it is named separately so its reason is kept.
export const CAST_PROCESSES = ["cast", "casting"];
const MACHINED = new Set(MACHINED_PROCESSES);
const POWDER_BED = new Set(POWDER_BED_PROCESSES);

export function processFamily(process) {
  const p = norm(process);
  if (MACHINED.has(p)) return { family: "no_tool_access", process: p };
  if (POWDER_BED.has(p)) return { family: "powder_bed", process: p };
  if (CAST_PROCESSES.includes(p)) return { family: "no_tool_access", process: p, note: "casting without a core" };
  return { family: null, process: p };
}

const describe = (cavities) => cavities.slice(0, 3).map((c) => {
  const size = c.bounds ? [c.bounds[1][0] - c.bounds[0][0], c.bounds[1][1] - c.bounds[0][1], c.bounds[1][2] - c.bounds[0][2]] : null;
  return (size ? `${size.map((v) => Math.round(v * 10) / 10).join(" x ")} mm ` : "")
    + `cavity of about ${Math.round(c.volume_mm3)} mm3 at (${c.at[0]}, ${c.at[1]}, ${c.at[2]})`;
}).join("; ");

/**
 * -> [check] for the process given. `shape` is the built replicad shape; `opts.process` is the process word.
 * A check is `{id, check, status, unit, value, message, source, source_status, ...}` - the same envelope
 * `physics/dfm_rules.py` uses, so the solver's panel can show it beside the other rules.
 */
export function cavityChecks(shape, opts = {}) {
  const process = opts.process == null || opts.process === "" ? "cnc" : String(opts.process);
  const assumed = opts.assumed === true;      // the caller says so when the brief named no process
  const family = processFamily(process);
  const base = { id: "cavity", check: "closed internal cavity", unit: "count" };
  if (!family.family) {
    return [{ ...base, status: "not_checked",
      message: `no closed-cavity rule for process '${process}'; the cavity was not judged` }];
  }
  const mesh = shape.mesh({ tolerance: 0.08, angularTolerance: 0.25 });
  const data = { vertices: Array.from(mesh.vertices), triangles: Array.from(mesh.triangles) };
  const coarse = Number(opts.cell_mm) || 1;
  const found = closedCavities(data, { cell_mm: coarse });
  const label = assumed ? " (process assumed: the request named none, and a machined part is the default)" : "";

  if (!found.cavity_count) {
    return [{ ...base, status: "pass", value: 0,
      message: `every void is open to the outside at ${found.cell_mm} mm cells: no closed cavity${label}`,
      method: found.method, resolution_mm: found.resolution_mm, process }];
  }

  if (family.family === "no_tool_access") {
    return [{ ...base, status: "fail", value: found.cavity_count,
      message: `closed internal cavity cannot be machined: no tool access - ${found.cavity_count} enclosed `
        + `void(s) (${describe(found.cavities)})${label}`,
      source: CAVITY_SOURCE.no_tool_access, source_status: "guideline, source not verified",
      cavities: found.cavities, method: found.method, resolution_mm: found.resolution_mm, process,
      fit: "open the cavity from one face: a shell, or a pocket cut in from the top"}];
  }

  // Powder bed: a cavity is allowed when powder can leave it. A hole narrower than the coarse cell can hide from
  // the flood fill, so before calling it closed the grid is asked again at a cell well under the escape limit.
  const limit = Number(opts.powder_escape_min_mm) > 0 ? Number(opts.powder_escape_min_mm) : POWDER_ESCAPE_MIN_MM;
  const fine = Math.min(coarse, limit * 0.8);
  const again = fine < coarse * 0.999 ? closedCavities(data, { cell_mm: fine }) : found;
  if (!again.cavity_count) {
    return [{ ...base, status: "pass", value: 0,
      message: `the cavity reaches the outside through an opening at least ${fine} mm across, so the powder can `
        + `leave it${label}`,
      method: again.method, resolution_mm: again.resolution_mm, process }];
  }
  return [{ ...base, status: "fail", value: again.cavity_count,
    message: `closed cavity without powder escape hole - ${again.cavity_count} enclosed void(s) `
      + `(${describe(again.cavities)}); a PBF-LB/M part needs a hole of at least ${limit} mm from the cavity to the `
      + `outside${label}`,
    source: CAVITY_SOURCE.powder_bed, source_status: "guideline, source not verified",
    cavities: again.cavities, method: again.method, resolution_mm: again.resolution_mm, process,
    fit: `add a powder escape hole of at least ${limit} mm from the cavity to the outside`}];
}

/** -> {checks, ok, failed, process} for a build. Only the rules that need the solid live here. */
export function dfmChecks(shape, opts = {}) {
  const checks = cavityChecks(shape, opts);
  return { checks, ok: checks.every((c) => c.status !== "fail"), failed: checks.filter((c) => c.status === "fail"),
    process: processFamily(opts.process).process || "cnc" };
}
