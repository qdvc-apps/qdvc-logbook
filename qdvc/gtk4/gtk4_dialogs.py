"""GTK4 / libadwaita dialogs: add/edit a task, and record a run.

Both use ``Adw.Window`` with a callback-based result (GTK4 dropped the
synchronous ``Gtk.Dialog.run()``), so callers pass an ``on_done`` callback that
receives a data dict (or ``None`` if cancelled).
"""

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .. import cadence
from ..models import Task
from .gtk4_cadence_picker import CadencePicker
from .gtk4_datepicker import DatePicker
from .gtk4_md_highlight import MarkdownHighlighter


class TaskDialog(Adw.Window):
    def __init__(self, parent, on_done, task: Task | None = None,
                 categories=None):
        super().__init__(transient_for=parent, modal=True)
        self.on_done = on_done
        self._task = task
        self.set_title("Edit task" if task else "New task")
        self.set_default_size(460, 560)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self._finish(None))
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        save.connect("clicked", self._on_save)
        header.pack_start(cancel)
        header.pack_end(save)
        toolbar.add_top_bar(header)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Task")

        self.title_row = Adw.EntryRow(title="Title")
        if task:
            self.title_row.set_text(task.title)
        group.add(self.title_row)

        self.category_row = Adw.EntryRow(title="Category")
        if task and task.category:
            self.category_row.set_text(task.category)
        group.add(self.category_row)

        self.desc_row = Adw.EntryRow(title="Description")
        if task and task.notes:
            self.desc_row.set_text(task.notes)
        group.add(self.desc_row)

        self.start_row = Adw.ActionRow(title="Start date",
                                       subtitle="anchor before first run")
        sd = (task.start_date if task else None) or date.today()
        self.start_picker = DatePicker(sd, allow_empty=True)
        self.start_picker.set_valign(Gtk.Align.CENTER)
        self.start_row.add_suffix(self.start_picker)
        group.add(self.start_row)

        page.add(group)
        self.cadence = CadencePicker(task.cadence_spec if task else None)
        page.add(self.cadence)

        toolbar.set_content(page)
        self.set_content(toolbar)

    def _parse_start(self):
        return self.start_picker.get_date()

    def _on_save(self, _btn):
        title = self.title_row.get_text().strip()
        if not title:
            self.title_row.add_css_class("error")
            return
        self._finish({
            "title": title,
            "category": self.category_row.get_text().strip(),
            "cadence_spec": self.cadence.get_spec(),
            "start_date": self._parse_start(),
            "notes": self.desc_row.get_text().strip(),
        })

    def _finish(self, data):
        cb = self.on_done
        self.close()
        cb(data)


class RecordRunDialog(Adw.Window):
    def __init__(self, parent, task: Task, on_done):
        super().__init__(transient_for=parent, modal=True)
        self.task = task
        self.on_done = on_done
        self.set_title(f"Record run — {task.title}")
        self.set_default_size(560, 520)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self._finish(None))
        record = Gtk.Button(label="Record")
        record.add_css_class("suggested-action")
        record.connect("clicked", self._on_record)
        header.pack_start(cancel)
        header.pack_end(record)
        toolbar.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)

        group = Adw.PreferencesGroup()
        self.date_row = Adw.ActionRow(title="Run date")
        self.date_picker = DatePicker(date.today())
        self.date_picker.set_valign(Gtk.Align.CENTER)
        self.date_picker.calendar.connect("day-selected",
                                          lambda *_: self._update_hint())
        self.date_row.add_suffix(self.date_picker)
        group.add(self.date_row)
        self.summary_row = Adw.EntryRow(title="Summary (optional)")
        group.add(self.summary_row)
        box.append(group)

        self.hint = Gtk.Label(xalign=0, wrap=True)
        self.hint.add_css_class("dim-label")
        box.append(self.hint)

        box.append(Gtk.Label(label="Notes (Markdown)", xalign=0))
        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.add_css_class("card")
        self.textview = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.textview.set_left_margin(6)
        self.textview.set_right_margin(6)
        self.textview.set_top_margin(6)
        MarkdownHighlighter(self.textview.get_buffer())
        scroller.set_child(self.textview)
        box.append(scroller)

        toolbar.set_content(box)
        self.set_content(toolbar)
        self._update_hint()

    def _parse_date(self):
        return self.date_picker.get_date()

    def _update_hint(self):
        run = self._parse_date()
        if run is None:
            self.hint.set_text("Enter a date as YYYY-MM-DD.")
            return
        new_due = cadence.next_due(self.task.cadence_spec, run)
        current_due = self.task.next_due(run)
        kind = self.task.cadence_spec.get("kind")
        msg = f"Next due after this run: {new_due.isoformat()}."
        if kind == "interval" and current_due and run < current_due:
            msg += (" Recorded early, so the schedule rebases from the "
                    "run date.")
        self.hint.set_text(msg)

    def _on_record(self, _btn):
        run = self._parse_date()
        if run is None:
            self.date_row.add_css_class("error")
            return
        buf = self.textview.get_buffer()
        start, end = buf.get_bounds()
        body = buf.get_text(start, end, True)
        self._finish({
            "run_date": run,
            "summary": self.summary_row.get_text().strip(),
            "body": body,
        })

    def _finish(self, data):
        cb = self.on_done
        self.close()
        cb(data)
