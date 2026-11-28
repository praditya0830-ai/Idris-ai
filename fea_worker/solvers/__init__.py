"""Registration point for the analyses this worker implements.

`capabilities.solver_modules()` imports `<name>.py` from here; an analysis without
a module is reported as unavailable instead of failing at request time.
"""
