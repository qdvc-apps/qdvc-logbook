"""GTK3 calendar view: visualise past and upcoming task runs by month.

Shows a ``Gtk.Calendar`` for the chosen month with days that have occurrences
marked, alongside a list of the occurrences in that month (recorded runs and
projected due dates). A toolbar lets the user step months and export the whole
projected schedule to an ICS file.
"""

from datetime import date

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

from .. import ics
from ..project import (add_month, month_bounds, occurrences_by_day,
                       project_all)


class CalendarWindow(Gtk.Window):
    def __init__(self, parent, workspace, config):
        super().__init__(title="Calendar \u2014 QDVC Logbook")
        self.set_transient_for(parent)
        self.workspace = workspace
        self.config = config
        self.set_default_size(720, 520)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self._month = date.today().replace(day=1)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(root)
        root.pack_start(self._build_toolbar(), False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        root.pack_start(paned, True, True, 0)

        # Left: the month calendar.
        cal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cal_box.set_border_width(8)
        self.calendar = Gtk.Calendar()
        self.calendar.set_display_options(
            Gtk.CalendarDisplayOptions.SHOW_HEADING
            | Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES)
        self.calendar.connect("day-selected", self._on_day_selected)
        self.calendar.connect("month-changed", self._on_month_changed)
        cal_box.pack_start(self.calendar, False, False, 0)

        legend = Gtk.Label()
        legend.set_markup(
            "<small>Marked days have occurrences. "
            "\u2713 recorded \u00b7 \u25cb due</small>")
        legend.set_halign(Gtk.Align.START)
        cal_box.pack_start(legend, False, False, 0)
        paned.pack1(cal_box, False, False)

        # Right: occurrence list for the current month.
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        list_box.set_border_width(8)
        self.month_label = Gtk.Label(xalign=0)
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        self.month_label.set_attributes(attrs)
        list_box.pack_start(self.month_label, False, False, 0)

        # columns: date, mark, title, note
        self.store = Gtk.ListStore(str, str, str, str)
        self.view = Gtk.TreeView(model=self.store)
        for title, idx, expand in (("Date", 0, False), ("", 1, False),
                                    ("Task", 2, True), ("Note", 3, True)):
            r = Gtk.CellRendererText()
            r.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(title, r, text=idx)
            col.set_resizable(True)
            col.set_expand(expand)
            self.view.append_column(col)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.IN)
        scroller.add(self.view)
        list_box.pack_start(scroller, True, True, 0)
        paned.pack2(list_box, True, False)

        self._refresh()

    def _build_toolbar(self):
        tb = Gtk.Toolbar()
        tb.set_style(Gtk.ToolbarStyle.BOTH_HORIZ)

        prev_btn = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("go-previous",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Previous")
        prev_btn.set_tooltip_text("Previous month")
        prev_btn.connect("clicked", lambda *_: self._step_month(-1))
        tb.insert(prev_btn, -1)

        today_btn = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("go-home",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Today")
        today_btn.set_tooltip_text("Jump to the current month")
        today_btn.connect("clicked", lambda *_: self._go_today())
        tb.insert(today_btn, -1)

        next_btn = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("go-next",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Next")
        next_btn.set_tooltip_text("Next month")
        next_btn.connect("clicked", lambda *_: self._step_month(1))
        tb.insert(next_btn, -1)

        tb.insert(Gtk.SeparatorToolItem(), -1)

        export_btn = Gtk.ToolButton.new(
            Gtk.Image.new_from_icon_name("document-save-as",
                                         Gtk.IconSize.LARGE_TOOLBAR),
            "Export ICS")
        export_btn.set_tooltip_text("Export the projected schedule to ICS")
        export_btn.connect("clicked", self._on_export)
        tb.insert(export_btn, -1)
        return tb

    # --- navigation ------------------------------------------------------
    def _step_month(self, delta):
        self._month = add_month(self._month, delta)
        self.calendar.select_month(self._month.month - 1, self._month.year)
        self._refresh()

    def _go_today(self):
        self._month = date.today().replace(day=1)
        self.calendar.select_month(self._month.month - 1, self._month.year)
        self._refresh()

    def _on_month_changed(self, cal):
        year, month, _day = cal.get_date()
        self._month = date(year, month + 1, 1)
        self._refresh()

    def _on_day_selected(self, _cal):
        pass  # selection is informational; the list already shows the month

    # --- data ------------------------------------------------------------
    def _month_occurrences(self):
        start, end = month_bounds(self._month)
        return project_all(self.workspace.all_tasks(), start, end)

    def _refresh(self):
        start, end = month_bounds(self._month)
        occ = self._month_occurrences()
        by_day = occurrences_by_day(occ)

        # Mark days on the calendar.
        self.calendar.clear_marks()
        for d in by_day:
            if d.month == self._month.month and d.year == self._month.year:
                self.calendar.mark_day(d.day)

        self.month_label.set_text(self._month.strftime("%B %Y"))

        self.store.clear()
        for o in occ:
            mark = "\u2713" if o.kind == "history" else "\u25cb"
            self.store.append([o.on.isoformat(), mark, o.title, o.summary])

    # --- export ----------------------------------------------------------
    def _on_export(self, _btn):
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
            except OSError:
                pass
        dlg.destroy()
