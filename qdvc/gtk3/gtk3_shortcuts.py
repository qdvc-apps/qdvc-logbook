"""GTK3 keyboard-shortcuts dialog.

Renders the shared ``ui_prefs.SHORTCUTS`` table in a simple two-column grid, so
the list stays in lockstep with the accelerators bound on the menus and with the
GTK4 shortcuts window.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ..ui_prefs import SHORTCUTS


class ShortcutsDialog(Gtk.Dialog):
    def __init__(self, parent):
        super().__init__(title="Keyboard Shortcuts", transient_for=parent,
                         modal=True)
        self.add_button("_Close", Gtk.ResponseType.CLOSE)
        self.set_default_size(360, 420)

        box = self.get_content_area()
        box.set_border_width(12)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(360)
        box.pack_start(scroller, True, True, 0)

        grid = Gtk.Grid(column_spacing=24, row_spacing=6)
        grid.set_border_width(6)
        for i, (keys, desc) in enumerate(SHORTCUTS):
            k = Gtk.Label(xalign=0)
            k.set_markup(f"<tt>{keys}</tt>")
            grid.attach(k, 0, i, 1, 1)
            grid.attach(Gtk.Label(label=desc, xalign=0), 1, i, 1, 1)
        scroller.add(grid)

        self.show_all()
