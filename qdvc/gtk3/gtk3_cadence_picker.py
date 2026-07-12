"""A GTK3 composite widget for building/editing a cadence spec.

Presents the three cadence families (interval / day-of-month / weekday) and
returns a normalised spec dict via :meth:`get_spec`.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ..cadence import normalise_spec
from ..ui_prefs import (KIND_OPTIONS, UNIT_OPTIONS, monthly_day_options,
                        weekday_options)


class CadencePicker(Gtk.Box):
    """A vertical box that edits a cadence spec."""

    def __init__(self, spec: dict | None = None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        spec = normalise_spec(spec)

        # Kind chooser
        self.kind_combo = Gtk.ComboBoxText()
        for kid, label in KIND_OPTIONS:
            self.kind_combo.append(kid, label)
        self.kind_combo.set_active_id(spec["kind"])
        self.kind_combo.connect("changed", self._on_kind_changed)
        self.pack_start(self.kind_combo, False, False, 0)

        # --- interval row: [spin] [unit combo] ---
        self.interval_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                    spacing=6)
        self.every_spin = Gtk.SpinButton.new_with_range(1, 365, 1)
        self.every_spin.set_value(spec.get("every", 1))
        self.unit_combo = Gtk.ComboBoxText()
        for uid, label in UNIT_OPTIONS:
            self.unit_combo.append(uid, label)
        self.unit_combo.set_active_id(spec.get("unit", "weeks"))
        self.interval_row.pack_start(Gtk.Label(label="Every"), False, False, 0)
        self.interval_row.pack_start(self.every_spin, False, False, 0)
        self.interval_row.pack_start(self.unit_combo, False, False, 0)
        self.pack_start(self.interval_row, False, False, 0)

        # --- monthly-day row ---
        self.monthly_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                   spacing=6)
        self.day_combo = Gtk.ComboBoxText()
        for value, label in monthly_day_options():
            self.day_combo.append(str(value), label)
        self.day_combo.set_active_id(str(spec.get("day", 1)))
        self.monthly_row.pack_start(Gtk.Label(label="On the"), False, False, 0)
        self.monthly_row.pack_start(self.day_combo, False, False, 0)
        self.pack_start(self.monthly_row, False, False, 0)

        # --- weekday row ---
        self.weekday_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                   spacing=6)
        self.weekday_combo = Gtk.ComboBoxText()
        for value, label in weekday_options():
            self.weekday_combo.append(str(value), label)
        self.weekday_combo.set_active_id(str(spec.get("weekday", 0)))
        self.weekday_row.pack_start(Gtk.Label(label="Every"), False, False, 0)
        self.weekday_row.pack_start(self.weekday_combo, False, False, 0)
        self.pack_start(self.weekday_row, False, False, 0)

        self._sync_visibility()

    def _on_kind_changed(self, _combo):
        self._sync_visibility()

    def _sync_visibility(self):
        kind = self.kind_combo.get_active_id()
        self.interval_row.set_visible(kind == "interval")
        self.monthly_row.set_visible(kind == "monthly_day")
        self.weekday_row.set_visible(kind == "weekday")

    def get_spec(self) -> dict:
        kind = self.kind_combo.get_active_id()
        if kind == "interval":
            spec = {"kind": "interval",
                    "every": int(self.every_spin.get_value()),
                    "unit": self.unit_combo.get_active_id()}
        elif kind == "monthly_day":
            spec = {"kind": "monthly_day",
                    "day": int(self.day_combo.get_active_id())}
        else:
            spec = {"kind": "weekday",
                    "weekday": int(self.weekday_combo.get_active_id())}
        return normalise_spec(spec)
