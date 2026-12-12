"""Pytest configuration.

`tests/test_validation.py` is a standalone QA script, not a pytest module: it executes at import
time, hits live services, and calls `sys.exit()`. `tests/test_waitlist.py` belongs to the
Idris-company-web repo and imports `waitlist`, which this backend does not ship. Keep both out of
collection so `pytest` works; they still run directly with `python3 tests/<file>.py`.

`tests/test_chat.py` used to be in this list for the same reason. It is a real pytest module now
(its own fixtures start the mock provider and `main.py`), so it runs with the rest of the suite and
guards the chat again.
"""

import os
import tempfile


def pytest_configure(config):
    """P7 of 12 Dec 2026: a test that designs an assembly must not write its parts into the repo.

    `assembly_ext._store_part` keeps every finished part as `rounds_data/assembly_parts/<job>.jsonl`, and a test run
    used to leave those files in the checkout. The folder is gitignored now, and under pytest it is a temporary one.
    """
    os.environ.setdefault("IDRIS_ASSEMBLY_DIR", tempfile.mkdtemp(prefix="idris-assembly-"))


collect_ignore = [
    "tests/test_validation.py",
    "tests/test_waitlist.py",
    # the same shape: starts main.py, posts to /chat and exits with its own status
    "tests/test_design_features_e2e.py",
]
