"""Model dataclasses (pure, no GTK).

``Task`` is a recurring task the user tracks; ``LogEntry`` is a single recorded
run of a task with the user's Markdown notes. Both know how to serialise
themselves but contain no UI code, so they can be shared across any front-end.

On disk (inside a workspace):

    tasks.csv                     one row per task (the authoritative task list)
    log/<task_id>/<date>-<n>.md   one Markdown+frontmatter file per log entry

The CSV is the source of truth for task definitions; the per-entry Markdown
files are the source of truth for run history and notes. The workspace layer
rebuilds task scheduling state from the entries on load.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import cadence


def _parse_date(value) -> date | None:
    """Parse an ISO ``YYYY-MM-DD`` string (or date) to a date, or None."""
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, TypeError):
        return None


@dataclass
class LogEntry:
    """A single recorded run of a task."""

    task_id: str
    entry_id: str          # file stem, e.g. "2026-07-12-1"
    run_date: date
    md_path: str
    summary: str = ""      # optional one-line summary (frontmatter)
    body: str = ""         # free Markdown notes (lazily loaded)

    def sort_key(self):
        return (self.run_date, self.entry_id)


@dataclass
class Task:
    """A recurring task the user tracks in the logbook."""

    task_id: str
    title: str
    cadence_spec: dict = field(default_factory=lambda: {
        "kind": "interval", "every": 1, "unit": "weeks"})
    start_date: date | None = None   # anchor before the first run
    category: str = ""
    active: bool = True
    notes: str = ""                  # a short standing description of the task

    # populated by the workspace from the log entries:
    entries: list = field(default_factory=list, repr=False)

    # --- derived scheduling ---------------------------------------------
    @property
    def last_run(self) -> date | None:
        if not self.entries:
            return None
        return max(e.run_date for e in self.entries)

    @property
    def run_count(self) -> int:
        return len(self.entries)

    def next_due(self, today: date | None = None) -> date | None:
        """The next date this task is due.

        Interval cadences are rebased from the most recent run (or the start
        date if never run) — this is the app's defining behaviour: running a
        task early moves the whole schedule forward from the actual run date.
        Anchored cadences advance to the next calendar occurrence after the
        reference.
        """
        if not self.active:
            return None
        reference = self.last_run or self.start_date or (today or date.today())
        return cadence.next_due(self.cadence_spec, reference)

    def status(self, today: date | None = None, soon_days: int = 14) -> str:
        return cadence.status_for(self.next_due(today), today, soon_days)

    def cadence_text(self) -> str:
        return cadence.describe(self.cadence_spec)

    # --- (de)serialisation to a CSV row ---------------------------------
    def to_row(self) -> dict:
        spec = cadence.normalise_spec(self.cadence_spec)
        return {
            "task_id": self.task_id,
            "title": self.title,
            "cadence_kind": spec["kind"],
            "cadence_every": spec.get("every", ""),
            "cadence_unit": spec.get("unit", ""),
            "cadence_day": spec.get("day", ""),
            "cadence_weekday": spec.get("weekday", ""),
            "start_date": self.start_date.isoformat() if self.start_date else "",
            "category": self.category,
            "active": "1" if self.active else "0",
            "notes": self.notes,
        }

    @classmethod
    def from_row(cls, row: dict) -> "Task":
        kind = (row.get("cadence_kind") or "interval").strip()
        spec: dict = {"kind": kind}
        if kind == "interval":
            spec["every"] = row.get("cadence_every") or 1
            spec["unit"] = row.get("cadence_unit") or "weeks"
        elif kind == "monthly_day":
            spec["day"] = row.get("cadence_day") or 1
        elif kind == "weekday":
            spec["weekday"] = row.get("cadence_weekday") or 0
        spec = cadence.normalise_spec(spec)

        active_raw = str(row.get("active", "1")).strip().lower()
        active = active_raw not in ("0", "false", "no", "")

        return cls(
            task_id=(row.get("task_id") or "").strip(),
            title=(row.get("title") or "").strip(),
            cadence_spec=spec,
            start_date=_parse_date(row.get("start_date")),
            category=(row.get("category") or "").strip(),
            active=active,
            notes=(row.get("notes") or "").strip(),
        )


# Column order for tasks.csv (kept stable so the file stays diff-friendly).
TASK_CSV_FIELDS = [
    "task_id", "title", "cadence_kind", "cadence_every", "cadence_unit",
    "cadence_day", "cadence_weekday", "start_date", "category", "active",
    "notes",
]
