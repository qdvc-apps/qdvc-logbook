"""QDVC Logbook — GTK3 main window (classic GNOME 2-era chrome).

This window deliberately uses the traditional desktop layout the sibling QDVC
apps share: a server-side title bar (no client-side header bar), a **menubar**,
a **toolbar** of labelled icon buttons, the main three-pane work area, and a
**statusbar** at the foot. Keyboard accelerators are bound through a
``Gtk.AccelGroup`` so they show next to their menu items.

The three panes are:

  * left  — a filter list (All / Overdue-or-due / Due soon / Inactive, plus one
             row per category), each with a count;
  * middle — the task table (title, cadence, last run, next due, status),
             sorted by urgency;
  * right — detail for the selected task: its cadence and description, its run
             history, and the selected entry's Markdown notes ("My notes").
"""

from datetime import date

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, Pango  # noqa: E402

from .. import APP_NAME, ICON_NAME, __version__
from ..platform_utils import open_with_text_editor, reveal_in_file_manager
from ..ui_prefs import (SHORTCUTS, STATUS_LABELS, TOOLBAR_TEXT_BESIDE,
                        format_due, sort_tasks_by_due)
from ..workspace import Workspace
from .gtk3_calendar import CalendarWindow
from .gtk3_md_highlight import MarkdownHighlighter
from .gtk3_preferences import PreferencesDialog
from .gtk3_record_dialog import RecordRunDialog
from .gtk3_shortcuts import ShortcutsDialog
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


def _menu_item(label, icon_name=None):
    """A menu item with an optional leading icon, GNOME 2 / MATE style.

    Uses ``Gtk.ImageMenuItem`` (deprecated in GTK 3, but the idiomatic way to
    get icons in menus and what the sibling QDVC apps use), with
    ``set_always_show_image`` so the icon shows even on themes that hide menu
    icons by default. Building the item this way avoids the extra left-hand
    padding a hand-rolled ``Box`` inside a plain ``Gtk.MenuItem`` introduces.
    Falls back to a plain ``Gtk.MenuItem`` if ``ImageMenuItem`` is unavailable.
    """
    if not icon_name:
        item = Gtk.MenuItem(label=label)
        item._label = item.get_child()
        return item
    try:
        item = Gtk.ImageMenuItem(label=label)
        img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
        item.set_image(img)
        item.set_always_show_image(True)
        item._label = item.get_child()
        return item
    except (AttributeError, TypeError):
        return Gtk.MenuItem(label=label)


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

        # Window frame icon (themed name), classic centred placement, and a
        # plain title bar — no Gtk.HeaderBar.
        try:
            self.set_icon_name(ICON_NAME)
        except Exception:  # noqa: BLE001
            pass
        w = config.window
        self.set_default_size(w.get("width", 1000), w.get("height", 680))
        self.set_position(Gtk.WindowPosition.CENTER)
        self.connect("delete-event", self._on_close)

        self.accel_group = Gtk.AccelGroup()
        self.add_accel_group(self.accel_group)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(root)

        root.pack_start(self._build_menubar(), False, False, 0)
        root.pack_start(self._build_toolbar(), False, False, 0)
        root.pack_start(self._build_body(), True, True, 0)

        self.statusbar = Gtk.Statusbar()
        self._sb_ctx = self.statusbar.get_context_id("main")
        root.pack_start(self.statusbar, False, False, 0)

        self._populate_filters()
        self._update_actions_sensitivity()
        self._update_title()
        self._set_status("No workspace open. Use File \u2192 Open Workspace.")
        # Show the empty-state prompt until a workspace is opened (the app
        # calls open_last_workspace_if_any right after show_all, which hides it
        # if a previous workspace is reopened).
        self.info_bar.show()

    # ==================================================================
    # Menubar
    # ==================================================================
    def _accel(self, item, key, mods):
        item.add_accelerator("activate", self.accel_group, key, mods,
                             Gtk.AccelFlags.VISIBLE)

    def _build_menubar(self):
        menubar = Gtk.MenuBar()
        menubar.append(self._file_menu())
        menubar.append(self._edit_menu())
        menubar.append(self._task_menu())
        menubar.append(self._view_menu())
        menubar.append(self._help_menu())
        return menubar

    def _file_menu(self):
        top = Gtk.MenuItem(label="File")
        menu = Gtk.Menu()
        top.set_submenu(menu)

        self.mi_open = _menu_item("Open Workspace\u2026", "document-open")
        self.mi_open.connect("activate", self._on_open_workspace)
        self._accel(self.mi_open, Gdk.KEY_o, Gdk.ModifierType.CONTROL_MASK)
        menu.append(self.mi_open)

        self.mi_close = _menu_item("Close Workspace", "window-close")
        self.mi_close.connect("activate", self._on_close_workspace)
        menu.append(self.mi_close)

        menu.append(Gtk.SeparatorMenuItem())

        self.recent_menu_item = Gtk.MenuItem(label="Recent Workspaces")
        self.recent_submenu = Gtk.Menu()
        self.recent_menu_item.set_submenu(self.recent_submenu)
        menu.append(self.recent_menu_item)
        self._rebuild_recent_menu()

        menu.append(Gtk.SeparatorMenuItem())

        self.mi_reload = _menu_item("Reload Workspace", "view-refresh")
        self.mi_reload.connect("activate", lambda *_: self._reload())
        self._accel(self.mi_reload, Gdk.KEY_r, Gdk.ModifierType.CONTROL_MASK)
        menu.append(self.mi_reload)

        self.mi_reveal = _menu_item("Reveal in File Manager", "folder-open")
        self.mi_reveal.connect("activate", self._on_reveal)
        menu.append(self.mi_reveal)

        menu.append(Gtk.SeparatorMenuItem())

        mi_quit = _menu_item("Quit", "application-exit")
        mi_quit.connect("activate", lambda *_: self.close())
        self._accel(mi_quit, Gdk.KEY_q, Gdk.ModifierType.CONTROL_MASK)
        menu.append(mi_quit)
        return top

    def _edit_menu(self):
        top = Gtk.MenuItem(label="Edit")
        menu = Gtk.Menu()
        top.set_submenu(menu)
        mi_prefs = _menu_item("Preferences\u2026", "preferences-system")
        mi_prefs.connect("activate", self._on_preferences)
        self._accel(mi_prefs, Gdk.KEY_comma, Gdk.ModifierType.CONTROL_MASK)
        menu.append(mi_prefs)
        return top

    def _task_menu(self):
        top = Gtk.MenuItem(label="Task")
        menu = Gtk.Menu()
        top.set_submenu(menu)

        self.mi_add = _menu_item("Add Task\u2026", "list-add")
        self.mi_add.connect("activate", self._on_add_task)
        self._accel(self.mi_add, Gdk.KEY_n, Gdk.ModifierType.CONTROL_MASK)
        menu.append(self.mi_add)

        self.mi_record = _menu_item("Record Run\u2026", "appointment-new")
        self.mi_record.connect("activate", self._on_record_run)
        self._accel(self.mi_record, Gdk.KEY_Return,
                    Gdk.ModifierType.CONTROL_MASK)
        menu.append(self.mi_record)

        self.mi_edit = _menu_item("Edit Task\u2026", "document-edit")
        self.mi_edit.connect("activate", self._on_edit_task)
        self._accel(self.mi_edit, Gdk.KEY_F2, 0)
        menu.append(self.mi_edit)

        self.mi_toggle = _menu_item("Activate / Deactivate")
        self.mi_toggle.connect("activate", self._on_toggle_active)
        menu.append(self.mi_toggle)

        menu.append(Gtk.SeparatorMenuItem())

        self.mi_calendar = _menu_item("Calendar View\u2026", "x-office-calendar")
        self.mi_calendar.connect("activate", self._on_calendar)
        self._accel(self.mi_calendar, Gdk.KEY_k, Gdk.ModifierType.CONTROL_MASK)
        menu.append(self.mi_calendar)

        self.mi_export = _menu_item("Export Schedule to ICS\u2026",
                                    "document-save-as")
        self.mi_export.connect("activate", self._on_export_ics)
        self._accel(self.mi_export, Gdk.KEY_e, Gdk.ModifierType.CONTROL_MASK)
        menu.append(self.mi_export)

        menu.append(Gtk.SeparatorMenuItem())

        self.mi_delete = _menu_item("Delete Task\u2026", "edit-delete")
        self.mi_delete.connect("activate", self._on_delete_task)
        self._accel(self.mi_delete, Gdk.KEY_Delete, 0)
        menu.append(self.mi_delete)
        return top

    def _view_menu(self):
        top = Gtk.MenuItem(label="View")
        menu = Gtk.Menu()
        top.set_submenu(menu)

        self.mi_toggle_sidebar = Gtk.CheckMenuItem(label="Show Filters")
        self.mi_toggle_sidebar.set_active(True)
        self.mi_toggle_sidebar.connect("toggled", self._on_toggle_sidebar)
        self._accel(self.mi_toggle_sidebar, Gdk.KEY_F9, 0)
        menu.append(self.mi_toggle_sidebar)

        self.mi_toggle_detail = Gtk.CheckMenuItem(label="Show Detail Pane")
        self.mi_toggle_detail.set_active(True)
        self.mi_toggle_detail.connect("toggled", self._on_toggle_detail)
        self._accel(self.mi_toggle_detail, Gdk.KEY_F10, 0)
        menu.append(self.mi_toggle_detail)

        menu.append(Gtk.SeparatorMenuItem())

        mi_refresh = _menu_item("Refresh View", "view-refresh")
        mi_refresh.connect("activate", lambda *_: self._refresh_tasks())
        self._accel(mi_refresh, Gdk.KEY_F5, 0)
        menu.append(mi_refresh)
        return top

    def _help_menu(self):
        top = Gtk.MenuItem(label="Help")
        menu = Gtk.Menu()
        top.set_submenu(menu)
        mi_keys = _menu_item("Keyboard Shortcuts",
                             "preferences-desktop-keyboard")
        mi_keys.connect("activate", self._on_shortcuts)
        self._accel(mi_keys, Gdk.KEY_question, Gdk.ModifierType.CONTROL_MASK)
        menu.append(mi_keys)
        mi_about = _menu_item("About", "help-about")
        mi_about.connect("activate", self._on_about)
        menu.append(mi_about)
        return top

    def _rebuild_recent_menu(self):
        for child in self.recent_submenu.get_children():
            self.recent_submenu.remove(child)
        recents = self.config.recent_workspaces
        if not recents:
            empty = Gtk.MenuItem(label="(none)")
            empty.set_sensitive(False)
            self.recent_submenu.append(empty)
        else:
            for path in recents:
                mi = Gtk.MenuItem(label=path)
                mi.connect("activate", lambda _w, p=path: self.open_path(p))
                self.recent_submenu.append(mi)
        self.recent_submenu.show_all()

    # ==================================================================
    # Toolbar
    # ==================================================================
    def _build_toolbar(self):
        tb = Gtk.Toolbar()
        self.toolbar = tb

        self.tb_open = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("document-open",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Open")
        self.tb_open.set_tooltip_text("Open or create a workspace (Ctrl+O)")
        self.tb_open.connect("clicked", self._on_open_workspace)
        tb.insert(self.tb_open, -1)

        tb.insert(Gtk.SeparatorToolItem(), -1)

        self.tb_add = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("list-add",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Add Task")
        self.tb_add.set_tooltip_text("Add a task (Ctrl+N)")
        self.tb_add.connect("clicked", self._on_add_task)
        tb.insert(self.tb_add, -1)

        self.tb_record = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("appointment-new",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Record Run")
        self.tb_record.set_tooltip_text("Record a run of the selected task "
                                        "(Ctrl+Enter)")
        self.tb_record.connect("clicked", self._on_record_run)
        tb.insert(self.tb_record, -1)

        self.tb_edit = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("document-edit",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Edit")
        self.tb_edit.set_tooltip_text("Edit the selected task (F2)")
        self.tb_edit.connect("clicked", self._on_edit_task)
        tb.insert(self.tb_edit, -1)

        tb.insert(Gtk.SeparatorToolItem(), -1)

        self.tb_calendar = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("x-office-calendar",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Calendar")
        self.tb_calendar.set_tooltip_text("Open the calendar view (Ctrl+K)")
        self.tb_calendar.connect("clicked", self._on_calendar)
        tb.insert(self.tb_calendar, -1)

        self.tb_reload = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("view-refresh",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Reload")
        self.tb_reload.set_tooltip_text("Reload the workspace from disk "
                                        "(Ctrl+R)")
        self.tb_reload.connect("clicked", lambda *_: self._reload())
        tb.insert(self.tb_reload, -1)

        self._apply_toolbar_style()
        return tb

    def _toolbar_style_enum(self):
        """Map the stored preference to a Gtk.ToolbarStyle.

        BOTH_HORIZ shows the label beside the icon; BOTH shows it underneath.
        """
        if self.config.toolbar_style == TOOLBAR_TEXT_BESIDE:
            return Gtk.ToolbarStyle.BOTH_HORIZ
        return Gtk.ToolbarStyle.BOTH

    def _apply_toolbar_style(self):
        """(Re)apply the toolbar text placement from the current preference."""
        self.toolbar.set_style(self._toolbar_style_enum())

    # ==================================================================
    # Body: three-pane work area
    # ==================================================================
    def _build_body(self):
        # Empty-state / workspace prompt
        self.body_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        self.info_bar = Gtk.InfoBar()
        self.info_bar.set_message_type(Gtk.MessageType.INFO)
        self.info_label = Gtk.Label(
            label="No workspace open. Use File \u2192 Open Workspace to "
                  "choose a folder.")
        self.info_bar.get_content_area().pack_start(
            self.info_label, False, False, 0)
        self.info_bar.set_no_show_all(True)
        self.body_box.pack_start(self.info_bar, False, False, 0)

        self.paned_outer = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.body_box.pack_start(self.paned_outer, True, True, 0)

        # --- pane 1: filters ---
        self.filter_store = Gtk.ListStore(str, str)  # filter_id, label
        self.filter_view = Gtk.TreeView(model=self.filter_store)
        self.filter_view.set_headers_visible(False)
        col = Gtk.TreeViewColumn("", Gtk.CellRendererText(), text=1)
        self.filter_view.append_column(col)
        self.filter_view.get_selection().connect(
            "changed", self._on_filter_selected)
        self.filter_scroll = Gtk.ScrolledWindow()
        self.filter_scroll.set_policy(Gtk.PolicyType.NEVER,
                                      Gtk.PolicyType.AUTOMATIC)
        self.filter_scroll.set_shadow_type(Gtk.ShadowType.IN)
        self.filter_scroll.set_min_content_width(190)
        self.filter_scroll.add(self.filter_view)
        self.paned_outer.pack1(self.filter_scroll, False, False)

        self.paned_inner = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.paned_outer.pack2(self.paned_inner, True, False)

        # --- pane 2: task table ---
        # columns: task_id, title, cadence, last_run, next_due, status, color
        self.task_store = Gtk.ListStore(str, str, str, str, str, str, str)
        self.task_view = Gtk.TreeView(model=self.task_store)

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
        t_scroll.set_shadow_type(Gtk.ShadowType.IN)
        t_scroll.add(self.task_view)
        t_scroll.set_min_content_width(420)
        self.paned_inner.pack1(t_scroll, True, False)

        # --- pane 3: detail ---
        self.detail_pane = self._build_detail_pane()
        self.paned_inner.pack2(self.detail_pane, False, False)

        return self.body_box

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
        h_scroll.set_shadow_type(Gtk.ShadowType.IN)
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

        return box

    # ==================================================================
    # Workspace lifecycle
    # ==================================================================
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
        self._rebuild_recent_menu()
        self.info_bar.hide()
        self._populate_filters()
        self._refresh_tasks()
        self._update_actions_sensitivity()
        self._update_title()
        self._set_status(
            f"Opened {path} \u2014 {len(ws.all_tasks())} task(s).")

    def _reload(self):
        if self.workspace:
            self.workspace.load()
            self._populate_filters()
            self._refresh_tasks()
            self._set_status("Workspace reloaded from disk.")

    def _on_open_workspace(self, _w):
        dlg = Gtk.FileChooserDialog(
            title="Open Workspace Folder", parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                        "_Open", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            self.open_path(dlg.get_filename())
        dlg.destroy()

    def _on_close_workspace(self, _w):
        self.workspace = None
        self.selected_task = None
        self.selected_entry = None
        self.task_store.clear()
        self.history_store.clear()
        self._populate_filters()
        self._clear_detail()
        self.info_bar.show()
        self._update_actions_sensitivity()
        self._update_title()
        self._set_status("Workspace closed.")

    def _on_reveal(self, _w):
        if self.workspace:
            reveal_in_file_manager(str(self.workspace.root))

    # ==================================================================
    # Filters (left pane)
    # ==================================================================
    def _populate_filters(self):
        prev = self.current_filter
        self.filter_store.clear()
        tasks = self.workspace.all_tasks() if self.workspace else []
        today = date.today()
        soon = self.config.upcoming_horizon_days

        n_all = len(tasks)
        n_over = sum(1 for t in tasks
                     if t.status(today, soon) in ("overdue", "due"))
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

    # ==================================================================
    # Task table (middle pane)
    # ==================================================================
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
            self._update_actions_sensitivity()
            return
        self.selected_task = self._task_by_id(model.get_value(it, 0))
        self._show_detail(self.selected_task)
        self._update_actions_sensitivity()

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

    # ==================================================================
    # Detail pane (right)
    # ==================================================================
    def _clear_detail(self):
        self.selected_task = None
        self.selected_entry = None
        self.detail_title.set_text("")
        self.detail_meta.set_text("Select a task to see its details.")
        self.history_store.clear()
        self._load_notes(None)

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
        self._set_status("Notes saved.")

    def _on_open_entry_external(self, _btn):
        if self.selected_entry:
            open_with_text_editor(self.selected_entry.md_path)

    # ==================================================================
    # Task actions
    # ==================================================================
    def _on_add_task(self, _w):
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
            self._set_status(f"Added task \u201c{task.title}\u201d.")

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
            self._set_status(f"Updated task \u201c{t.title}\u201d.")

    def _on_toggle_active(self, _w):
        if not self.selected_task:
            return
        t = self.selected_task
        self.workspace.set_task_active(t.task_id, not t.active)
        self._populate_filters()
        self._refresh_tasks()
        self._show_detail(t)
        self._set_status(
            f"{'Activated' if t.active else 'Deactivated'} "
            f"\u201c{t.title}\u201d.")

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
            self._set_status(f"Deleted task \u201c{t.title}\u201d.")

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
            self._set_status(
                f"Recorded run of \u201c{self.selected_task.title}\u201d "
                f"on {data['run_date'].isoformat()}.")

    # ==================================================================
    # Calendar & ICS export
    # ==================================================================
    def _on_calendar(self, _w):
        if not self.workspace:
            return
        win = CalendarWindow(self, self.workspace, self.config)
        win.show_all()
        win.present()

    def _on_export_ics(self, _w):
        if not self.workspace:
            return
        from datetime import date
        from .. import ics
        from ..project import project_all
        dlg = Gtk.FileChooserDialog(
            title="Export Schedule to ICS", parent=self,
            action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                        "_Save", Gtk.ResponseType.OK)
        dlg.set_current_name(f"{self.workspace.root.name}-schedule.ics")
        dlg.set_do_overwrite_confirmation(True)
        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            if not path.lower().endswith(".ics"):
                path += ".ics"
            today = date.today()
            start = today.replace(day=1)
            end = today.replace(year=today.year + 1)
            occ = project_all(self.workspace.all_tasks(), start, end)
            try:
                ics.write_calendar(path, occ,
                                   calendar_name=self.workspace.root.name)
                self._set_status(
                    f"Exported {len(occ)} occurrence(s) to {path}.")
            except OSError as exc:
                self._warn(f"Could not write the ICS file: {exc}")
        dlg.destroy()

    def _on_shortcuts(self, _w):
        dlg = ShortcutsDialog(self)
        dlg.run()
        dlg.destroy()

    # ==================================================================
    # View toggles
    # ==================================================================
    def _on_toggle_sidebar(self, item):
        self.filter_scroll.set_visible(item.get_active())

    def _on_toggle_detail(self, item):
        self.detail_pane.set_visible(item.get_active())

    # ==================================================================
    # Misc
    # ==================================================================
    def _on_preferences(self, _w):
        dlg = PreferencesDialog(self, self.config)
        dlg.run()
        dlg.destroy()
        self._apply_toolbar_style()
        self._populate_filters()
        self._refresh_tasks()

    def _on_about(self, _w):
        about = Gtk.AboutDialog(transient_for=self, modal=True)
        about.set_program_name(APP_NAME)
        about.set_version(__version__)
        about.set_comments(
            "A digital logbook for equipment maintenance and recurring tasks.")
        about.set_logo_icon_name(ICON_NAME)
        about.run()
        about.destroy()

    def _warn(self, message):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True,
                                message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.OK, text=message)
        dlg.run()
        dlg.destroy()

    def _update_actions_sensitivity(self):
        has_ws = self.workspace is not None
        has_task = self.selected_task is not None
        for w in (self.mi_close, self.mi_reload, self.mi_reveal, self.mi_add,
                  self.mi_calendar, self.mi_export, self.tb_add,
                  self.tb_reload, self.tb_calendar):
            w.set_sensitive(has_ws)
        for w in (self.mi_record, self.mi_edit, self.mi_toggle, self.mi_delete,
                  self.tb_record, self.tb_edit):
            w.set_sensitive(has_ws and has_task)

    def _update_title(self):
        if self.workspace:
            self.set_title(f"{APP_NAME} \u2014 {self.workspace.root.name}")
        else:
            self.set_title(APP_NAME)

    def _set_status(self, text):
        self.statusbar.pop(self._sb_ctx)
        self.statusbar.push(self._sb_ctx, text)

    def _on_close(self, _w, _e):
        alloc = self.get_allocation()
        self.config.window["width"] = alloc.width
        self.config.window["height"] = alloc.height
        self.config.save()
        return False
