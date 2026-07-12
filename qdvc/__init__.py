"""QDVC Logbook — a digital logbook for equipment maintenance and recurring tasks.

The top-level ``qdvc`` package is **pure**: it contains no GTK imports, only the
model, scheduling, persistence, and configuration logic. The two front-ends live
in the ``qdvc/gtk3`` and ``qdvc/gtk4`` sub-packages and both sit on this shared
core.
"""

__version__ = "0.1.0"
APP_ID = "org.qdvc.Logbook"
APP_NAME = "QDVC Logbook"

# Freedesktop themed icon this app uses for its windows and About dialog.
# Present on a typical GNOME/MATE install, so no icon file need be bundled.
ICON_NAME = "appointment-soon"

# The program name used for GLib.set_prgname / X11 WM_CLASS. Must match the
# .desktop file's StartupWMClass so the panel associates windows with the
# launcher.
PRG_NAME = "qdvc-logbook"
