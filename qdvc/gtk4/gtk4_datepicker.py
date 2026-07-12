"""A GTK4 date-picker widget: a button showing the date with a calendar popover.

Exposes the chosen value as a ``datetime.date`` via :meth:`get_date`. Clicking
the button opens a ``Gtk.Calendar`` in a popover; picking a day updates the
label. Mirrors the GTK3 ``DatePicker`` API (``get_date`` / ``set_date``) so the
dialogs can treat them alike.
"""

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402


class DatePicker(Gtk.Box):
    def __init__(self, value: date | None = None, allow_empty: bool = False):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._allow_empty = allow_empty
        self._date = value

        self.button = Gtk.MenuButton()
        self.button.set_icon_name("x-office-calendar-symbolic")
        self.button.set_always_show_arrow(True)
        self.append(self.button)

        self.label = Gtk.Label(xalign=0)
        self.label.set_hexpand(True)
        self.append(self.label)

        if allow_empty:
            clear = Gtk.Button.new_from_icon_name("edit-clear-symbolic")
            clear.set_tooltip_text("Clear the date")
            clear.connect("clicked", lambda *_: self.set_date(None))
            self.append(clear)

        self.popover = Gtk.Popover()
        cal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.calendar = Gtk.Calendar()
        self.calendar.connect("day-selected", self._on_day_selected)
        cal_box.append(self.calendar)
        self.popover.set_child(cal_box)
        self.button.set_popover(self.popover)

        self._syncing = False
        self._sync()

    def _sync(self):
        self.label.set_text(self._date.isoformat() if self._date else "\u2014")
        if self._date:
            self._syncing = True
            gd = GLib.DateTime.new_local(self._date.year, self._date.month,
                                         self._date.day, 0, 0, 0)
            self.calendar.select_day(gd)
            self._syncing = False

    def _on_day_selected(self, cal):
        if self._syncing:
            return
        gd = cal.get_date()
        self._date = date(gd.get_year(), gd.get_month(),
                          gd.get_day_of_month())
        self.label.set_text(self._date.isoformat())

    # --- public API ------------------------------------------------------
    def get_date(self) -> date | None:
        return self._date

    def set_date(self, value: date | None):
        self._date = value
        self._sync()
