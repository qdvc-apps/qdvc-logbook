"""A small Markdown highlighter for a GTK4 TextView (mirrors the GTK3 one)."""

import re

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango  # noqa: E402

_HEADING_RE = re.compile(r"^(#{1,6})\s+.*$")
_BULLET_RE = re.compile(r"^\s*([-*+])\s+")
_QUOTE_RE = re.compile(r"^\s*>.*$")
_BOLD_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITALIC_RE = re.compile(r"(?<!\*)(\*)(?=\S)([^*]+?)(?<=\S)\1(?!\*)")
_CODE_RE = re.compile(r"`([^`]+)`")


class MarkdownHighlighter:
    def __init__(self, buffer: Gtk.TextBuffer):
        self.buffer = buffer
        tt = buffer.get_tag_table()

        def tag(name, **props):
            existing = tt.lookup(name)
            if existing:
                return existing
            return buffer.create_tag(name, **props)

        self.t_heading = tag("md-heading", weight=Pango.Weight.BOLD,
                             scale=1.25)
        self.t_bold = tag("md-bold", weight=Pango.Weight.BOLD)
        self.t_italic = tag("md-italic", style=Pango.Style.ITALIC)
        self.t_code = tag("md-code", family="monospace")
        self.t_bullet = tag("md-bullet", weight=Pango.Weight.BOLD)
        self.t_quote = tag("md-quote", style=Pango.Style.ITALIC)

        buffer.connect("changed", lambda _b: self.rehighlight())
        self.rehighlight()

    def rehighlight(self):
        b = self.buffer
        start, end = b.get_bounds()
        for t in (self.t_heading, self.t_bold, self.t_italic,
                  self.t_code, self.t_bullet, self.t_quote):
            b.remove_tag(t, start, end)
        text = b.get_text(start, end, True)
        offset = 0
        for line in text.split("\n"):
            ls = b.get_iter_at_offset(offset)
            le = b.get_iter_at_offset(offset + len(line))
            if _HEADING_RE.match(line):
                b.apply_tag(self.t_heading, ls, le)
            elif _QUOTE_RE.match(line):
                b.apply_tag(self.t_quote, ls, le)
            else:
                m = _BULLET_RE.match(line)
                if m:
                    bs = b.get_iter_at_offset(offset + m.start(1))
                    be = b.get_iter_at_offset(offset + m.end(1))
                    b.apply_tag(self.t_bullet, bs, be)
            for rx, tg in ((_BOLD_RE, self.t_bold),
                           (_ITALIC_RE, self.t_italic),
                           (_CODE_RE, self.t_code)):
                for m in rx.finditer(line):
                    s = b.get_iter_at_offset(offset + m.start())
                    e = b.get_iter_at_offset(offset + m.end())
                    b.apply_tag(tg, s, e)
            offset += len(line) + 1
