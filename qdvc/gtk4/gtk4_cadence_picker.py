"""A GTK4 / libadwaita cadence picker built from Adw preference rows."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..cadence import normalise_spec
from ..ui_prefs import (KIND_OPTIONS, UNIT_OPTIONS, monthly_day_options,
                        weekday_options)


def _string_list(labels):
    sl = Gtk.StringList()
    for lbl in labels:
        sl.append(lbl)
    return sl


class CadencePicker(Adw.PreferencesGroup):
    """A preferences group that edits a cadence spec."""

    def __init__(self, spec: dict | None = None):
        super().__init__()
        self.set_title("Cadence")
        spec = normalise_spec(spec)

        self._kind_ids = [k for k, _ in KIND_OPTIONS]
        self.kind_row = Adw.ComboRow(title="Recurs")
        self.kind_row.set_model(_string_list([lbl for _, lbl in KIND_OPTIONS]))
        self.kind_row.set_selected(self._kind_ids.index(spec["kind"]))
        self.kind_row.connect("notify::selected", self._on_kind_changed)
        self.add(self.kind_row)

        # interval: N (spin) + unit (combo)
        self.every_row = Adw.SpinRow.new_with_range(1, 365, 1)
        self.every_row.set_title("Every (count)")
        self.every_row.set_value(spec.get("every", 1))
        self.add(self.every_row)

        self._unit_ids = [u for u, _ in UNIT_OPTIONS]
        self.unit_row = Adw.ComboRow(title="Unit")
        self.unit_row.set_model(_string_list([lbl for _, lbl in UNIT_OPTIONS]))
        self.unit_row.set_selected(
            self._unit_ids.index(spec.get("unit", "weeks")))
        self.add(self.unit_row)

        # monthly day
        self._day_values = [v for v, _ in monthly_day_options()]
        self.day_row = Adw.ComboRow(title="Day of month")
        self.day_row.set_model(
            _string_list([lbl for _, lbl in monthly_day_options()]))
        day = spec.get("day", 1)
        self.day_row.set_selected(
            self._day_values.index(day) if day in self._day_values else 0)
        self.add(self.day_row)

        # weekday
        self._weekday_values = [v for v, _ in weekday_options()]
        self.weekday_row = Adw.ComboRow(title="Weekday")
        self.weekday_row.set_model(
            _string_list([lbl for _, lbl in weekday_options()]))
        self.weekday_row.set_selected(spec.get("weekday", 0))
        self.add(self.weekday_row)

        self._sync_visibility()

    def _on_kind_changed(self, *_a):
        self._sync_visibility()

    def _current_kind(self):
        return self._kind_ids[self.kind_row.get_selected()]

    def _sync_visibility(self):
        kind = self._current_kind()
        self.every_row.set_visible(kind == "interval")
        self.unit_row.set_visible(kind == "interval")
        self.day_row.set_visible(kind == "monthly_day")
        self.weekday_row.set_visible(kind == "weekday")

    def get_spec(self) -> dict:
        kind = self._current_kind()
        if kind == "interval":
            spec = {"kind": "interval",
                    "every": int(self.every_row.get_value()),
                    "unit": self._unit_ids[self.unit_row.get_selected()]}
        elif kind == "monthly_day":
            spec = {"kind": "monthly_day",
                    "day": self._day_values[self.day_row.get_selected()]}
        else:
            spec = {"kind": "weekday",
                    "weekday": self._weekday_values[
                        self.weekday_row.get_selected()]}
        return normalise_spec(spec)
