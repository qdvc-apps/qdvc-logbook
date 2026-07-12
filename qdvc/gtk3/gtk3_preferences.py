"""GTK3 Preferences dialog.

Lets the user switch the UI backend (GTK3 / GTK4 / libadwaita) — which takes
effect on the next launch, since the toolkit is chosen before any GTK is
imported — and set the "due soon" horizon.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


class PreferencesDialog(Gtk.Dialog):
    def __init__(self, parent, config):
        super().__init__(title="Preferences", transient_for=parent, modal=True)
        self.config = config
        self.add_button("_Close", Gtk.ResponseType.CLOSE)
        self.set_default_size(420, -1)

        box = self.get_content_area()
        box.set_border_width(12)
        grid = Gtk.Grid(row_spacing=10, column_spacing=10)
        box.pack_start(grid, True, True, 0)

        def right(text):
            lbl = Gtk.Label(label=text)
            lbl.set_halign(Gtk.Align.END)
            return lbl

        # UI backend
        grid.attach(right("Interface (needs restart):"), 0, 0, 1, 1)
        self.backend_combo = Gtk.ComboBoxText()
        self._backends = [("gtk3", "GTK 3 (classic)"),
                          ("gtk4", "GTK 4 / libadwaita (modern)")]
        for bid, label in self._backends:
            self.backend_combo.append(bid, label)
        self.backend_combo.set_active_id(config.ui_backend)
        self.backend_combo.set_tooltip_text(
            "Changing the interface takes effect the next time you launch "
            "QDVC Logbook.")
        self.backend_combo.connect("changed", self._on_backend_changed)
        grid.attach(self.backend_combo, 1, 0, 1, 1)

        # Due-soon horizon
        grid.attach(right("\u201cDue soon\u201d horizon (days):"), 0, 1, 1, 1)
        self.horizon_spin = Gtk.SpinButton.new_with_range(1, 120, 1)
        self.horizon_spin.set_value(config.upcoming_horizon_days)
        self.horizon_spin.connect("value-changed", self._on_horizon_changed)
        grid.attach(self.horizon_spin, 1, 1, 1, 1)

        self.show_all()

    def _on_backend_changed(self, combo):
        self.config.ui_backend = combo.get_active_id()
        self.config.save()

    def _on_horizon_changed(self, spin):
        self.config.upcoming_horizon_days = int(spin.get_value())
        self.config.save()
