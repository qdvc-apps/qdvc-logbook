"""QDVC Logbook — GTK4 / libadwaita main window.

An ``Adw.ApplicationWindow`` with an ``Adw.OverlaySplitView``: a sidebar of
filters and a content area with the task list on the left and a detail panel on
the right. The detail panel shows the selected task, a "Record run" button, its
run history, and the selected entry's Markdown notes.
"""

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from .. import APP_NAME, ICON_NAME, __version__
from .. import ics
from ..platform_utils import open_with_text_editor, reveal_in_file_manager
from ..project import project_all
from ..ui_prefs import STATUS_LABELS, format_due, sort_tasks_by_due
from ..workspace import Workspace
from .gtk4_calendar import CalendarWindow
from .gtk4_dialogs import RecordRunDialog, TaskDialog
from .gtk4_md_highlight import MarkdownHighlighter
from .gtk4_preferences import PreferencesWindow
from .gtk4_shortcuts import ShortcutsWindow

F_ALL = "all"
F_OVERDUE = "overdue"
F_SOON = "soon"
F_INACTIVE = "inactive"
F_CAT = "cat:"

STATUS_CSS = {
    "overdue": "error",
    "due": "warning",
    "soon": "accent",
    "ok": "success",
    "none": "dim-label",
}


class TaskRow(GObject.Object):
    """Boxed task_id for a Gio.ListStore-backed list."""
    __gtype_name__ = "QdvcLogbookTaskRow"

    def __init__(self, task_id, label, sub):
        super().__init__()
        self.task_id = task_id
        self.label = label
        self.sub = sub


class LogbookWindow(Adw.ApplicationWindow):
    def __init__(self, app, config):
        super().__init__(application=app)
        self.app = app
        self.config = config
        self.workspace: Workspace | None = None
        self.current_filter = F_ALL
        self.selected_task = None
        self.selected_entry = None
        self._suppress_notes_save = False

        self.set_title(APP_NAME)
        self.set_icon_name(ICON_NAME)
        w = config.window
        self.set_default_size(w.get("width", 1000), w.get("height", 680))
        self.connect("close-request", self._on_close)

        self._install_actions()
        self._build_ui()

    # --- actions ---------------------------------------------------------
    def _install_actions(self):
        specs = {
            "open-workspace": self._act_open,
            "add-task": lambda *_: self._on_add_task(),
            "record-run": lambda *_: self._on_record_run(),
            "edit-task": lambda *_: self._on_edit_task(),
            "delete-task": lambda *_: self._on_delete_task(),
            "calendar": lambda *_: self._on_calendar(),
            "export-ics": lambda *_: self._on_export_ics(),
            "reload": lambda *_: self._reload(),
            "refresh-view": lambda *_: self._refresh_tasks(),
            "preferences": lambda *_: self._on_prefs(),
            "shortcuts": lambda *_: self._on_shortcuts(),
            "reveal": lambda *_: self._on_reveal(),
            "about": lambda *_: self._on_about(),
            "quit": lambda *_: self.app.quit(),
        }
        for name, cb in specs.items():
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)

    # --- UI construction -------------------------------------------------
    def _build_ui(self):
        self.split = Adw.OverlaySplitView()
        self.set_content(self.split)

        # sidebar
        sidebar = Adw.ToolbarView()
        s_header = Adw.HeaderBar()
        s_header.set_title_widget(Gtk.Label(label="Filters"))
        sidebar.add_top_bar(s_header)

        self.filter_store = Gio.ListStore(item_type=TaskRow)
        self.filter_selection = Gtk.SingleSelection(model=self.filter_store)
        self.filter_selection.connect("notify::selected",
                                      self._on_filter_selected)
        f_factory = Gtk.SignalListItemFactory()
        f_factory.connect("setup", self._filter_setup)
        f_factory.connect("bind", self._filter_bind)
        self.filter_list = Gtk.ListView(model=self.filter_selection,
                                        factory=f_factory)
        self.filter_list.add_css_class("navigation-sidebar")
        f_scroll = Gtk.ScrolledWindow(child=self.filter_list, vexpand=True)
        sidebar.set_content(f_scroll)
        self.split.set_sidebar(sidebar)

        # content
        content = Adw.ToolbarView()
        c_header = Adw.HeaderBar()

        open_btn = Gtk.Button(icon_name="folder-open-symbolic")
        open_btn.set_tooltip_text("Open or create a workspace")
        open_btn.set_action_name("win.open-workspace")
        c_header.pack_start(open_btn)

        self.add_btn = Gtk.Button(icon_name="list-add-symbolic")
        self.add_btn.set_tooltip_text("Add a task")
        self.add_btn.set_action_name("win.add-task")
        self.add_btn.set_sensitive(False)
        c_header.pack_start(self.add_btn)

        self.calendar_btn = Gtk.Button(icon_name="x-office-calendar-symbolic")
        self.calendar_btn.set_tooltip_text("Open the calendar view")
        self.calendar_btn.set_action_name("win.calendar")
        self.calendar_btn.set_sensitive(False)
        c_header.pack_start(self.calendar_btn)

        menu = Gio.Menu()
        ws_section = Gio.Menu()
        ws_section.append("Reload workspace", "win.reload")
        ws_section.append("Reveal workspace", "win.reveal")
        ws_section.append("Export schedule to ICS", "win.export-ics")
        menu.append_section(None, ws_section)
        app_section = Gio.Menu()
        app_section.append("Preferences", "win.preferences")
        app_section.append("Keyboard shortcuts", "win.shortcuts")
        app_section.append("About", "win.about")
        menu.append_section(None, app_section)
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic",
                                  menu_model=menu)
        c_header.pack_end(menu_btn)
        content.add_top_bar(c_header)

        # task list + detail in a horizontal paned
        self.content_split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL,
                                       position=460)
        content.set_content(self.content_split)
        self.split.set_content(content)

        # task list (ColumnView-lite: a ListView with rich rows)
        self.task_store = Gio.ListStore(item_type=TaskRow)
        self.task_selection = Gtk.SingleSelection(model=self.task_store)
        self.task_selection.connect("notify::selected", self._on_task_selected)
        t_factory = Gtk.SignalListItemFactory()
        t_factory.connect("setup", self._task_setup)
        t_factory.connect("bind", self._task_bind)
        self.task_list = Gtk.ListView(model=self.task_selection,
                                      factory=t_factory)
        self.task_list.connect("activate", lambda *_: self._on_record_run())
        t_scroll = Gtk.ScrolledWindow(child=self.task_list, vexpand=True)
        self.content_split.set_start_child(t_scroll)

        self.content_split.set_end_child(self._build_detail())

        # empty-state banner
        self.banner = Adw.Banner(title="No workspace open — open a folder.")
        self.banner.set_revealed(True)
        content.add_top_bar(self.banner)

        self._populate_filters()

    def _build_detail(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_size_request(360, -1)

        self.detail_title = Gtk.Label(xalign=0, wrap=True)
        self.detail_title.add_css_class("title-2")
        box.append(self.detail_title)

        self.detail_meta = Gtk.Label(xalign=0, wrap=True)
        box.append(self.detail_meta)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.record_btn = Gtk.Button(label="Record run\u2026")
        self.record_btn.add_css_class("suggested-action")
        self.record_btn.connect("clicked", lambda *_: self._on_record_run())
        self.edit_btn = Gtk.Button(label="Edit")
        self.edit_btn.connect("clicked", lambda *_: self._on_edit_task())
        self.toggle_btn = Gtk.Button(label="Deactivate")
        self.toggle_btn.connect("clicked", lambda *_: self._on_toggle_active())
        self.delete_btn = Gtk.Button(label="Delete")
        self.delete_btn.add_css_class("destructive-action")
        self.delete_btn.connect("clicked", lambda *_: self._on_delete_task())
        for b in (self.record_btn, self.edit_btn, self.toggle_btn,
                  self.delete_btn):
            actions.append(b)
        box.append(actions)

        box.append(Gtk.Separator())
        box.append(Gtk.Label(label="Run history", xalign=0))

        self.history_store = Gio.ListStore(item_type=TaskRow)
        self.history_selection = Gtk.SingleSelection(model=self.history_store)
        self.history_selection.connect("notify::selected",
                                       self._on_entry_selected)
        h_factory = Gtk.SignalListItemFactory()
        h_factory.connect("setup", self._filter_setup)
        h_factory.connect("bind", self._filter_bind)
        self.history_list = Gtk.ListView(model=self.history_selection,
                                         factory=h_factory)
        h_scroll = Gtk.ScrolledWindow(child=self.history_list)
        h_scroll.set_min_content_height(120)
        h_scroll.add_css_class("card")
        box.append(h_scroll)

        box.append(Gtk.Label(label="My notes (Markdown)", xalign=0))
        n_scroll = Gtk.ScrolledWindow(vexpand=True)
        n_scroll.add_css_class("card")
        self.notes_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.notes_view.set_left_margin(6)
        self.notes_view.set_right_margin(6)
        self.notes_view.set_top_margin(6)
        self.notes_view.set_sensitive(False)
        MarkdownHighlighter(self.notes_view.get_buffer())
        self.notes_view.get_buffer().connect("changed", self._on_notes_changed)
        n_scroll.set_child(self.notes_view)
        box.append(n_scroll)

        n_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.save_notes_btn = Gtk.Button(label="Save notes")
        self.save_notes_btn.set_sensitive(False)
        self.save_notes_btn.connect("clicked", lambda *_: self._on_save_notes())
        self.open_ext_btn = Gtk.Button(label="Open in editor")
        self.open_ext_btn.set_sensitive(False)
        self.open_ext_btn.connect("clicked",
                                  lambda *_: self._on_open_external())
        n_actions.append(self.save_notes_btn)
        n_actions.append(self.open_ext_btn)
        box.append(n_actions)

        self._set_detail_enabled(False)
        return box

    # --- list factories --------------------------------------------------
    def _filter_setup(self, _f, item):
        item.set_child(Gtk.Label(xalign=0, margin_start=6, margin_top=4,
                                 margin_bottom=4))

    def _filter_bind(self, _f, item):
        row = item.get_item()
        item.get_child().set_text(row.label)

    def _task_setup(self, _f, item):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2,
                      margin_start=8, margin_end=8, margin_top=6,
                      margin_bottom=6)
        title = Gtk.Label(xalign=0)
        title.add_css_class("heading")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        sub = Gtk.Label(xalign=0)
        sub.add_css_class("dim-label")
        sub.set_ellipsize(Pango.EllipsizeMode.END)
        box.append(title)
        box.append(sub)
        box._title = title
        box._sub = sub
        item.set_child(box)

    def _task_bind(self, _f, item):
        row = item.get_item()
        box = item.get_child()
        box._title.set_text(row.label)
        box._sub.set_text(row.sub)

    # --- workspace lifecycle --------------------------------------------
    def open_last_workspace_if_any(self):
        last = self.config.last_workspace
        if last and Workspace.looks_like_workspace(last):
            self.open_path(last)

    def open_path(self, path):
        ws = Workspace(path)
        ws.initialise()
        ws.load()
        self.workspace = ws
        self.config.last_workspace = str(path)
        self.config.push_recent(str(path))
        self.config.save()
        self.add_btn.set_sensitive(True)
        self.calendar_btn.set_sensitive(True)
        self.banner.set_revealed(False)
        self.set_title(f"{APP_NAME} — {path}")
        self._populate_filters()
        self._refresh_tasks()

    def _reload(self):
        if self.workspace:
            self.workspace.load()
            self._populate_filters()
            self._refresh_tasks()

    def _act_open(self, *_a):
        dlg = Gtk.FileDialog()
        dlg.set_title("Choose a workspace folder")
        dlg.select_folder(self, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dlg, result):
        try:
            folder = dlg.select_folder_finish(result)
        except GLib.Error:
            return
        if folder:
            self.open_path(folder.get_path())

    def _on_reveal(self):
        if self.workspace:
            reveal_in_file_manager(str(self.workspace.root))

    # --- filters ---------------------------------------------------------
    def _populate_filters(self):
        prev = self.current_filter
        self.filter_store.remove_all()
        tasks = self.workspace.all_tasks() if self.workspace else []
        today = date.today()
        soon = self.config.upcoming_horizon_days
        n_all = len(tasks)
        n_over = sum(1 for t in tasks
                     if t.status(today, soon) in ("overdue", "due"))
        n_soon = sum(1 for t in tasks if t.status(today, soon) == "soon")
        n_inact = sum(1 for t in tasks if not t.active)

        self.filter_store.append(TaskRow(F_ALL, f"All tasks ({n_all})", ""))
        self.filter_store.append(
            TaskRow(F_OVERDUE, f"Overdue / due ({n_over})", ""))
        self.filter_store.append(TaskRow(F_SOON, f"Due soon ({n_soon})", ""))
        self.filter_store.append(
            TaskRow(F_INACTIVE, f"Inactive ({n_inact})", ""))
        if self.workspace:
            for cat in self.workspace.categories():
                n = sum(1 for t in tasks if t.category == cat)
                self.filter_store.append(
                    TaskRow(F_CAT + cat, f"{cat} ({n})", ""))

        for i in range(self.filter_store.get_n_items()):
            if self.filter_store.get_item(i).task_id == prev:
                self.filter_selection.set_selected(i)
                return
        self.filter_selection.set_selected(0)

    def _on_filter_selected(self, *_a):
        idx = self.filter_selection.get_selected()
        item = self.filter_store.get_item(idx)
        if item:
            self.current_filter = item.task_id
            self._refresh_tasks()

    # --- task list -------------------------------------------------------
    def _visible_tasks(self):
        if not self.workspace:
            return []
        tasks = self.workspace.all_tasks()
        today = date.today()
        soon = self.config.upcoming_horizon_days
        f = self.current_filter
        if f == F_OVERDUE:
            tasks = [t for t in tasks
                     if t.status(today, soon) in ("overdue", "due")]
        elif f == F_SOON:
            tasks = [t for t in tasks if t.status(today, soon) == "soon"]
        elif f == F_INACTIVE:
            tasks = [t for t in tasks if not t.active]
        elif f.startswith(F_CAT):
            cat = f[len(F_CAT):]
            tasks = [t for t in tasks if t.category == cat]
        return sort_tasks_by_due(tasks, today, soon)

    def _refresh_tasks(self):
        keep = self.selected_task.task_id if self.selected_task else None
        self.task_store.remove_all()
        today = date.today()
        soon = self.config.upcoming_horizon_days
        for t in self._visible_tasks():
            st = t.status(today, soon)
            due = t.next_due(today)
            sub = (f"{t.cadence_text()}  ·  {STATUS_LABELS.get(st, st)}  ·  "
                   f"{format_due(due, today)}")
            self.task_store.append(TaskRow(t.task_id, t.title, sub))
        if keep:
            for i in range(self.task_store.get_n_items()):
                if self.task_store.get_item(i).task_id == keep:
                    self.task_selection.set_selected(i)
                    return
        self._clear_detail()

    def _on_task_selected(self, *_a):
        idx = self.task_selection.get_selected()
        item = self.task_store.get_item(idx)
        if item is None or not self.workspace:
            self._clear_detail()
            return
        self.selected_task = self.workspace.tasks.get(item.task_id)
        self._show_detail(self.selected_task)

    # --- detail ----------------------------------------------------------
    def _set_detail_enabled(self, enabled):
        for w in (self.record_btn, self.edit_btn, self.toggle_btn,
                  self.delete_btn):
            w.set_sensitive(enabled)

    def _clear_detail(self):
        self.selected_task = None
        self.selected_entry = None
        self.detail_title.set_text("")
        self.detail_meta.set_text("Select a task to see its details.")
        self.history_store.remove_all()
        self._load_notes(None)
        self._set_detail_enabled(False)

    def _show_detail(self, task):
        if task is None:
            self._clear_detail()
            return
        self.detail_title.set_text(task.title)
        today = date.today()
        soon = self.config.upcoming_horizon_days
        st = task.status(today, soon)
        due = task.next_due(today)
        lines = [
            f"Cadence: {task.cadence_text()}",
            f"Status: {STATUS_LABELS.get(st, st)}",
            f"Next due: {format_due(due, today)}",
            f"Runs recorded: {task.run_count}",
        ]
        if task.category:
            lines.append(f"Category: {task.category}")
        if task.notes:
            lines.append(f"\n{task.notes}")
        if not task.active:
            lines.append("\n(inactive)")
        self.detail_meta.set_text("\n".join(lines))
        self.toggle_btn.set_label("Activate" if not task.active
                                  else "Deactivate")
        self._set_detail_enabled(True)

        self.history_store.remove_all()
        for e in sorted(task.entries, key=lambda e: e.sort_key(),
                        reverse=True):
            lbl = e.run_date.isoformat()
            if e.summary:
                lbl += f" — {e.summary}"
            self.history_store.append(TaskRow(e.entry_id, lbl, ""))
        self._load_notes(None)

    def _on_entry_selected(self, *_a):
        idx = self.history_selection.get_selected()
        item = self.history_store.get_item(idx)
        if item is None or not self.selected_task:
            self._load_notes(None)
            return
        entry = next((e for e in self.selected_task.entries
                      if e.entry_id == item.task_id), None)
        self._load_notes(entry)

    def _load_notes(self, entry):
        self.selected_entry = entry
        buf = self.notes_view.get_buffer()
        self._suppress_notes_save = True
        if entry is None:
            buf.set_text("")
            self.notes_view.set_sensitive(False)
            self.save_notes_btn.set_sensitive(False)
            self.open_ext_btn.set_sensitive(False)
        else:
            _fm, body = self.workspace.read_entry(entry)
            buf.set_text(body)
            self.notes_view.set_sensitive(True)
            self.open_ext_btn.set_sensitive(True)
            self.save_notes_btn.set_sensitive(False)
        self._suppress_notes_save = False

    def _on_notes_changed(self, _buf):
        if not self._suppress_notes_save and self.selected_entry:
            self.save_notes_btn.set_sensitive(True)

    def _on_save_notes(self):
        if not self.selected_entry:
            return
        buf = self.notes_view.get_buffer()
        start, end = buf.get_bounds()
        body = buf.get_text(start, end, True)
        self.workspace.save_entry_notes(self.selected_entry, body)
        self.save_notes_btn.set_sensitive(False)

    def _on_open_external(self):
        if self.selected_entry:
            open_with_text_editor(self.selected_entry.md_path)

    # --- task actions ----------------------------------------------------
    def _on_add_task(self):
        if not self.workspace:
            return

        def done(data):
            if data:
                task = self.workspace.add_task(**data)
                self.selected_task = task
                self._populate_filters()
                self._refresh_tasks()

        TaskDialog(self, done,
                   categories=self.workspace.categories()).present()

    def _on_edit_task(self):
        if not self.selected_task:
            return
        task = self.selected_task

        def done(data):
            if data:
                task.title = data["title"]
                task.category = data["category"]
                task.cadence_spec = data["cadence_spec"]
                task.start_date = data["start_date"]
                task.notes = data["notes"]
                self.workspace.update_task(task)
                self._populate_filters()
                self._refresh_tasks()
                self._show_detail(task)

        TaskDialog(self, done, task=task,
                   categories=self.workspace.categories()).present()

    def _on_toggle_active(self):
        if not self.selected_task:
            return
        t = self.selected_task
        self.workspace.set_task_active(t.task_id, not t.active)
        self._populate_filters()
        self._refresh_tasks()
        self._show_detail(t)

    def _on_delete_task(self):
        if not self.selected_task:
            return
        t = self.selected_task
        dialog = Adw.MessageDialog(
            transient_for=self, modal=True,
            heading=f"Delete task \u201c{t.title}\u201d?",
            body=("The task definition is removed. Its recorded history and "
                  "notes are kept on disk unless you choose to delete them."))
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("keep", "Delete task, keep history")
        dialog.add_response("all", "Delete everything")
        dialog.set_response_appearance("all",
                                       Adw.ResponseAppearance.DESTRUCTIVE)

        def on_resp(_d, resp):
            if resp in ("keep", "all"):
                self.workspace.delete_task(t.task_id,
                                           remove_history=(resp == "all"))
                self.selected_task = None
                self._populate_filters()
                self._refresh_tasks()

        dialog.connect("response", on_resp)
        dialog.present()

    def _on_record_run(self):
        if not self.selected_task:
            return
        task = self.selected_task

        def done(data):
            if data:
                self.workspace.record_run(
                    task.task_id, data["run_date"],
                    body=data["body"], summary=data["summary"])
                self._populate_filters()
                self._refresh_tasks()
                self._show_detail(task)

        RecordRunDialog(self, task, done).present()

    def _on_prefs(self):
        PreferencesWindow(self, self.config,
                          on_changed=self._refresh_tasks).present()

    def _on_calendar(self):
        if self.workspace:
            CalendarWindow(self, self.workspace, self.config).present()

    def _on_export_ics(self):
        if not self.workspace:
            return
        dlg = Gtk.FileDialog()
        dlg.set_title("Export Schedule to ICS")
        dlg.set_initial_name(f"{self.workspace.root.name}-schedule.ics")
        dlg.save(self, None, self._on_export_ics_done)

    def _on_export_ics_done(self, dlg, result):
        try:
            gfile = dlg.save_finish(result)
        except GLib.Error:
            return
        if not gfile:
            return
        path = gfile.get_path()
        if not path.lower().endswith(".ics"):
            path += ".ics"
        today = date.today()
        start = today.replace(day=1)
        end = today.replace(year=today.year + 1)
        occ = project_all(self.workspace.all_tasks(), start, end)
        try:
            ics.write_calendar(path, occ,
                               calendar_name=self.workspace.root.name)
        except OSError:
            pass

    def _on_shortcuts(self):
        ShortcutsWindow(self).present()

    def _on_about(self):
        about = Adw.AboutWindow(
            transient_for=self, application_name=APP_NAME,
            application_icon=ICON_NAME, version=__version__,
            comments=("A digital logbook for equipment maintenance and "
                      "recurring tasks."))
        about.present()

    def _on_close(self, *_a):
        w, h = self.get_default_size()
        self.config.window["width"] = w
        self.config.window["height"] = h
        self.config.save()
        return False
