"""A GTK3 date-picker widget: a read-only entry with a calendar popover.

Replaces free-text ``YYYY-MM-DD`` entry with a proper picker while still
exposing the chosen value as a ``datetime.date`` via :meth:`get_date`. The entry
shows the ISO date; clicking the button drops down a ``Gtk.Calendar``.
"""

from datetime import date

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


class DatePicker(Gtk.Box):
    """Entry + button that pops up a Gtk.Calendar."""

    def __init__(self, value: date | None = None, allow_empty: bool = False):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._allow_empty = allow_empty
        self._date = value

        self.entry = Gtk.Entry()
        self.entry.set_width_chars(12)
        self.entry.set_editable(False)
        self.entry.set_can_focus(False)
        self.pack_start(self.entry, True, True, 0)

        self.button = Gtk.Button.new_from_icon_name(
            "x-office-calendar", Gtk.IconSize.BUTTON)
        self.button.set_tooltip_text("Pick a date")
        self.button.connect("clicked", self._on_button)
        self.pack_start(self.button, False, False, 0)

        if allow_empty:
            self.clear_button = Gtk.Button.new_from_icon_name(
                "edit-clear", Gtk.IconSize.BUTTON)
            self.clear_button.set_tooltip_text("Clear the date")
            self.clear_button.connect("clicked", lambda *_: self.set_date(None))
            self.pack_start(self.clear_button, False, False, 0)

        self._popover = None
        self._sync_entry()

    def _sync_entry(self):
        self.entry.set_text(self._date.isoformat() if self._date else "")

    def _on_button(self, _btn):
        pop = Gtk.Popover.new(self.button)
        pop.set_position(Gtk.PositionType.BOTTOM)
        cal = Gtk.Calendar()
        d = self._date or date.today()
        cal.select_month(d.month - 1, d.year)  # month is 0-based
        cal.select_day(d.day)
        cal.connect("day-selected-double-click", self._on_pick, pop, cal)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_border_width(6)
        box.pack_start(cal, True, True, 0)
        ok = Gtk.Button(label="Select")
        ok.connect("clicked", self._on_pick, pop, cal)
        box.pack_start(ok, False, False, 0)
        box.show_all()
        pop.add(box)
        self._popover = pop
        pop.popup()

    def _on_pick(self, _w, pop, cal):
        year, month, day = cal.get_date()  # month is 0-based
        self._date = date(year, month + 1, day)
        self._sync_entry()
        pop.popdown()

    # --- public API ------------------------------------------------------
    def get_date(self) -> date | None:
        return self._date

    def set_date(self, value: date | None):
        self._date = value
        self._sync_entry()
