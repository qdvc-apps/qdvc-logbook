"""Cadence scheduling (pure, no GTK).

A *cadence* describes how often a task recurs and how its next due date is
computed. This module is deliberately free of any UI or storage concern: it
takes a cadence spec plus a task's run history and returns dates. That makes the
scheduling rules — the trickiest part of the app — unit-testable in isolation.

## Cadence kinds

Two families of cadence are supported:

* **Interval** cadences recur a fixed span after the *reference date*: every N
  days, weeks, or months. The reference date is normally the last completion,
  which is what gives the app its defining behaviour — running a task early
  rebases the schedule from the actual run date rather than from the date it was
  originally "supposed" to happen (see :func:`next_due`).

* **Anchored** cadences recur on a fixed calendar position independent of when
  the task was actually run: the *first day of the month*, the *last day of the
  month*, or a *specific weekday* (e.g. every Monday). Running one of these
  early still advances to the next calendar occurrence after the run, but the
  occurrence itself is not rebased — the "first of the month" is always the
  first of the month.

The spec is a small dict so it serialises cleanly to YAML:

    {"kind": "interval", "every": 2, "unit": "weeks"}
    {"kind": "interval", "every": 3, "unit": "months"}
    {"kind": "monthly_day", "day": 1}          # first day of month
    {"kind": "monthly_day", "day": -1}         # last day of month
    {"kind": "weekday", "weekday": 0}          # every Monday (Mon=0 .. Sun=6)

`next_due(spec, reference)` returns the next due date strictly *after*
`reference` for anchored cadences, and `reference + interval` for interval
cadences. `describe(spec)` renders a human string. All dates are
``datetime.date``.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

INTERVAL_UNITS = ("days", "weeks", "months")

WEEKDAY_NAMES = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday",
]


# --- validation / normalisation -----------------------------------------

def normalise_spec(spec: dict | None) -> dict:
    """Return a validated, canonical copy of *spec*.

    Unknown or malformed specs fall back to a sensible default (every 1 week),
    so a hand-edited or corrupt tasks file can never crash the scheduler.
    """
    spec = dict(spec or {})
    kind = spec.get("kind")

    if kind == "interval":
        unit = str(spec.get("unit", "weeks")).lower()
        if unit not in INTERVAL_UNITS:
            unit = "weeks"
        try:
            every = max(1, int(spec.get("every", 1)))
        except (TypeError, ValueError):
            every = 1
        return {"kind": "interval", "every": every, "unit": unit}

    if kind == "monthly_day":
        try:
            day = int(spec.get("day", 1))
        except (TypeError, ValueError):
            day = 1
        # Allow 1..28 (safe in every month) and -1 (last day of month).
        if day == -1:
            pass
        else:
            day = min(max(day, 1), 28)
        return {"kind": "monthly_day", "day": day}

    if kind == "weekday":
        try:
            wd = int(spec.get("weekday", 0))
        except (TypeError, ValueError):
            wd = 0
        wd = min(max(wd, 0), 6)
        return {"kind": "weekday", "weekday": wd}

    # Unknown / missing → default.
    return {"kind": "interval", "every": 1, "unit": "weeks"}


# --- date arithmetic -----------------------------------------------------

def _add_months(d: date, months: int) -> date:
    """Add *months* calendar months to *d*, clamping the day to month length."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def _monthly_day_on(year: int, month: int, day: int) -> date:
    """Return the target date for a monthly_day cadence in a given month."""
    last_day = calendar.monthrange(year, month)[1]
    if day == -1:
        return date(year, month, last_day)
    return date(year, month, min(day, last_day))


def next_due(spec: dict, reference: date) -> date:
    """Return the next due date given *spec* and a *reference* date.

    For interval cadences the reference is the anchor the interval is added to
    (normally the last completion date, or the task's start date if it has never
    been run). For anchored cadences the result is the first calendar occurrence
    strictly after *reference*.
    """
    spec = normalise_spec(spec)
    kind = spec["kind"]

    if kind == "interval":
        every = spec["every"]
        unit = spec["unit"]
        if unit == "days":
            return reference + timedelta(days=every)
        if unit == "weeks":
            return reference + timedelta(weeks=every)
        return _add_months(reference, every)

    if kind == "monthly_day":
        day = spec["day"]
        # candidate in the reference's own month
        candidate = _monthly_day_on(reference.year, reference.month, day)
        if candidate > reference:
            return candidate
        # otherwise the same day next month
        nxt = _add_months(date(reference.year, reference.month, 1), 1)
        return _monthly_day_on(nxt.year, nxt.month, day)

    if kind == "weekday":
        wd = spec["weekday"]
        delta = (wd - reference.weekday()) % 7
        delta = delta or 7  # strictly after reference
        return reference + timedelta(days=delta)

    # Shouldn't happen after normalisation.
    return reference + timedelta(weeks=1)


def describe(spec: dict) -> str:
    """Return a short human description of *spec*."""
    spec = normalise_spec(spec)
    kind = spec["kind"]

    if kind == "interval":
        every, unit = spec["every"], spec["unit"]
        singular = {"days": "day", "weeks": "week", "months": "month"}[unit]
        if every == 1:
            return f"Every {singular}"
        return f"Every {every} {unit}"

    if kind == "monthly_day":
        day = spec["day"]
        if day == -1:
            return "Last day of the month"
        if day == 1:
            return "First day of the month"
        return f"Day {day} of the month"

    if kind == "weekday":
        return f"Every {WEEKDAY_NAMES[spec['weekday']]}"

    return "Every week"


# --- status helpers ------------------------------------------------------

def status_for(due: date | None, today: date | None = None,
               soon_days: int = 14) -> str:
    """Classify a due date relative to *today*.

    Returns one of ``"overdue"``, ``"due"``, ``"soon"``, ``"ok"``, or
    ``"none"`` (no due date). ``"due"`` means due today.
    """
    if due is None:
        return "none"
    today = today or date.today()
    if due < today:
        return "overdue"
    if due == today:
        return "due"
    if (due - today).days <= soon_days:
        return "soon"
    return "ok"
