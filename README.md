# QDVC Logbook

A desktop app for keeping a **digital logbook of equipment maintenance and
other recurring tasks** — greasing a pump every two weeks, changing a filter on
the first of the month, backing up on Mondays — and recording each time you do
them, with free-form notes in Markdown. Built with Python 3 and GTK, with a
choice of two interfaces: a classic **GTK 3** UI (the default) with the
traditional title bar, menubar, toolbar, and status bar, and a modern
**GTK 4 / libadwaita** UI.

Your logbook lives as plain files on disk: a single `tasks.csv` describing the
tasks, plus one small Markdown file per recorded run holding that run's date and
your notes. Nothing is locked in a database, so the whole logbook stays
portable, greppable, and friendly to Git or Syncthing.

## What makes it different

Most recurring-task tools schedule the *next* occurrence from the *scheduled*
date. QDVC Logbook schedules from **when you actually did it**. If a task is set
to recur every two weeks and you do it four days early, the next due date is two
weeks from the day you did it — not two weeks from when it was "supposed" to
happen. This *rebasing* keeps the real-world interval honest and stops work
from bunching up. Calendar-anchored cadences (first of the month, last day of
the month, a specific weekday) behave the way you'd expect instead: they always
land on that calendar position, and doing one early just advances to the next
occurrence.

## What it does

- **Track recurring tasks** with three kinds of cadence:
  - *Interval* — every N days, weeks, or months (rebases from the last run).
  - *Day of the month* — the first day, the last day, or a specific day.
  - *Weekday* — every Monday, every Friday, and so on.
- **Record runs** — log each completion by picking the date from a calendar and
  jotting notes in Markdown. Recording a run early rebases interval cadences
  automatically, and the dialog tells you the new due date before you commit.
- **See what's due** — a filterable, colour-coded task list sorted by urgency
  (overdue, due today, due soon, scheduled), with per-category filters.
- **Calendar view & ICS export** — visualise recorded and upcoming runs on a
  month calendar (Ctrl+K), and export the projected schedule to an `.ics` file
  (Ctrl+E) to import into any calendar app.
- **Keep notes per run** — every recorded run has its own "My notes" Markdown
  file you can edit inside the app or open in your own text editor.
- **Keyboard shortcuts** — common actions have accelerators, listed under
  Help → Keyboard Shortcuts (Ctrl+?); the GTK 3 and GTK 4 shortcuts match.
- **Switch interface** — pick GTK 3 or GTK 4 / libadwaita from Preferences (or
  a command-line flag); the choice is remembered. In the GTK 3 interface you can
  also choose whether toolbar labels sit beside or below the icons.

## Requirements

- Python 3.10 or newer.
- [PyGObject](https://pygobject.readthedocs.io/) and **one** of:
  - GTK 3: `python3-gi gir1.2-gtk-3.0` (Debian/Ubuntu), or
  - GTK 4 + libadwaita: `gir1.2-gtk-4.0 gir1.2-adw-1`.
- [PyYAML](https://pyyaml.org/) (`python3-yaml` or `pip install pyyaml`).

On Debian/Ubuntu the GTK 3 interface needs only:

    sudo apt install python3-gi gir1.2-gtk-3.0 python3-yaml

For the GTK 4 / libadwaita interface, add:

    sudo apt install gir1.2-gtk-4.0 gir1.2-adw-1

## Running

From the project directory:

    python3 qdvc_logbook.py

Force a particular interface for one launch:

    python3 qdvc_logbook.py --gtk3
    python3 qdvc_logbook.py --gtk4

You can also pass a workspace folder to open it directly:

    python3 qdvc_logbook.py ~/logbooks/workshop

The first time you run it, use the folder button to choose (or create) a
workspace folder. The app remembers the last workspace and reopens it next time.

## The workspace and its files

A *workspace* is just a folder. When you open one, the app writes:

    tasks.csv                 the authoritative list of task definitions
    log/<task_id>/<date>.md   one Markdown file per recorded run
    .qdvc-logbook             a marker file identifying the folder

- **`tasks.csv`** has one row per task with a stable column order: the task id,
  title, cadence fields, start date, category, active flag, and a short
  description. It is safe to edit by hand or diff in Git.
- **Each run** is a Markdown file with a small YAML frontmatter block (the run
  date, an optional summary, and the due date computed at the time) followed by
  your free Markdown notes. Filenames are the run date (`2026-07-05.md`), with
  `-2`, `-3`, … appended if you log more than one run on the same day.
- Scheduling is always derived from the run history when the workspace is
  loaded, so editing the files externally and reloading just works. If you
  delete a task from `tasks.csv` but leave its `log/` folder, the app keeps it
  as an inactive task so history is never lost.

Application preferences (last workspace, window size, chosen interface, the
toolbar label placement, the "due soon" horizon) live separately in
`$XDG_CONFIG_HOME/qdvc-logbook/config.yml` (usually
`~/.config/qdvc-logbook/config.yml`) and never contain task data.

## Installing a desktop launcher

To get QDVC Logbook in your application menu, install a `.desktop` file. A
ready-made one, `qdvc-logbook.desktop`, is included; edit the `Exec` path to
point at where you keep the project, then:

    # adjust the path in Exec= first, then:
    cp qdvc-logbook.desktop ~/.local/share/applications/
    update-desktop-database ~/.local/share/applications 2>/dev/null || true

The file looks like this:

    [Desktop Entry]
    Type=Application
    Name=QDVC Logbook
    Comment=A digital logbook for equipment maintenance and recurring tasks
    Exec=python3 /path/to/qdvc-logbook/qdvc_logbook.py %f
    Icon=appointment-soon
    Terminal=false
    Categories=Utility;Office;
    StartupWMClass=qdvc-logbook

Two details matter. `Icon=appointment-soon` is a standard freedesktop themed
icon name, present on typical GNOME/MATE installs, so nothing extra needs
bundling. `StartupWMClass=qdvc-logbook` must match the program name the app sets
at startup, so your panel associates the running window with this launcher.

## Licence

See the repository for licensing details.
