"""QDVC Logbook — GTK3 main window.

A three-pane layout mirroring the sibling QDVC apps:

  * left  — filter list (All / Overdue / Due soon / by category / Inactive),
             each showing a count;
  * middle — the task table (title, cadence, last run, next due, status),
             sorted by urgency;
  * right — detail for the selected task: its cadence and description, a
             "Record run" button, its run history, and the selected entry's
             Markdown notes ("My notes").
"""

from datetime import date

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, Pango  # noqa: E402

from .. import APP_NAME, ICON_NAME, __version__
from ..platform_utils import open_with_text_editor, reveal_in_file_manager
from ..ui_prefs import (STATUS_LABELS, format_due, sort_tasks_by_due)
from ..workspace import Workspace
from .gtk3_md_highlight import MarkdownHighlighter
from .gtk3_preferences import PreferencesDialog
from .gtk3_record_dialog import RecordRunDialog
from .gtk3_task_dialog import TaskDialog

# Filter identifiers used by the left pane.
F_ALL = "all"
F_OVERDUE = "overdue"
F_SOON = "soon"
F_INACTIVE = "inactive"
F_CAT = "cat:"  # prefix, e.g. "cat:Pump"

STATUS_COLORS = {
    "overdue": "#c01c28",
    "due": "#c64600",
    "soon": "#1a5fb4",
    "ok": "#26a269",
    "none": "#77767b",
}


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app, config):
        super().__init__(application=app, title=APP_NAME)
        self.app = app
        self.config = config
        self.workspace: Workspace | None = None
        self.current_filter = F_ALL
        self.selected_task = None
        self.selected_entry = None
        self._suppress_notes_save = False

        w = config.window
        self.set_default_size(w.get("width", 1000), w.get("height", 680))
        self.set_icon_name(ICON_NAME)
        self.connect("delete-event", self._on_delete)

        self._build_headerbar()
        self._build_body()

    # --- chrome ----------------------------------------------------------
    def _build_headerbar(self):
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title(APP_NAME)
        self.set_titlebar(hb)

        open_btn = Gtk.Button.new_from_icon_name(
            "folder-open-symbolic", Gtk.IconSize.BUTTON)
        open_btn.set_tooltip_text("Open or create a workspace folder")
        open_btn.connect("clicked", self._on_open_clicked)
        hb.pack_start(open_btn)

        self.add_task_btn = Gtk.Button.new_from_icon_name(
            "list-add-symbolic", Gtk.IconSize.BUTTON)
        self.add_task_btn.set_tooltip_text("Add a task")
        self.add_task_btn.set_sensitive(False)
        self.add_task_btn.connect("clicked", self._on_add_task)
        hb.pack_start(self.add_task_btn)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_image(Gtk.Image.new_from_icon_name(
            "open-menu-symbolic", Gtk.IconSize.BUTTON))
        menu_btn.set_popup(self._build_menu())
        hb.pack_end(menu_btn)

        self.subtitle_lbl = Gtk.Label()
        self.subtitle_lbl.get_style_context().add_class("dim-label")
        hb.pack_end(self.subtitle_lbl)

    def _build_menu(self):
        menu = Gtk.Menu()

        def item(label, cb):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", cb)
            menu.append(mi)
            return mi

        item("Reload workspace", lambda *_: self._reload())
        item("Reveal workspace in file manager", self._on_reveal)
        menu.append(Gtk.SeparatorMenuItem())
        item("Preferences\u2026", self._on_prefs)
        item("About", self._on_about)
        menu.show_all()
        return menu

    def _build_body(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(outer)

        # Empty-state / workspace prompt
        self.info_bar = Gtk.InfoBar()
        self.info_bar.set_message_type(Gtk.MessageType.INFO)
        self.info_label = Gtk.Label(
            label="No workspace open. Use the folder button to choose one.")
        self.info_bar.get_content_area().pack_start(
            self.info_label, False, False, 0)
        self.info_bar.set_no_show_all(True)
        outer.pack_start(self.info_bar, False, False, 0)

        paned_outer = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        outer.pack_start(paned_outer, True, True, 0)

        # --- pane 1: filters ---
        self.filter_store = Gtk.ListStore(str, str)  # filter_id, label
        self.filter_view = Gtk.TreeView(model=self.filter_store)
        self.filter_view.set_headers_visible(False)
        col = Gtk.TreeViewColumn("", Gtk.CellRendererText(), text=1)
        self.filter_view.append_column(col)
        self.filter_view.get_selection().connect(
            "changed", self._on_filter_selected)
        f_scroll = Gtk.ScrolledWindow()
        f_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        f_scroll.set_min_content_width(190)
        f_scroll.add(self.filter_view)
        paned_outer.pack1(f_scroll, False, False)

        paned_inner = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned_outer.pack2(paned_inner, True, False)

        # --- pane 2: task table ---
        # columns: task_id, title, cadence, last_run, next_due, status, color
        self.task_store = Gtk.ListStore(str, str, str, str, str, str, str)
        self.task_view = Gtk.TreeView(model=self.task_store)
        self.task_view.set_rubber_banding(False)

        def add_col(title, index, expand=False, color_col=6):
            r = Gtk.CellRendererText()
            r.set_property("ellipsize", Pango.EllipsizeMode.END)
            c = Gtk.TreeViewColumn(title, r, text=index, foreground=color_col)
            c.set_resizable(True)
            c.set_expand(expand)
            self.task_view.append_column(c)

        add_col("Task", 1, expand=True)
        add_col("Cadence", 2)
        add_col("Last run", 3)
        add_col("Next due", 4)
        add_col("Status", 5)

        self.task_view.get_selection().connect(
            "changed", self._on_task_selected)
        self.task_view.connect("row-activated", self._on_task_activated)
        self.task_view.connect("button-press-event", self._on_task_button)

        t_scroll = Gtk.ScrolledWindow()
        t_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        t_scroll.add(self.task_view)
        t_scroll.set_min_content_width(420)
        paned_inner.pack1(t_scroll, True, False)

        # --- pane 3: detail ---
        paned_inner.pack2(self._build_detail_pane(), False, False)

        self._populate_filters()

    def _build_detail_pane(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_border_width(10)
        box.set_size_request(360, -1)

        self.detail_title = Gtk.Label()
        self.detail_title.set_halign(Gtk.Align.START)
        self.detail_title.set_line_wrap(True)
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        attrs.insert(Pango.attr_scale_new(1.2))
        self.detail_title.set_attributes(attrs)
        box.pack_start(self.detail_title, False, False, 0)

        self.detail_meta = Gtk.Label()
        self.detail_meta.set_halign(Gtk.Align.START)
        self.detail_meta.set_line_wrap(True)
        box.pack_start(self.detail_meta, False, False, 0)

        # action buttons
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.record_btn = Gtk.Button(label="Record run\u2026")
        self.record_btn.connect("clicked", self._on_record_run)
        self.edit_btn = Gtk.Button(label="Edit")
        self.edit_btn.connect("clicked", self._on_edit_task)
        self.toggle_btn = Gtk.Button(label="Deactivate")
        self.toggle_btn.connect("clicked", self._on_toggle_active)
        actions.pack_start(self.record_btn, False, False, 0)
        actions.pack_start(self.edit_btn, False, False, 0)
        actions.pack_start(self.toggle_btn, False, False, 0)
        box.pack_start(actions, False, False, 0)

        box.pack_start(Gtk.Separator(), False, False, 0)

        hist_lbl = Gtk.Label(label="Run history")
        hist_lbl.set_halign(Gtk.Align.START)
        box.pack_start(hist_lbl, False, False, 0)

        self.history_store = Gtk.ListStore(str, str, str)  # entry_id, date, sum
        self.history_view = Gtk.TreeView(model=self.history_store)
        self.history_view.set_headers_visible(False)
        hc1 = Gtk.TreeViewColumn("Date", Gtk.CellRendererText(), text=1)
        self.history_view.append_column(hc1)
        r2 = Gtk.CellRendererText()
        r2.set_property("ellipsize", Pango.EllipsizeMode.END)
        hc2 = Gtk.TreeViewColumn("Summary", r2, text=2)
        hc2.set_expand(True)
        self.history_view.append_column(hc2)
        self.history_view.get_selection().connect(
            "changed", self._on_entry_selected)
        h_scroll = Gtk.ScrolledWindow()
        h_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        h_scroll.set_min_content_height(120)
        h_scroll.add(self.history_view)
        box.pack_start(h_scroll, False, False, 0)

        notes_lbl = Gtk.Label(label="My notes (Markdown)")
        notes_lbl.set_halign(Gtk.Align.START)
        box.pack_start(notes_lbl, False, False, 0)

        n_scroll = Gtk.ScrolledWindow()
        n_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        n_scroll.set_shadow_type(Gtk.ShadowType.IN)
        self.notes_view = Gtk.TextView()
        self.notes_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.notes_view.set_left_margin(6)
        self.notes_view.set_right_margin(6)
        self.notes_view.set_sensitive(False)
        self._notes_highlighter = MarkdownHighlighter(
            self.notes_view.get_buffer())
        self.notes_view.get_buffer().connect("changed", self._on_notes_changed)
        n_scroll.add(self.notes_view)
        box.pack_start(n_scroll, True, True, 0)

        note_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                               spacing=6)
        self.save_notes_btn = Gtk.Button(label="Save notes")
        self.save_notes_btn.set_sensitive(False)
        self.save_notes_btn.connect("clicked", self._on_save_notes)
        self.open_ext_btn = Gtk.Button(label="Open in editor")
        self.open_ext_btn.set_sensitive(False)
        self.open_ext_btn.connect("clicked", self._on_open_entry_external)
        note_actions.pack_start(self.save_notes_btn, False, False, 0)
        note_actions.pack_start(self.open_ext_btn, False, False, 0)
        box.pack_start(note_actions, False, False, 0)

        self._set_detail_enabled(False)
        return box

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
        self.add_task_btn.set_sensitive(True)
        self.info_bar.hide()
        self.subtitle_lbl.set_text(str(path))
        self._populate_filters()
        self._refresh_tasks()

    def _reload(self):
        if self.workspace:
            self.workspace.load()
            self._populate_filters()
            self._refresh_tasks()

    def _on_open_clicked(self, _btn):
        dlg = Gtk.FileChooserDialog(
            title="Choose a workspace folder", transient_for=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                        "_Open", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            self.open_path(dlg.get_filename())
        dlg.destroy()

    def _on_reveal(self, _mi):
        if self.workspace:
            reveal_in_file_manager(str(self.workspace.root))

    # --- filters ---------------------------------------------------------
    def _populate_filters(self):
        prev = self.current_filter
        self.filter_store.clear()
        tasks = self.workspace.all_tasks() if self.workspace else []
        today = date.today()
        soon = self.config.upcoming_horizon_days

        n_all = len(tasks)
        n_over = sum(1 for t in tasks if t.status(today, soon) == "overdue"
                     or t.status(today, soon) == "due")
        n_soon = sum(1 for t in tasks if t.status(today, soon) == "soon")
        n_inact = sum(1 for t in tasks if not t.active)

        self.filter_store.append([F_ALL, f"All tasks ({n_all})"])
        self.filter_store.append([F_OVERDUE, f"Overdue / due ({n_over})"])
        self.filter_store.append([F_SOON, f"Due soon ({n_soon})"])
        self.filter_store.append([F_INACTIVE, f"Inactive ({n_inact})"])
        if self.workspace:
            for cat in self.workspace.categories():
                n = sum(1 for t in tasks if t.category == cat)
                self.filter_store.append([F_CAT + cat, f"  {cat} ({n})"])

        # reselect previous filter
        self._select_filter(prev)

    def _select_filter(self, filter_id):
        for i, row in enumerate(self.filter_store):
            if row[0] == filter_id:
                self.filter_view.get_selection().select_path(
                    Gtk.TreePath(i))
                return
        if len(self.filter_store):
            self.filter_view.get_selection().select_path(Gtk.TreePath(0))

    def _on_filter_selected(self, selection):
        model, it = selection.get_selected()
        if it is None:
            return
        self.current_filter = model.get_value(it, 0)
        self._refresh_tasks()

    # --- task table ------------------------------------------------------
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
        keep_id = self.selected_task.task_id if self.selected_task else None
        self.task_store.clear()
        today = date.today()
        soon = self.config.upcoming_horizon_days
        for t in self._visible_tasks():
            st = t.status(today, soon)
            last = t.last_run.isoformat() if t.last_run else "\u2014"
            due = t.next_due(today)
            self.task_store.append([
                t.task_id, t.title, t.cadence_text(), last,
                format_due(due, today), STATUS_LABELS.get(st, st),
                STATUS_COLORS.get(st, "#000000"),
            ])
        # restore selection
        if keep_id:
            for i, row in enumerate(self.task_store):
                if row[0] == keep_id:
                    self.task_view.get_selection().select_path(
                        Gtk.TreePath(i))
                    return
        self._clear_detail()

    def _task_by_id(self, task_id):
        return self.workspace.tasks.get(task_id) if self.workspace else None

    def _on_task_selected(self, selection):
        model, it = selection.get_selected()
        if it is None:
            self._clear_detail()
            return
        self.selected_task = self._task_by_id(model.get_value(it, 0))
        self._show_detail(self.selected_task)

    def _on_task_activated(self, _view, _path, _col):
        if self.selected_task:
            self._on_record_run(None)

    def _on_task_button(self, view, event):
        if event.button == 3:  # right-click context menu
            path_info = view.get_path_at_pos(int(event.x), int(event.y))
            if path_info:
                view.get_selection().select_path(path_info[0])
                self._task_context_menu(event)
            return True
        return False

    def _task_context_menu(self, event):
        menu = Gtk.Menu()
        for label, cb in (("Record run\u2026", self._on_record_run),
                          ("Edit\u2026", self._on_edit_task),
                          ("Activate / deactivate", self._on_toggle_active),
                          ("Delete\u2026", self._on_delete_task)):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", cb)
            menu.append(mi)
        menu.show_all()
        menu.popup_at_pointer(event)

    # --- detail pane -----------------------------------------------------
    def _set_detail_enabled(self, enabled):
        for w in (self.record_btn, self.edit_btn, self.toggle_btn):
            w.set_sensitive(enabled)

    def _clear_detail(self):
        self.selected_task = None
        self.selected_entry = None
        self.detail_title.set_text("")
        self.detail_meta.set_text("Select a task to see its details.")
        self.history_store.clear()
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

        # history (most recent first)
        self.history_store.clear()
        for e in sorted(task.entries, key=lambda e: e.sort_key(),
                        reverse=True):
            self.history_store.append([e.entry_id, e.run_date.isoformat(),
                                       e.summary])
        self._load_notes(None)

    def _on_entry_selected(self, selection):
        model, it = selection.get_selected()
        if it is None or not self.selected_task:
            self._load_notes(None)
            return
        entry_id = model.get_value(it, 0)
        entry = next((e for e in self.selected_task.entries
                      if e.entry_id == entry_id), None)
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

    def _on_save_notes(self, _btn):
        if not self.selected_entry:
            return
        buf = self.notes_view.get_buffer()
        start, end = buf.get_bounds()
        body = buf.get_text(start, end, True)
        self.workspace.save_entry_notes(self.selected_entry, body)
        self.save_notes_btn.set_sensitive(False)

    def _on_open_entry_external(self, _btn):
        if self.selected_entry:
            open_with_text_editor(self.selected_entry.md_path)

    # --- task actions ----------------------------------------------------
    def _on_add_task(self, _btn):
        if not self.workspace:
            return
        dlg = TaskDialog(self, categories=self.workspace.categories())
        data = dlg.run_and_collect()
        dlg.destroy()
        if data:
            task = self.workspace.add_task(**data)
            self.selected_task = task
            self._populate_filters()
            self._refresh_tasks()

    def _on_edit_task(self, _w):
        if not self.selected_task:
            return
        dlg = TaskDialog(self, task=self.selected_task,
                         categories=self.workspace.categories())
        data = dlg.run_and_collect()
        dlg.destroy()
        if data:
            t = self.selected_task
            t.title = data["title"]
            t.category = data["category"]
            t.cadence_spec = data["cadence_spec"]
            t.start_date = data["start_date"]
            t.notes = data["notes"]
            self.workspace.update_task(t)
            self._populate_filters()
            self._refresh_tasks()
            self._show_detail(t)

    def _on_toggle_active(self, _w):
        if not self.selected_task:
            return
        t = self.selected_task
        self.workspace.set_task_active(t.task_id, not t.active)
        self._populate_filters()
        self._refresh_tasks()
        self._show_detail(t)

    def _on_delete_task(self, _w):
        if not self.selected_task:
            return
        t = self.selected_task
        dlg = Gtk.MessageDialog(
            transient_for=self, modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=f"Delete task \u201c{t.title}\u201d?")
        dlg.format_secondary_text(
            "The task definition is removed. Its recorded run history and "
            "notes are kept on disk unless you tick the box below.")
        chk = Gtk.CheckButton(label="Also delete recorded history and notes")
        dlg.get_content_area().pack_start(chk, False, False, 6)
        chk.show()
        dlg.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                        "_Delete", Gtk.ResponseType.OK)
        resp = dlg.run()
        remove_hist = chk.get_active()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK:
            self.workspace.delete_task(t.task_id, remove_history=remove_hist)
            self.selected_task = None
            self._populate_filters()
            self._refresh_tasks()

    def _on_record_run(self, _w):
        if not self.selected_task:
            return
        dlg = RecordRunDialog(self, self.selected_task)
        data = dlg.run_and_collect()
        dlg.destroy()
        if data:
            self.workspace.record_run(
                self.selected_task.task_id, data["run_date"],
                body=data["body"], summary=data["summary"])
            self._populate_filters()
            self._refresh_tasks()
            self._show_detail(self.selected_task)

    # --- misc ------------------------------------------------------------
    def _on_prefs(self, _mi):
        dlg = PreferencesDialog(self, self.config)
        dlg.run()
        dlg.destroy()
        self._populate_filters()
        self._refresh_tasks()

    def _on_about(self, _mi):
        about = Gtk.AboutDialog(transient_for=self, modal=True)
        about.set_program_name(APP_NAME)
        about.set_version(__version__)
        about.set_comments(
            "A digital logbook for equipment maintenance and recurring tasks.")
        about.set_logo_icon_name(ICON_NAME)
        about.run()
        about.destroy()

    def _on_delete(self, _w, _e):
        alloc = self.get_allocation()
        self.config.window["width"] = alloc.width
        self.config.window["height"] = alloc.height
        self.config.save()
        return False
