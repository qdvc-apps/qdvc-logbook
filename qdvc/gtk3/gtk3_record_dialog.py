"""GTK3 dialog to record a run of a task, with Markdown notes.

This is the "log a completion" flow: pick the date it was done and jot notes in
Markdown. When the run date is earlier than the current due date, a hint spells
out that the schedule will rebase from the run date.
"""

from datetime import date

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from .. import cadence
from ..models import Task
from .gtk3_md_highlight import MarkdownHighlighter


class RecordRunDialog(Gtk.Dialog):
    def __init__(self, parent, task: Task):
        super().__init__(title=f"Record run — {task.title}",
                         transient_for=parent, modal=True)
        self.task = task
        self.set_default_size(560, 480)
        self.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("_Record", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)

        box = self.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        top.pack_start(Gtk.Label(label="Run date:"), False, False, 0)
        self.date_entry = Gtk.Entry()
        self.date_entry.set_text(date.today().isoformat())
        self.date_entry.set_width_chars(12)
        self.date_entry.connect("changed", self._update_hint)
        top.pack_start(self.date_entry, False, False, 0)
        top.pack_start(Gtk.Label(label="Summary:"), False, False, 0)
        self.summary_entry = Gtk.Entry()
        self.summary_entry.set_placeholder_text("optional one-liner")
        top.pack_start(self.summary_entry, True, True, 0)
        box.pack_start(top, False, False, 0)

        self.hint = Gtk.Label()
        self.hint.set_halign(Gtk.Align.START)
        self.hint.set_line_wrap(True)
        box.pack_start(self.hint, False, False, 0)

        notes_lbl = Gtk.Label(label="Notes (Markdown):")
        notes_lbl.set_halign(Gtk.Align.START)
        box.pack_start(notes_lbl, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.IN)
        self.textview = Gtk.TextView()
        self.textview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.textview.set_left_margin(6)
        self.textview.set_right_margin(6)
        self._highlighter = MarkdownHighlighter(self.textview.get_buffer())
        scroller.add(self.textview)
        box.pack_start(scroller, True, True, 0)

        self._update_hint()
        self.show_all()

    def _parse_date(self):
        try:
            return date.fromisoformat(self.date_entry.get_text().strip())
        except ValueError:
            return None

    def _update_hint(self, *_a):
        run = self._parse_date()
        if run is None:
            self.hint.set_markup(
                "<span foreground='#c01c28'>Enter a date as YYYY-MM-DD.</span>")
            return
        new_due = cadence.next_due(self.task.cadence_spec, run)
        current_due = self.task.next_due(run)
        kind = self.task.cadence_spec.get("kind")
        msg = f"Next due after this run: <b>{new_due.isoformat()}</b>."
        if kind == "interval" and current_due and run < current_due:
            msg += (" \u2014 recorded early, so the schedule rebases from the "
                    "run date.")
        self.hint.set_markup(msg)

    def run_and_collect(self):
        while True:
            resp = self.run()
            if resp != Gtk.ResponseType.OK:
                return None
            run = self._parse_date()
            if run is None:
                self._update_hint()
                continue
            buf = self.textview.get_buffer()
            start, end = buf.get_bounds()
            body = buf.get_text(start, end, True)
            return {
                "run_date": run,
                "summary": self.summary_entry.get_text().strip(),
                "body": body,
            }
