"""QDVC Logbook — GTK4 / libadwaita application entry point.

Idiomatic GNOME entry point: an ``Adw.Application`` owns the application id, the
window lifecycle, accelerators, and the main loop, and initialises libadwaita
styling. The window is built in ``do_activate`` (not at import time) and shown
with ``present()``.
"""

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib  # noqa: E402

from .. import APP_ID, PRG_NAME
from ..config import Config
from .gtk4_window import LogbookWindow  # noqa: E402

# Match the GTK3 backend's WM class / .desktop association.
GLib.set_prgname(PRG_NAME)

ACCELS = {
    "win.open-workspace": ["<Primary>o"],
    "win.add-task": ["<Primary>n"],
    "win.record-run": ["<Primary>Return"],
    "win.edit-task": ["F2"],
    "win.delete-task": ["Delete"],
    "win.calendar": ["<Primary>k"],
    "win.export-ics": ["<Primary>e"],
    "win.reload": ["<Primary>r"],
    "win.refresh-view": ["F5"],
    "win.preferences": ["<Primary>comma"],
    "win.shortcuts": ["<Primary>question"],
    "win.quit": ["<Primary>q"],
}


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.config = Config.load()
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        for action_name, accels in ACCELS.items():
            if accels:
                self.set_accels_for_action(action_name, accels)

    def do_activate(self):
        if not self.window:
            self.window = LogbookWindow(self, self.config)
            self.window.open_last_workspace_if_any()
        self.window.present()

    def do_open(self, files, n_files, hint):
        self.do_activate()
        if files:
            self.window.open_path(files[0].get_path())


def main(argv=None):
    app = Application()
    return app.run(argv if argv is not None else sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
