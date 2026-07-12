# MAINTENANCE_GTK3_GTK4.md

An element-by-element comparison of how **QDVC Logbook**'s user interface is
built in **GTK 3** (the `qdvc/gtk3/` package) versus **GTK 4 / libadwaita** (the
`qdvc/gtk4/` package), and *why* each GTK 4 choice was made. Both UIs sit on the
same GTK-free core (`qdvc/workspace.py`, `models.py`, `cadence.py`,
`markdown_io.py`, `naming.py`, `config.py`, `platform_utils.py`, and the shared
`ui_prefs.py`); only the view layer differs. Neither front-end imports the other.

It doubles as a worked example for porting a three-pane GTK 3 / PyGObject app to
a parallel GTK 4 / libadwaita UI. Where a decision follows the GNOME Human
Interface Guidelines (HIG), that is called out.

> Scope note: this document is about the *view* layer. The model, scheduling,
> YAML/CSV handling, naming rules, and settings are unchanged and shared;
> neither UI reimplements them.

## Contents

- Choosing the backend (dispatcher & config)
- Application object & entry point
- Actions, accelerators & the command layer
- Window shell & the three-pane layout
- The filter sidebar
- The task list: TreeView/ListStore vs ListView + factories
- The detail pane, history list & "My notes"
- The cadence picker
- Date input: pickers
- Dialogs & the death of run()
- Calendar view & ICS export
- Keyboard shortcuts
- Preferences
- Destructive confirmation & About
- Data-binding cheat-sheet

---

## Choosing the backend (dispatcher & config)

Identical for both: `qdvc_logbook.py` selects a backend *before* importing GTK
(CLI flag → `config.ui_backend` → `"gtk3"` default) and imports only the chosen
one. Neither front-end can therefore assume the other's libraries are present.
Switching backends in Preferences writes the config and applies on next launch,
because the toolkit is fixed at import time.

## Application object & entry point

| | GTK 3 (`gtk3_app.py`) | GTK 4 (`gtk4_app.py`) |
|---|---|---|
| Base class | `Gtk.Application` | `Adw.Application` (initialises libadwaita styling) |
| Window built in | `do_activate` | `do_activate` |
| Icon | `Gtk.Window.set_default_icon_name("appointment-soon")` in `do_startup` | window `set_icon_name`; `Adw.AboutWindow` gets `application_icon` |
| Accelerators | a `Gtk.AccelGroup` on the window; each menu item calls `add_accelerator`, so the shortcut shows beside its label | installed in `do_startup` from an `ACCELS` dict, keyed by `win.*` action |
| WM class | `GLib.set_prgname("qdvc-logbook")` | same — both must match the `.desktop` `StartupWMClass` |

Both use `Gio.ApplicationFlags.HANDLES_OPEN` and implement `do_open` to open a
workspace path passed on the command line.

## Actions, accelerators & the command layer

The two toolkits take opposite houses here, on purpose. **GTK 3 uses the classic
GNOME 2-era command surface**: a `Gtk.MenuBar` with File / Edit / Task / View /
Help menus built from `Gtk.MenuItem`s (via a small `_menu_item` helper that
wraps `Gtk.ImageMenuItem` with `set_always_show_image`, the idiomatic way to get
themed icons in menus and what the sibling QDVC apps use; a hand-rolled `Box`
inside a plain `MenuItem` was rejected because it adds stray left-hand padding),
a `Gtk.Toolbar` of `Gtk.ToolButton`s whose label placement (beside vs below the
icon) follows the `toolbar_style` preference, and a `Gtk.AccelGroup` on the
window so Ctrl+O/N/R/K/E, F2, Delete, F5, F9/F10, Ctrl+comma, Ctrl+?, and Ctrl+Q
appear next to their menu items. Menu items and tool buttons connect straight to
handler methods, and `_update_actions_sensitivity()` enables or greys them as a
workspace and a task become selected.

**GTK 4 follows the modern HIG command pattern** instead: the window installs
`Gio.SimpleAction`s (`win.open-workspace`, `win.add-task`, `win.record-run`,
`win.edit-task`, `win.delete-task`, `win.calendar`, `win.export-ics`,
`win.reload`, `win.refresh-view`, `win.preferences`, `win.shortcuts`,
`win.quit`) via `_install_actions`, header buttons use `set_action_name`, the
primary menu is a sectioned `Gio.Menu`, and the application binds the same
accelerators (from the `ACCELS` dict) to those action names. One action then
drives a button, a menu item, and a shortcut together.

## Window shell & the three-pane layout

| Concern | GTK 3 | GTK 4 / libadwaita |
|---|---|---|
| Window | `Gtk.ApplicationWindow` with the **server-side title bar** (no `Gtk.HeaderBar`); `set_position(CENTER)` | `Adw.ApplicationWindow` + `Adw.ToolbarView` + `Adw.HeaderBar` (client-side) |
| Top chrome | a vertical `Gtk.Box`: `Gtk.MenuBar` → `Gtk.Toolbar` → work area → `Gtk.Statusbar` | `Adw.HeaderBar` with title-bar buttons + a primary menu button |
| Overall split | `Gtk.Paned` (filters) → nested `Gtk.Paned` (list \| detail) | `Adw.OverlaySplitView` (sidebar = filters) whose content is a `Gtk.Paned` (list \| detail) |
| Empty state | a `Gtk.InfoBar` shown until a workspace opens | an `Adw.Banner` revealed until a workspace opens |
| Feedback | a `Gtk.Statusbar` at the foot (`_set_status`) reports opens, saves, records | transient states shown inline; no persistent status bar |
| Adding children | `container.add(child)` / `pack_start` | `set_child` / `append`; `Adw.ToolbarView.add_top_bar` for headers |

The GTK 3 window is intentionally the traditional desktop shape — title bar,
menubar, toolbar, statusbar — matching the sibling QDVC apps. The GTK 4 sidebar,
by contrast, is a first-class `Adw.OverlaySplitView` region (collapsible,
HIG-friendly) rather than the first pane of a `Gtk.Paned`, and window controls
live in the client-side header bar.

## The filter sidebar

GTK 3 uses a `Gtk.TreeView` backed by a two-column `Gtk.ListStore`
(`filter_id`, `label`) with headers hidden. GTK 4 uses a `Gtk.ListView` with a
`Gtk.SingleSelection` over a `Gio.ListStore` of boxed `TaskRow` objects, styled
with the `.navigation-sidebar` CSS class, and a `Gtk.SignalListItemFactory`
that binds each row's `label` onto a `Gtk.Label`. In both, selecting a filter
sets `current_filter` and calls `_refresh_tasks()`.

## The task list: TreeView/ListStore vs ListView + factories

This is the biggest structural difference.

**GTK 3** — a `Gtk.TreeView` over a `Gtk.ListStore` with columns for
`task_id`, title, cadence, last run, next due, status, and a hidden foreground
colour. `Gtk.TreeViewColumn`s use `Gtk.CellRendererText`, with the status colour
bound through the `foreground` attribute so overdue rows render red, due-soon
blue, and so on. Right-click is handled in `button-press-event`, popping a
`Gtk.Menu` at the pointer.

**GTK 4** — a `Gtk.ListView` with a `Gtk.SingleSelection` over a
`Gio.ListStore` of `TaskRow` GObjects. A `Gtk.SignalListItemFactory` builds each
row (`setup`) as a two-line box — a `.heading` title over a `.dim-label`
subtitle carrying "cadence · status · due" — and fills it (`bind`) from the
item. Row activation is the `activate` signal. There is no cell-renderer colour
attribute; status is conveyed through the subtitle text and CSS classes rather
than a raw foreground colour, per the HIG.

The list content itself (which tasks, in what order) comes from the shared
`sort_tasks_by_due()` in `ui_prefs.py`, so both lists always agree.

## The detail pane, history list & "My notes"

Both build a vertical box holding: a bold title, a metadata block (cadence,
status, next due, run count, category, description), an action row (Record run /
Edit / (de)activate / delete), a run-history list, and a "My notes" Markdown
editor with Save and "Open in editor" buttons.

- History list: GTK 3 uses a small `Gtk.TreeView`/`ListStore`; GTK 4 reuses the
  same factory pattern as the sidebar over a `Gio.ListStore`.
- Notes editor: both use a `Gtk.TextView` with a lightweight
  `MarkdownHighlighter` (`gtk3_md_highlight.py` / `gtk4_md_highlight.py`) that
  tags headings, emphasis, code, bullets, and quotes. The GTK 3 highlighter
  sets explicit colours; the GTK 4 one leans on weight/style so it adapts to
  light/dark themes. Editing enables Save; saving writes through
  `Workspace.save_entry_notes`.

## The cadence picker

Same job, different idioms. GTK 3 (`gtk3_cadence_picker.py`) is a `Gtk.Box` with
a `Gtk.ComboBoxText` "kind" chooser and three rows (`SpinButton` + unit combo /
day combo / weekday combo), showing whichever matches the kind. GTK 4
(`gtk4_cadence_picker.py`) is an `Adw.PreferencesGroup` of `Adw.ComboRow` /
`Adw.SpinRow` rows toggled the same way. Both expose one method, `get_spec()`,
returning a normalised cadence dict, and both feed off the option tables in
`ui_prefs.py`, so adding a cadence unit is a one-place change.

## Date input: pickers

Neither dialog takes a typed date any more. GTK 3 (`gtk3_datepicker.py`) is a
read-only `Gtk.Entry` plus a button that pops a `Gtk.Popover` holding a
`Gtk.Calendar`; GTK 4 (`gtk4_datepicker.py`) is a `Gtk.MenuButton` whose popover
holds a `Gtk.Calendar`, with a label showing the chosen date. Both expose the
same tiny API — `get_date()` / `set_date()` returning a `datetime.date` (or
`None` when empty is allowed) — so the dialogs treat them interchangeably. In
GTK 4 the picker is embedded in an `Adw.ActionRow` as a suffix widget to fit the
preferences-group look; the `Gtk.Calendar` date API differs between toolkits
(GTK 4 uses `GLib.DateTime`), which the widgets hide.

## Dialogs & the death of run()

GTK 3 dialogs subclass `Gtk.Dialog` and use the synchronous
`run_and_collect()` loop (`dialog.run()` blocks, returns a response, and the
caller reads the widgets). GTK 4 removed `Gtk.Dialog.run()`, so `gtk4_dialogs.py`
implements the task editor and record-run dialog as `Adw.Window`s that take an
`on_done` callback and invoke it with a data dict (or `None` on cancel). Callers
therefore pass a closure that performs the mutation instead of reading a return
value. This is the single most invasive difference when porting flow code.

The record-run dialog in both toolkits recomputes and shows the next-due date
live as the picked date changes, and adds the "recorded early, so the schedule
rebases" hint when the run date precedes the current due date — the same
`cadence.next_due` call underneath.

## Calendar view & ICS export

Both front-ends open a separate calendar window (`gtk3_calendar.py` /
`gtk4_calendar.py`) that reads occurrences from the shared `project.py` and
never mutates the workspace. Structure mirrors each toolkit's idiom: GTK 3 is a
`Gtk.Window` with a `Gtk.Toolbar` for month navigation and a `Gtk.TreeView`
occurrence list beside a `Gtk.Calendar`; GTK 4 is an `Adw.Window` with the
month-step buttons in an `Adw.HeaderBar` and a `Gtk.ListView` (factory rows)
beside the calendar. Both mark occurrence days with `Gtk.Calendar.mark_day`,
group with `occurrences_by_day`, and step months via `add_month`. ICS export is
identical underneath (`ics.write_calendar`) behind the toolkit-specific save
dialog — `Gtk.FileChooserDialog` with `run()` in GTK 3, the async
`Gtk.FileDialog.save` in GTK 4.

## Keyboard shortcuts

The accelerators themselves live where each toolkit expects them (per-item
`add_accelerator` on the GTK 3 `AccelGroup`; the `ACCELS` dict bound to `win.*`
actions in GTK 4), but the human-readable list is one shared table,
`ui_prefs.SHORTCUTS`. GTK 3 shows it in a `Gtk.Dialog` grid
(`gtk3_shortcuts.py`); GTK 4 in an `Adw.Window` grid (`gtk4_shortcuts.py`).
Because both render the same table, the two interfaces advertise identical
shortcuts.

## Preferences

GTK 3 (`gtk3_preferences.py`) is a `Gtk.Dialog` with a grid: a
`Gtk.ComboBoxText` backend switch labelled "Interface (needs restart)", a pair
of `Gtk.RadioButton`s for toolbar label placement (beside vs below the icon),
and a `Gtk.SpinButton` for the "due soon" horizon. GTK 4
(`gtk4_preferences.py`) is an `Adw.PreferencesWindow` with an `Adw.ComboRow`
(subtitle "Takes effect on next launch") and an `Adw.SpinRow`; the toolbar-style
option is GTK 3-only, since the GTK 4 header bar has no equivalent toolbar. Both
write straight to `Config` on change, and closing the GTK 3 dialog re-applies
the toolbar style live via `_apply_toolbar_style()`.

## Destructive confirmation & About

Deleting a task needs a keep-history-or-not choice. GTK 3 uses a
`Gtk.MessageDialog` with an extra `Gtk.CheckButton` ("Also delete recorded
history"). GTK 4 uses an `Adw.MessageDialog` with three responses — Cancel /
"Delete task, keep history" / "Delete everything" — the last marked
`DESTRUCTIVE`, matching the HIG's preference for labelled responses over an
in-dialog checkbox. About is a `Gtk.AboutDialog` in GTK 3 and an
`Adw.AboutWindow` in GTK 4.

## Data-binding cheat-sheet

| Task | GTK 3 | GTK 4 |
|---|---|---|
| Tabular/list model | `Gtk.ListStore` (typed columns) | `Gio.ListStore` of GObjects + `Gtk.SingleSelection` |
| Row rendering | `Gtk.TreeViewColumn` + `CellRenderer*` | `Gtk.SignalListItemFactory` (`setup`/`bind`) |
| Per-row colour | cell `foreground` attribute | CSS classes / subtitle text |
| Editable combo | `Gtk.ComboBoxText` | `Adw.ComboRow` over a `Gtk.StringList` |
| Number entry | `Gtk.SpinButton` | `Adw.SpinRow` |
| Text field w/ label | grid label + `Gtk.Entry` | `Adw.EntryRow` |
| Date input | read-only `Gtk.Entry` + `Gtk.Popover`/`Gtk.Calendar` | `Gtk.MenuButton` + `Gtk.Popover`/`Gtk.Calendar` |
| Month calendar | `Gtk.Calendar` + `mark_day` | `Gtk.Calendar` + `mark_day` (dates via `GLib.DateTime`) |
| Modal input | `Gtk.Dialog` + `run()` | `Adw.Window` + `on_done` callback |
| Confirm | `Gtk.MessageDialog` | `Adw.MessageDialog` w/ named responses |
| File picker | `Gtk.FileChooserDialog` (`run()`) | `Gtk.FileDialog` (async `select_folder`/`save`) |
| Menu | `Gtk.Menu`/`Gtk.MenuItem` | `Gio.Menu` + `Gio.SimpleAction` |
