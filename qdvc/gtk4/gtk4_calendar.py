"""GTK4 / libadwaita calendar view: past and upcoming task runs by month.

An ``Adw.Window`` with month-navigation buttons in the header bar, a
``Gtk.Calendar`` showing the selected month with occurrence days marked, and a
list of that month's occurrences (recorded runs and projected due dates). The
header also offers ICS export of the projected schedule.
"""

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gio, GObject, Gtk  # noqa: E402

from .. import ics
from ..project import (add_month, month_bounds, occurrences_by_day,
                       project_all)


class _Row(GObject.Object):
    __gtype_name__ = "QdvcLogbookCalRow"

    def __init__(self, when, mark, title, note):
        super().__init__()
        self.when = when
        self.mark = mark
        self.title = title
        self.note = note


class CalendarWindow(Adw.Window):
    def __init__(self, parent, workspace, config):
        super().__init__(transient_for=parent, modal=False,
                         title="Calendar")
        self.workspace = workspace
        self.config = config
        self.set_default_size(760, 560)
        self._month = date.today().replace(day=1)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        prev_btn = Gtk.Button(icon_name="go-previous-symbolic")
        prev_btn.set_tooltip_text("Previous month")
        prev_btn.connect("clicked", lambda *_: self._step(-1))
        header.pack_start(prev_btn)

        today_btn = Gtk.Button(label="Today")
        today_btn.connect("clicked", lambda *_: self._go_today())
        header.pack_start(today_btn)

        next_btn = Gtk.Button(icon_name="go-next-symbolic")
        next_btn.set_tooltip_text("Next month")
        next_btn.connect("clicked", lambda *_: self._step(1))
        header.pack_start(next_btn)

        export_btn = Gtk.Button(icon_name="document-save-as-symbolic")
        export_btn.set_tooltip_text("Export the projected schedule to ICS")
        export_btn.connect("clicked", self._on_export)
        header.pack_end(export_btn)

        toolbar.add_top_bar(header)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=340)

        # Left: calendar + legend.
        cal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(cal_box, f"set_margin_{m}")(12)
        self.calendar = Gtk.Calendar()
        self.calendar.connect("prev-month", self._on_cal_nav)
        self.calendar.connect("next-month", self._on_cal_nav)
        self.calendar.connect("prev-year", self._on_cal_nav)
        self.calendar.connect("next-year", self._on_cal_nav)
        cal_box.append(self.calendar)
        legend = Gtk.Label(xalign=0)
        legend.set_markup(
            "<small>Marked days have occurrences. "
            "\u2713 recorded \u00b7 \u25cb due</small>")
        cal_box.append(legend)
        paned.set_start_child(cal_box)

        # Right: month label + occurrence list.
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("top", "bottom", "start", "end"):
            getattr(list_box, f"set_margin_{m}")(12)
        self.month_label = Gtk.Label(xalign=0)
        self.month_label.add_css_class("title-4")
        list_box.append(self.month_label)

        self.store = Gio.ListStore(item_type=_Row)
        selection = Gtk.NoSelection(model=self.store)
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._row_setup)
        factory.connect("bind", self._row_bind)
        self.list = Gtk.ListView(model=selection, factory=factory)
        scroller = Gtk.ScrolledWindow(child=self.list, vexpand=True)
        scroller.add_css_class("card")
        list_box.append(scroller)
        paned.set_end_child(list_box)

        toolbar.set_content(paned)
        self.set_content(toolbar)
        self._refresh()

    # --- list factory ----------------------------------------------------
    def _row_setup(self, _f, item):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                      margin_start=8, margin_end=8, margin_top=4,
                      margin_bottom=4)
        when = Gtk.Label(xalign=0)
        when.add_css_class("monospace")
        mark = Gtk.Label(xalign=0)
        title = Gtk.Label(xalign=0)
        title.set_hexpand(True)
        note = Gtk.Label(xalign=0)
        note.add_css_class("dim-label")
        note.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        for w in (when, mark, title, note):
            box.append(w)
        box._when, box._mark, box._title, box._note = when, mark, title, note
        item.set_child(box)

    def _row_bind(self, _f, item):
        row = item.get_item()
        box = item.get_child()
        box._when.set_text(row.when)
        box._mark.set_text(row.mark)
        box._title.set_text(row.title)
        box._note.set_text(row.note)

    # --- navigation ------------------------------------------------------
    def _step(self, delta):
        self._month = add_month(self._month, delta)
        self._select_month_on_calendar()
        self._refresh()

    def _go_today(self):
        self._month = date.today().replace(day=1)
        self._select_month_on_calendar()
        self._refresh()

    def _select_month_on_calendar(self):
        gd = GLib.DateTime.new_local(self._month.year, self._month.month,
                                     1, 0, 0, 0)
        self.calendar.select_day(gd)

    def _on_cal_nav(self, cal):
        gd = cal.get_date()
        self._month = date(gd.get_year(), gd.get_month(), 1)
        self._refresh()

    # --- data ------------------------------------------------------------
    def _month_occurrences(self):
        start, end = month_bounds(self._month)
        return project_all(self.workspace.all_tasks(), start, end)

    def _refresh(self):
        occ = self._month_occurrences()
        by_day = occurrences_by_day(occ)

        self.calendar.clear_marks()
        for d in by_day:
            if d.month == self._month.month and d.year == self._month.year:
                self.calendar.mark_day(d.day)

        self.month_label.set_text(self._month.strftime("%B %Y"))

        self.store.remove_all()
        for o in occ:
            mark = "\u2713" if o.kind == "history" else "\u25cb"
            self.store.append(_Row(o.on.isoformat(), mark, o.title, o.summary))

    # --- export ----------------------------------------------------------
    def _on_export(self, _btn):
        dlg = Gtk.FileDialog()
        dlg.set_title("Export Schedule to ICS")
        dlg.set_initial_name(f"{self.workspace.root.name}-schedule.ics")
        dlg.save(self, None, self._on_export_done)

    def _on_export_done(self, dlg, result):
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
