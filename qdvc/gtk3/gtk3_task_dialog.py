"""GTK3 dialog to add or edit a task definition."""

from datetime import date

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ..models import Task
from .gtk3_cadence_picker import CadencePicker


class TaskDialog(Gtk.Dialog):
    """Create or edit a task. Call :meth:`run_and_collect` to use it."""

    def __init__(self, parent, task: Task | None = None,
                 categories: list[str] | None = None):
        title = "Edit task" if task else "New task"
        super().__init__(title=title, transient_for=parent, modal=True)
        self.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("_Save", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        self._task = task

        box = self.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)

        grid = Gtk.Grid(row_spacing=8, column_spacing=8)
        box.pack_start(grid, True, True, 0)

        def right(text):
            lbl = Gtk.Label(label=text)
            lbl.set_halign(Gtk.Align.END)
            return lbl

        # Title
        grid.attach(right("Title:"), 0, 0, 1, 1)
        self.title_entry = Gtk.Entry()
        self.title_entry.set_hexpand(True)
        self.title_entry.set_activates_default(True)
        if task:
            self.title_entry.set_text(task.title)
        grid.attach(self.title_entry, 1, 0, 1, 1)

        # Category (editable combo)
        grid.attach(right("Category:"), 0, 1, 1, 1)
        self.category_combo = Gtk.ComboBoxText.new_with_entry()
        for c in (categories or []):
            self.category_combo.append_text(c)
        if task and task.category:
            self.category_combo.get_child().set_text(task.category)
        grid.attach(self.category_combo, 1, 1, 1, 1)

        # Cadence
        grid.attach(right("Cadence:"), 0, 2, 1, 1)
        self.cadence = CadencePicker(task.cadence_spec if task else None)
        grid.attach(self.cadence, 1, 2, 1, 1)

        # Start date (only meaningful before the first run)
        grid.attach(right("Start date:"), 0, 3, 1, 1)
        start_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.start_entry = Gtk.Entry()
        self.start_entry.set_placeholder_text("YYYY-MM-DD (optional)")
        sd = (task.start_date if task else None) or date.today()
        self.start_entry.set_text(sd.isoformat())
        start_box.pack_start(self.start_entry, True, True, 0)
        hint = Gtk.Label(label="anchor before first run")
        hint.get_style_context().add_class("dim-label")
        start_box.pack_start(hint, False, False, 0)
        grid.attach(start_box, 1, 3, 1, 1)

        # Description
        grid.attach(right("Description:"), 0, 4, 1, 1)
        self.desc_entry = Gtk.Entry()
        self.desc_entry.set_placeholder_text("short standing note (optional)")
        if task and task.notes:
            self.desc_entry.set_text(task.notes)
        grid.attach(self.desc_entry, 1, 4, 1, 1)

        self.show_all()

    def _parse_start(self):
        raw = self.start_entry.get_text().strip()
        if not raw:
            return None
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None

    def run_and_collect(self):
        """Run the dialog. Return a dict of fields on OK, else None."""
        while True:
            resp = self.run()
            if resp != Gtk.ResponseType.OK:
                return None
            title = self.title_entry.get_text().strip()
            if not title:
                self._warn("Please enter a title for the task.")
                continue
            return {
                "title": title,
                "category": self.category_combo.get_child().get_text().strip(),
                "cadence_spec": self.cadence.get_spec(),
                "start_date": self._parse_start(),
                "notes": self.desc_entry.get_text().strip(),
            }

    def _warn(self, msg):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True,
                                message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.OK, text=msg)
        dlg.run()
        dlg.destroy()
