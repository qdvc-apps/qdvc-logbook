# QDVC Logbook — Maintenance & Architecture Manual

This document is for a developer (human or AI) who needs to understand, extend,
or debug the codebase. It describes the design philosophy, module layout, data
formats, control flow, and the non-obvious decisions worth knowing before you
touch anything.

---

## 1. Design philosophy

**Files are the database.** There is no SQLite, no ORM. A "workspace" is a
directory of plain-text files, and the application is a viewer/editor over
them. Consequences:

- Everything is portable, diffable, and Git/Syncthing friendly.
- The task *definitions* (`tasks.csv`) are kept separate from the *history*
  (one Markdown file per recorded run). The CSV says what should happen; the
  Markdown files record what did happen.
- Any external change to the files is recoverable by reloading — scheduling is
  always recomputed from the run history on load, never cached authoritatively.

**Separation of concerns.** The top-level `qdvc/` package is **pure**,
toolkit-independent logic with no GTK imports (`workspace.py`, `models.py`,
`cadence.py`, `markdown_io.py`, `naming.py`, `config.py`, `platform_utils.py`,
`ui_prefs.py`). **All GTK 3 code lives in `qdvc/gtk3/`** (every module prefixed
`gtk3_`) and **all GTK 4 / libadwaita code in `qdvc/gtk4/`** (prefixed `gtk4_`).
The dependency graph only ever points inward: front-ends import the core; the
core imports neither front-end; and the two front-ends never import each other.
This is what lets the model and the scheduling engine be unit-tested with no
display.

**The scheduler is the heart, so it is pure.** The trickiest behaviour — when a
task is next due, and the rebasing of interval cadences from the actual run date
— lives entirely in `cadence.py` and `models.py` as plain date arithmetic. It
never touches GTK or the filesystem, so it can be tested exhaustively in
isolation.

---

## 2. Runtime requirements

- Python 3.10+ (uses `X | Y` type unions and modern typing).
- PyGObject plus GTK 3 *or* GTK 4 + libadwaita (only the selected backend is
  imported).
- PyYAML for the config file and Markdown frontmatter.

See `README.md` for the exact distro packages.

---

## 3. Module layout

    qdvc_logbook.py            thin launcher: pick a backend, hand off
    qdvc/
      __init__.py              version + APP_ID + APP_NAME + ICON_NAME + PRG_NAME
      config.py                YAML app config at an XDG location
      cadence.py               PURE scheduling engine (see §6)
      models.py                Task and LogEntry dataclasses
      naming.py                slug / unique-id helpers
      markdown_io.py           YAML-frontmatter + Markdown read/write
      workspace.py             the folder-as-database model (see §5)
      project.py               PURE occurrence projection (calendar & ICS)
      ics.py                   PURE iCalendar (ICS) export
      platform_utils.py        open files/folders in the OS
      ui_prefs.py              PURE view helpers shared by both front-ends
      gtk3/                    GTK 3 front-end (gtk3_*)
      gtk4/                    GTK 4 / libadwaita front-end (gtk4_*)

Everything above `gtk3/` and `gtk4/` is import-safe without a display.

---

## 4. The launcher and backend selection

`qdvc_logbook.py` is deliberately tiny. `_select_backend(argv)` chooses a
backend by priority: an explicit `--gtk3`/`--gtk4` flag wins; otherwise the
`ui_backend` key from the config; otherwise the `"gtk3"` default. The chosen
backend is imported **only after** the decision, so a machine without GTK 4
never imports it. If importing the GTK 4 app fails at runtime, `main()` prints a
short notice and falls back to GTK 3 rather than failing to launch.

Because the toolkit is chosen before any GTK import, changing the interface in
Preferences cannot take effect mid-session; it is written to the config and
applies on the next launch. Both front-ends make this explicit in their
Preferences UI ("needs restart" / "Takes effect on next launch").

---

## 5. The workspace (`workspace.py`)

`Workspace(root)` wraps a folder. Key paths:

    tasks.csv                 TASKS_FILENAME  — task definitions
    log/<task_id>/<id>.md     LOG_DIRNAME     — one file per recorded run
    .qdvc-logbook             MARKER_FILENAME — identifies the folder

`looks_like_workspace()` treats a folder as a workspace if it has the marker or
a `tasks.csv`. `initialise()` creates the marker, the `log/` directory, and an
empty CSV for a fresh folder. `load()` reads the CSV into `Task` objects
(`_read_tasks_csv`), then walks `log/` (`_scan_log`) attaching a sorted
`LogEntry` list to each task.

Notable behaviours:

- **Orphan history is preserved.** If `_scan_log` finds a `log/<task_id>/`
  directory with no matching row in the CSV, it synthesises a minimal inactive
  `Task` so the runs stay visible instead of vanishing.
- **Entry dates are robust.** `_entry_date` prefers the `run_date` (or `date`)
  key in the frontmatter, then falls back to the leading `YYYY-MM-DD` of the
  filename, so hand-created files still slot in.
- **Writes are atomic.** `tasks.csv` and every Markdown file are written to a
  `.tmp` sibling and `os.replace`d into place, so a crash mid-write can't
  corrupt the file.
- **`record_run`** creates `log/<task_id>/<entry_id>.md`, where `entry_id` is
  the ISO run date with `-2`, `-3`, … appended for a second run on the same day.
  The frontmatter stores the run date, an optional summary, and the *next-due
  date computed from that run date* — informational only, since the live
  schedule is always recomputed on load.
- **`delete_task(remove_history=False)`** removes the CSV row but keeps the
  `log/` directory by default; pass `remove_history=True` to delete the runs too.

`tasks.csv` has a fixed column order (`TASK_CSV_FIELDS` in `models.py`) so the
file stays diff-friendly across writes.

---

## 6. The cadence engine (`cadence.py`) — read this before editing scheduling

A *cadence spec* is a small dict so it serialises cleanly to CSV/YAML. Two
families:

**Interval** — `{"kind": "interval", "every": N, "unit": "days"|"weeks"|
"months"}`. `next_due(spec, reference)` returns `reference + interval`. The
reference is normally the last completion, which is what produces the app's
defining behaviour: *running a task early rebases the whole schedule from the
actual run date.* Month arithmetic (`_add_months`) clamps the day to the target
month's length, so "every month" from Jan 31 lands on Feb 28.

**Anchored** — `{"kind": "monthly_day", "day": D}` (with `day = 1` for the
first, `day = -1` for the last day of the month, or `2..28` for a fixed
numbered day) and `{"kind": "weekday", "weekday": W}` (Mon=0 … Sun=6). For these,
`next_due` returns the first calendar occurrence **strictly after** the
reference. Running one early does not move the occurrence — the first of the
month is always the first of the month.

`normalise_spec()` validates and canonicalises any spec, falling back to "every
1 week" for anything unrecognised, so a corrupt or hand-edited file can never
crash the scheduler. `describe()` renders the human string ("Every 2 weeks",
"Last day of the month", "Every Monday"). `status_for(due, today, soon_days)`
classifies a due date as `overdue` / `due` (today) / `soon` (within the horizon)
/ `ok` / `none`.

`Task.next_due()` in `models.py` ties it together: for an active task it uses
`last_run or start_date or today` as the reference and delegates to
`cadence.next_due`. Because `last_run` is derived from the entries scanned off
disk, the schedule reflects reality after every recorded run and every reload.

---

## 7. Models (`models.py`)

`Task` is a dataclass carrying the definition (`task_id`, `title`,
`cadence_spec`, `start_date`, `category`, `active`, `notes`) plus the
`entries` list populated by the workspace. Its derived properties (`last_run`,
`run_count`, `next_due`, `status`, `cadence_text`) contain no I/O.
`to_row()` / `from_row()` map to and from a CSV row, flattening the cadence
spec into discrete columns and back. `LogEntry` is a lightweight record of one
run: `task_id`, `entry_id` (file stem), `run_date`, `md_path`, `summary`, and a
lazily-loaded `body`.

---

## 8. Shared view helpers (`ui_prefs.py`)

Logic identical across both front-ends lives here once: the option tables that
build the cadence pickers (`KIND_OPTIONS`, `UNIT_OPTIONS`,
`monthly_day_options()`, `weekday_options()`), the status labels and ordering,
`format_due()` ("in 3 days (2026-07-15)"), and `sort_tasks_by_due()` (urgency,
then due date, then title). It also holds the canonical `SHORTCUTS` table (so
the GTK 3 menu accelerators and the GTK 4 shortcuts window stay in sync) and the
`TOOLBAR_TEXT_BESIDE` / `TOOLBAR_TEXT_BELOW` constants for the GTK 3 toolbar
label placement. Keeping it out of the view modules means it, too, is testable
without a display.

---

## 8a. Projection & ICS export (`project.py`, `ics.py`)

Both the calendar view and the ICS exporter need the same input: the dates a
task was run or will fall due over a window. `project.py` computes it.
`project_task(task, start, end)` returns `Occurrence`s of two kinds —
`"history"` (from the task's log entries) and `"projected"` (future due dates,
generated by repeatedly applying the cadence from the live next-due date, which
already reflects any early-run rebasing). Projection is capped by both the
window end and a per-task maximum so a daily task can't produce an unbounded
list. `project_all()` runs every task and sorts by date; `occurrences_by_day()`
and the `month_bounds()` / `add_month()` helpers support the month calendar.

`ics.py` turns a list of occurrences into a minimal RFC 5545 VCALENDAR: one
all-day VEVENT per occurrence, history summarised as "✓ &lt;title&gt;" and
projected ones as "&lt;title&gt; (due)", with content-line folding and text
escaping. Both modules are pure and unit-testable without a display.

---

## 9. Control flow (both front-ends)

1. The launcher builds the application object (`Gtk.Application` /
   `Adw.Application`), which loads the `Config`.
2. On activate, the window is built and `open_last_workspace_if_any()` reopens
   the last workspace from the config.
3. Opening a workspace calls `Workspace.initialise()` + `load()`, then
   `_populate_filters()` (left pane counts) and `_refresh_tasks()` (middle
   list, sorted by `sort_tasks_by_due`).
4. Selecting a task shows its detail, run history, and lets you record a run;
   selecting a run loads that run's Markdown into the "My notes" editor.
5. Every mutation (add/edit/toggle/delete task, record run, save notes) writes
   through the `Workspace` immediately, then refreshes the affected panes.
6. The calendar view (Ctrl+K) and ICS export (Ctrl+E) read through
   `project.py`; neither mutates the workspace.

The two windows are independent implementations of this same flow;
§ `MAINTENANCE_GTK3_GTK4.md` compares them element by element.

---

## 10. Testing without a display

Because the core is pure, the scheduler and workspace can be driven directly:

    from qdvc.workspace import Workspace
    from qdvc.cadence import next_due
    # build a temp workspace, add_task(), record_run() early, reload, assert
    # that next_due rebased from the run date.

The front-ends can be smoke-tested headlessly under `xvfb-run` by constructing
the window, calling `open_path()` on a temp workspace, and asserting the list
stores are populated and `next_due` flows through. Keep the pure tests as the
first line of defence for any scheduling change — they are fast and deterministic.

---

## 11. Extending

- **A new cadence kind:** add its branch to `normalise_spec`, `next_due`, and
  `describe` in `cadence.py`; add its option table to `ui_prefs.py`; and add a
  row/section to each `*_cadence_picker`. Nothing else needs to change.
- **A new task field:** add it to the `Task` dataclass, to `to_row`/`from_row`,
  and to `TASK_CSV_FIELDS` (append to keep the column order stable), then wire
  it into both task dialogs.
- **A new keyboard shortcut:** add the `(accelerator, description)` row to
  `ui_prefs.SHORTCUTS`, bind it on the matching GTK 3 menu item
  (`_accel(...)`) and in the GTK 4 `ACCELS` dict against a `win.*` action. The
  shortcuts window/dialog picks up the description automatically.
- **A new application preference:** add a default to `config.DEFAULTS` and a
  normalising accessor on `Config` (mirror `toolbar_style`), then surface it in
  both Preferences views.
- **A new front-end:** implement a sibling package against the pure core and
  `ui_prefs.py`; add a branch to the launcher's `_select_backend` and a
  Preferences option. The core stays untouched.
