"""Run one solver's benchmark gate and exit non-zero unless it validates.

    python3 -m fea_worker.bench thermal_stress

CI runs this inside the worker image, the only place CalculiX and gmsh exist, so a
benchmark is solved for real and its numbers land in the job log. The gate is forced
on even when the container was started with FEA_RUN_BENCHMARKS=0.
"""
from __future__ import annotations

import importlib
import json
import sys

from .config import Config


def main(argv=None):
    names = (argv if argv is not None else sys.argv[1:])
    if not names:
        print("usage: python3 -m fea_worker.bench <analysis> [<analysis> ...]", file=sys.stderr)
        return 2
    cfg = Config()
    cfg.run_benchmarks = True
    ok = True
    for name in names:
        mod = importlib.import_module("fea_worker.solvers." + name)
        result = mod.verify(cfg)
        print(json.dumps({name: result}, indent=1, default=str))
        ok = ok and bool(result.get("validated"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
