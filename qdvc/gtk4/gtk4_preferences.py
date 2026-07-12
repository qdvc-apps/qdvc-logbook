"""GTK4 / libadwaita Preferences window."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402


class PreferencesWindow(Adw.PreferencesWindow):
    def __init__(self, parent, config, on_changed=None):
        super().__init__(transient_for=parent, modal=True)
        self.config = config
        self.on_changed = on_changed
        self.set_title("Preferences")

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Interface")

        self._backend_ids = ["gtk3", "gtk4"]
        self.backend_row = Adw.ComboRow(title="Interface",
                                        subtitle="Takes effect on next launch")
        model = Gtk.StringList()
        model.append("GTK 3 (classic)")
        model.append("GTK 4 / libadwaita (modern)")
        self.backend_row.set_model(model)
        self.backend_row.set_selected(
            self._backend_ids.index(config.ui_backend))
        self.backend_row.connect("notify::selected", self._on_backend)
        group.add(self.backend_row)

        self.horizon_row = Adw.SpinRow.new_with_range(1, 120, 1)
        self.horizon_row.set_title("\u201cDue soon\u201d horizon (days)")
        self.horizon_row.set_value(config.upcoming_horizon_days)
        self.horizon_row.connect("notify::value", self._on_horizon)
        group.add(self.horizon_row)

        page.add(group)
        self.add(page)

    def _on_backend(self, *_a):
        self.config.ui_backend = self._backend_ids[
            self.backend_row.get_selected()]
        self.config.save()

    def _on_horizon(self, *_a):
        self.config.upcoming_horizon_days = int(self.horizon_row.get_value())
        self.config.save()
        if self.on_changed:
            self.on_changed()
