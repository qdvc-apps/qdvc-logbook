"""Toolkit-independent helpers shared by both front-ends (pure, no GTK).

Logic that is identical whether the view is GTK3 or GTK4 lives here once and
both windows call it: formatting due dates and status, sorting task lists, and
the small option tables used to build cadence pickers. Keeping it out of the
view modules also lets it be unit-tested without a display.
"""

from __future__ import annotations

from datetime import date

from .cadence import WEEKDAY_NAMES

# Interval-unit options offered in the cadence picker.
UNIT_OPTIONS = [("weeks", "week(s)"), ("days", "day(s)"), ("months", "month(s)")]

# The cadence "kind" choices offered in the picker, in display order.
KIND_OPTIONS = [
    ("interval", "Every N days / weeks / months"),
    ("monthly_day", "A particular day of the month"),
    ("weekday", "A particular weekday"),
]

# Monthly-day choices: value 1 (first), -1 (last), plus 28 safe numbered days.
def monthly_day_options():
    opts = [(1, "First day"), (-1, "Last day")]
    for d in range(2, 29):
        opts.append((d, f"Day {d}"))
    return opts


def weekday_options():
    return [(i, name) for i, name in enumerate(WEEKDAY_NAMES)]


STATUS_LABELS = {
    "overdue": "Overdue",
    "due": "Due today",
    "soon": "Due soon",
    "ok": "Scheduled",
    "none": "Inactive",
}

# A rough freedesktop-ish colour hint per status; the view decides how to use it.
STATUS_HINTS = {
    "overdue": "error",
    "due": "warning",
    "soon": "accent",
    "ok": "normal",
    "none": "dim",
}

STATUS_ORDER = {"overdue": 0, "due": 1, "soon": 2, "ok": 3, "none": 4}

# Toolbar button text placement (stored in config as one of these strings).
TOOLBAR_TEXT_BESIDE = "beside"   # icon with the label to its right (BOTH_HORIZ)
TOOLBAR_TEXT_BELOW = "below"     # icon with the label underneath (BOTH)
TOOLBAR_STYLES = (TOOLBAR_TEXT_BESIDE, TOOLBAR_TEXT_BELOW)

# Canonical keyboard shortcuts, shared so the GTK3 menus and the GTK4 shortcuts
# window stay consistent. Each entry is (accelerator-string, description). The
# accelerator strings use the display form; each front-end binds the matching
# key/modifier for its toolkit.
SHORTCUTS = [
    ("Ctrl+O", "Open workspace"),
    ("Ctrl+R", "Reload workspace from disk"),
    ("Ctrl+N", "Add task"),
    ("Ctrl+Enter", "Record run of the selected task"),
    ("F2", "Edit the selected task"),
    ("Delete", "Delete the selected task"),
    ("Ctrl+K", "Open the calendar view"),
    ("Ctrl+E", "Export schedule to ICS"),
    ("F5", "Refresh the view"),
    ("F9", "Show or hide the filters pane"),
    ("F10", "Show or hide the detail pane"),
    ("Ctrl+comma", "Preferences"),
    ("Ctrl+?", "Keyboard shortcuts"),
    ("Ctrl+Q", "Quit"),
]



def format_due(due: date | None, today: date | None = None) -> str:
    """Human-friendly due-date string, e.g. 'in 3 days (2026-07-15)'."""
    if due is None:
        return "\u2014"
    today = today or date.today()
    delta = (due - today).days
    iso = due.isoformat()
    if delta == 0:
        return f"today ({iso})"
    if delta == 1:
        return f"tomorrow ({iso})"
    if delta == -1:
        return f"yesterday ({iso})"
    if delta > 0:
        return f"in {delta} days ({iso})"
    return f"{-delta} days ago ({iso})"


def sort_tasks_by_due(tasks, today: date | None = None,
                      soon_days: int = 14) -> list:
    """Return tasks ordered by urgency then due date then title."""
    today = today or date.today()

    def key(t):
        st = t.status(today, soon_days)
        due = t.next_due(today)
        due_ord = due.toordinal() if due else 10 ** 9
        return (STATUS_ORDER.get(st, 9), due_ord, t.title.lower())

    return sorted(tasks, key=key)
