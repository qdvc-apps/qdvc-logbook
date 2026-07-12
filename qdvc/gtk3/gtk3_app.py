"""QDVC Logbook — GTK3 application entry point."""

import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gio, GLib  # noqa: E402

from .. import APP_ID, ICON_NAME, PRG_NAME
from ..config import Config
from .gtk3_main_window import MainWindow

# Set a deterministic program name early. This becomes the second element of
# the X11 WM_CLASS (the "class" part), which the MATE/GNOME panel uses to match
# a running window to its .desktop launcher. The .desktop file's StartupWMClass
# must equal this value ("qdvc-logbook").
GLib.set_prgname(PRG_NAME)


class Application(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.config = Config.load()
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        # Set the default window icon to a standard themed icon, so every
        # window (and, with a matching StartupWMClass, the panel) shows it.
        try:
            Gtk.Window.set_default_icon_name(ICON_NAME)
        except Exception:  # noqa: BLE001
            pass

    def do_activate(self):
        if not self.window:
            self.window = MainWindow(self, self.config)
            self.window.show_all()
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
