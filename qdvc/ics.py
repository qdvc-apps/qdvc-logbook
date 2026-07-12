"""iCalendar (ICS) export for task occurrences (pure, no GTK).

Emits a minimal but valid RFC 5545 VCALENDAR containing one all-day VEVENT per
occurrence, so a logbook's schedule can be imported into any calendar app.
Recorded runs and projected future due dates are both exported; the event
summary is prefixed so they are easy to tell apart.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from . import __version__

_PRODID = f"-//QDVC//Logbook {__version__}//EN"


def _escape(text: str) -> str:
    """Escape a text value per RFC 5545 (commas, semicolons, backslashes, NL)."""
    return (text or "").replace("\\", "\\\\").replace(";", "\\;") \
        .replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Fold a content line to 75 octets with CRLF + space continuation."""
    out = []
    while len(line.encode("utf-8")) > 75:
        # Find the largest prefix that fits in 75 bytes.
        cut = 75
        while len(line[:cut].encode("utf-8")) > 75:
            cut -= 1
        out.append(line[:cut])
        line = " " + line[cut:]
    out.append(line)
    return "\r\n".join(out)


def _uid(task_id: str, on: date, kind: str) -> str:
    return f"{task_id}-{on.isoformat()}-{kind}@qdvc-logbook"


def build_calendar(occurrences, calendar_name: str = "QDVC Logbook") -> str:
    """Return an ICS document string for the given occurrences.

    Each occurrence becomes an all-day event on its date. History events are
    summarised as "✓ <title>" and projected events as "<title> (due)".
    """
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{_PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(calendar_name)}",
    ]
    for o in occurrences:
        stamp = o.on.strftime("%Y%m%d")
        # DTEND for an all-day event is the day after DTSTART (exclusive).
        end = o.on.toordinal() + 1
        end_date = date.fromordinal(end).strftime("%Y%m%d")
        if o.kind == "history":
            summary = f"\u2713 {o.title}"
            if o.summary:
                summary += f" \u2014 {o.summary}"
        else:
            summary = f"{o.title} (due)"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{_uid(o.task_id, o.on, o.kind)}",
            f"DTSTAMP:{now}",
            f"DTSTART;VALUE=DATE:{stamp}",
            f"DTEND;VALUE=DATE:{end_date}",
            _fold(f"SUMMARY:{_escape(summary)}"),
            f"CATEGORIES:{'DONE' if o.kind == 'history' else 'DUE'}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def write_calendar(path, occurrences, calendar_name: str = "QDVC Logbook") -> None:
    """Write an ICS document to *path*."""
    from pathlib import Path
    text = build_calendar(occurrences, calendar_name)
    Path(path).write_text(text, encoding="utf-8")
