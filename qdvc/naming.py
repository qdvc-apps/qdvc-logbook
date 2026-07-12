"""Naming, id, and slug helpers (pure, no GTK).

A task's ``task_id`` is a filename-safe slug derived from its title, with a
short numeric suffix appended when needed to keep it unique. Keeping the id
derivation here lets both the model layer (``workspace.py``) and any front-end
share it.
"""

import re

_ID_ALLOWED_RE = re.compile(r"[^a-z0-9-]+")


def slugify(text: str) -> str:
    """Turn arbitrary text into a stable, lowercase, hyphen-joined slug.

    "Grease the bearings!" -> "grease-the-bearings"

    Returns '' if nothing usable remains.
    """
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = _ID_ALLOWED_RE.sub("", text)
    return text.strip("-")


def unique_task_id(title: str, existing: set[str]) -> str:
    """Return a slug for *title* not already present in *existing*.

    Falls back to "task" for empty slugs, and appends -2, -3, … on collision.
    """
    base = slugify(title) or "task"
    if base not in existing:
        return base
    n = 2
    while f"{base}-{n}" in existing:
        n += 1
    return f"{base}-{n}"
