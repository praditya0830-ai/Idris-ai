"""The activity feed of one design job (rule 9, Arya 1 Dec 2026: transparent like an engineer working).

One row per thing the job really did, numbered and timed from the start of the job:

    {"n": 7, "t": 41.2, "stage": "variants", "kind": "recipe_step",
     "title": "Sketch on XY", "detail": "...", "variant": 3}

`kind` says what the row is (search, read_doc, solver, recipe_step, build, check, thinking, note, error,
preview, heartbeat); `stage` says which of rule A's six stages it belongs to. A row is only written by the code
that did the work: nothing is written ahead of the work, and an empty thinking block writes nothing.

Why a separate module: the Studio polls `GET /design/job/<id>/events?after=<n>`, the job keeps the same rows in
`GET /design/job/<id>`, and a test can drive the feed without a server. The feed is thread-safe because the
previews of Bagian 3 are drawn by several threads at once.
"""
from __future__ import annotations

import os
import threading
import time

STAGES = ("read", "research", "calculate", "concept", "variants", "choose")
KINDS = ("search", "read_doc", "solver", "recipe_step", "build", "check", "thinking", "note", "error",
         "preview", "heartbeat")

HEARTBEAT_ENV = "IDRIS_FEED_HEARTBEAT_S"
DEFAULT_HEARTBEAT_S = 10.0        # "every 10 s at most" (rule 9)
MAX_ROWS = 4000                   # a long design keeps its recent history; numbers keep counting


def heartbeat_s() -> float:
    """IDRIS_FEED_HEARTBEAT_S, default 10 s; a typo falls back instead of stopping a job."""
    try:
        v = float(os.environ.get(HEARTBEAT_ENV, "") or DEFAULT_HEARTBEAT_S)
    except ValueError:
        return DEFAULT_HEARTBEAT_S
    return v if v > 0 else DEFAULT_HEARTBEAT_S


class Feed:
    """The ordered, numbered log of one job. `after(n)` is the only read the Studio needs."""

    def __init__(self, start: float | None = None, max_rows: int = MAX_ROWS):
        self._t0 = float(start if start is not None else time.time())
        self._lock = threading.RLock()
        self._rows: list = []
        self._n = 0
        self._stage = "read"
        self._step = "reading the brief"
        self.max_rows = max(1, int(max_rows))
        self.on_event = None            # optional: the job's legacy `events` sink
        self._stop = threading.Event()  # the engineer pressed Stop: finish the unit of work, then stop

    def stop(self) -> None:
        """Ask the job to stop at the next safe point (between previews, between stages)."""
        self._stop.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    # -- what the job is doing, for a heartbeat row
    @property
    def stage(self) -> str:
        return self._stage

    @stage.setter
    def stage(self, value: str) -> None:
        self._stage = str(value or "read")

    def step(self, text: str) -> None:
        """Name the step a heartbeat reports; called where the work moves on."""
        self._step = str(text or "")[:160]

    def add(self, stage: str, kind: str, title: str, detail: str = "", variant=None, **extra) -> dict:
        """Append one row and return it. `n` is never reused, even after old rows are trimmed."""
        with self._lock:
            self._n += 1
            row = {"n": self._n, "t": round(time.time() - self._t0, 2),
                   "stage": str(stage or self._stage), "kind": str(kind or "note"),
                   "title": str(title or "")[:200], "detail": str(detail or "")[:4000],
                   "variant": variant if isinstance(variant, int) else None}
            row.update({k: v for k, v in extra.items() if v is not None})
            self._rows.append(row)
            if len(self._rows) > self.max_rows:
                self._rows = self._rows[-self.max_rows:]
        if self.on_event:
            try:
                self.on_event(row)
            except Exception:                     # a listener must never break the design
                pass
        return row

    # -- reads
    def after(self, n: int = 0) -> list:
        """Rows with `n` greater than the given number, oldest first."""
        try:
            after = int(n or 0)
        except (TypeError, ValueError):
            after = 0
        with self._lock:
            return [dict(r) for r in self._rows if r["n"] > after]

    def last(self) -> dict | None:
        with self._lock:
            return dict(self._rows[-1]) if self._rows else None

    def next_after(self) -> int:
        """The number the Studio sends back as `after` to get only new rows."""
        with self._lock:
            return self._n

    def elapsed_s(self) -> float:
        return round(time.time() - self._t0, 2)

    def heartbeat(self) -> dict:
        """One 'still alive' row: the step it is on, and how long the job has run."""
        return self.add(self._stage, "heartbeat", f"Working: {self._step}", "", elapsed_s=self.elapsed_s())

    def __len__(self) -> int:
        with self._lock:
            return len(self._rows)


class Heartbeat(threading.Thread):
    """Writes a heartbeat row at most every `interval` seconds while the job runs.

    It is not a promise of progress: the row says which step the job is on and how long it has been running.
    A dead or finished job stops it (`stop()`), and nothing is written after that.
    """

    def __init__(self, feed: Feed, interval: float | None = None, stop_event: threading.Event | None = None):
        super().__init__(daemon=True, name="idris-design-heartbeat")
        self.feed = feed
        self.interval = float(interval if interval is not None else heartbeat_s())
        self._stop = stop_event or threading.Event()

    def run(self) -> None:
        while not self._stop.wait(max(0.01, self.interval)):
            try:
                self.feed.heartbeat()
            except Exception:
                return

    def stop(self) -> None:
        self._stop.set()


class Stopped(Exception):
    """Raised at a safe point when the engineer pressed Stop; the work already done is kept."""


def start_heartbeat(feed: Feed, interval: float | None = None) -> Heartbeat:
    """Start a heartbeat; a zero or negative interval turns it off (a test that wants no threads)."""
    hb = Heartbeat(feed, interval)
    if hb.interval > 0:
        hb.start()
    return hb
