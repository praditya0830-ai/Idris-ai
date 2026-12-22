"""All ACE solvers. Importing this package registers every solver in ace_core.registry.

To add a solver: create a module here that calls ace_core.register(SolverSpec(...)),
then import it below. See SOLVER_FRAMEWORK.md.
"""
from . import machine_elements  # noqa: F401
from . import structural        # noqa: F401
from . import structural3d      # noqa: F401
from . import analysis_housing  # noqa: F401
from . import gear_iso          # noqa: F401
from . import bolted          # noqa: F401
from . import power_loss      # noqa: F401
from . import nafems          # noqa: F401
from . import bearing_life    # noqa: F401
from . import mesh_convergence  # noqa: F401
from . import gear_pair_iso   # noqa: F401
from . import part_fea        # noqa: F401
from . import modal_part      # noqa: F401  (P2a: modal analysis of any part)
from . import buckling_beam   # noqa: F401  (P2b: eigen-buckling of a slender member)
from . import pipe_flow       # noqa: F401  (P2e: pipe flow, Darcy-Weisbach + Colebrook)
from . import dfm_part        # noqa: F401  (P3: DFM of any part from its mesh)
from . import thermal_lumped  # noqa: F401  (Batch 3: 1D wall + convection, labelled not-3D-FEA)
from . import tolerance_stack  # noqa: F401  (21 Dec 2026: 1D worst case + RSS stack-up)
from . import load_cases      # noqa: F401  (21 Dec 2026: IDRIS Loadbook, several load cases per part)
from . import laminate_clt    # noqa: F401  (22 Dec 2026: IDRIS Layup, classical lamination theory)
from . import vibration_response  # noqa: F401  (22 Dec 2026: IDRIS Resonance, harmonic + random response)
from . import fatigue_part    # noqa: F401  (22 Dec 2026: IDRIS Endure, stress-life fatigue from FEA stress)
from . import cnc_cost        # noqa: F401  (22 Dec 2026: IDRIS Costline, CNC time and cost estimate)
from . import footprint       # noqa: F401  (22 Dec 2026: IDRIS Footprint, CO2e from the engineer's factors)
from . import dfa_assembly    # noqa: F401  (22 Dec 2026: IDRIS Buildease, design for assembly)
from . import planetary_stage  # noqa: F401  (22 Dec 2026: IDRIS Geartrain, one planetary stage)
from . import glance          # noqa: F401  (22 Dec 2026: IDRIS Glance, instant voxel preview, screening only)

try:                                    # new in v0.33; a fault here must not take the other solvers down
    from . import shell_plate   # noqa: F401
    SHELL_IMPORT_ERROR = None
except Exception as _e:                 # pragma: no cover
    import traceback
    traceback.print_exc()
    SHELL_IMPORT_ERROR = f"{type(_e).__name__}: {_e}"
