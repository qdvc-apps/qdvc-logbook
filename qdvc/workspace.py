"""The workspace: a folder of plain-text files that *is* the database.

Layout of a workspace directory::

    tasks.csv                     authoritative list of task definitions
    log/<task_id>/<entry_id>.md   one Markdown+YAML file per recorded run
    .qdvc-logbook                 marker file identifying the folder as a workspace

There is no SQLite and no ORM. The workspace is a viewer/editor over these
files. `Workspace.load()` reads `tasks.csv`, then scans `log/` to attach a
`LogEntry` list to each `Task`; scheduling (next-due, status) is derived from
that history on demand. Any external edit to the files is recoverable by
reloading.

All GTK-free: this module underpins both the GTK3 and GTK4 front-ends.
"""

from __future__ import annotations

import csv
import os
from datetime import date
from pathlib import Path

from .markdown_io import parse_markdown, write_markdown
from .models import LogEntry, Task, TASK_CSV_FIELDS
from .naming import unique_task_id

MARKER_FILENAME = ".qdvc-logbook"
TASKS_FILENAME = "tasks.csv"
LOG_DIRNAME = "log"


class Workspace:
    """A directory of plain-text files holding the user's logbook."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.tasks: dict[str, Task] = {}   # task_id -> Task

    # --- paths -----------------------------------------------------------
    @property
    def tasks_path(self) -> Path:
        return self.root / TASKS_FILENAME

    @property
    def log_dir(self) -> Path:
        return self.root / LOG_DIRNAME

    @property
    def marker_path(self) -> Path:
        return self.root / MARKER_FILENAME

    def task_log_dir(self, task_id: str) -> Path:
        return self.log_dir / task_id

    # --- workspace identity ---------------------------------------------
    @staticmethod
    def looks_like_workspace(root: str | Path) -> bool:
        root = Path(root)
        return (root / MARKER_FILENAME).exists() or \
            (root / TASKS_FILENAME).exists()

    def initialise(self) -> None:
        """Create the marker and an empty tasks.csv if the folder is new."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        if not self.marker_path.exists():
            self.marker_path.write_text(
                "This folder is a QDVC Logbook workspace.\n", encoding="utf-8")
        if not self.tasks_path.exists():
            self._write_tasks_csv()

    # --- loading ---------------------------------------------------------
    def load(self) -> None:
        self.tasks = {}
        if self.tasks_path.exists():
            self._read_tasks_csv()
        self._scan_log()

    def _read_tasks_csv(self) -> None:
        try:
            with self.tasks_path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    task = Task.from_row(row)
                    if task.task_id:
                        self.tasks[task.task_id] = task
        except (OSError, csv.Error):
            pass

    def _scan_log(self) -> None:
        """Attach LogEntry lists to each task by scanning ``log/``."""
        if not self.log_dir.is_dir():
            return
        for task_dir in sorted(self.log_dir.iterdir()):
            if not task_dir.is_dir():
                continue
            task_id = task_dir.name
            entries: list[LogEntry] = []
            for md in sorted(task_dir.glob("*.md")):
                fm, _body = parse_markdown(md)
                run_date = self._entry_date(fm, md)
                if run_date is None:
                    continue
                entries.append(LogEntry(
                    task_id=task_id,
                    entry_id=md.stem,
                    run_date=run_date,
                    md_path=str(md),
                    summary=str(fm.get("summary", "") or ""),
                ))
            entries.sort(key=lambda e: e.sort_key())
            if task_id in self.tasks:
                self.tasks[task_id].entries = entries
            else:
                # Orphan log dir (task removed from CSV): keep a minimal task so
                # history is never silently lost.
                orphan = Task(task_id=task_id, title=task_id, active=False)
                orphan.entries = entries
                self.tasks[task_id] = orphan

    @staticmethod
    def _entry_date(fm: dict, md: Path):
        raw = fm.get("run_date") or fm.get("date")
        if raw:
            try:
                return date.fromisoformat(str(raw).strip())
            except (ValueError, TypeError):
                pass
        # Fall back to the leading YYYY-MM-DD of the filename.
        stem = md.stem
        try:
            return date.fromisoformat(stem[:10])
        except (ValueError, TypeError):
            return None

    # --- task mutations --------------------------------------------------
    def all_tasks(self) -> list[Task]:
        return list(self.tasks.values())

    def add_task(self, title: str, cadence_spec: dict,
                 start_date: date | None = None, category: str = "",
                 notes: str = "") -> Task:
        task_id = unique_task_id(title, set(self.tasks.keys()))
        task = Task(task_id=task_id, title=title, cadence_spec=cadence_spec,
                    start_date=start_date, category=category, notes=notes)
        self.tasks[task_id] = task
        self._write_tasks_csv()
        return task

    def update_task(self, task: Task) -> None:
        self.tasks[task.task_id] = task
        self._write_tasks_csv()

    def set_task_active(self, task_id: str, active: bool) -> None:
        if task_id in self.tasks:
            self.tasks[task_id].active = active
            self._write_tasks_csv()

    def delete_task(self, task_id: str, remove_history: bool = False) -> None:
        """Remove a task from the CSV. History is kept unless *remove_history*."""
        self.tasks.pop(task_id, None)
        self._write_tasks_csv()
        if remove_history:
            import shutil
            d = self.task_log_dir(task_id)
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)

    def _write_tasks_csv(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.tasks_path.with_suffix(".csv.tmp")
        try:
            with tmp.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=TASK_CSV_FIELDS)
                writer.writeheader()
                for task in sorted(self.tasks.values(),
                                   key=lambda t: t.task_id):
                    writer.writerow(task.to_row())
            os.replace(tmp, self.tasks_path)
        except OSError:
            pass

    # --- log entries -----------------------------------------------------
    def _new_entry_id(self, task_id: str, run_date: date) -> str:
        """A unique file stem ``YYYY-MM-DD`` or ``YYYY-MM-DD-N`` for the day."""
        d = self.task_log_dir(task_id)
        base = run_date.isoformat()
        if not (d / f"{base}.md").exists():
            return base
        n = 2
        while (d / f"{base}-{n}.md").exists():
            n += 1
        return f"{base}-{n}"

    def record_run(self, task_id: str, run_date: date, body: str = "",
                   summary: str = "") -> LogEntry:
        """Record a run of a task and return the new LogEntry.

        Writes a Markdown+frontmatter file under ``log/<task_id>/``. The
        frontmatter captures the run date, an optional summary, and the
        next-due date computed *at the time of recording* (informational; the
        live schedule is always recomputed from history on load).
        """
        task = self.tasks.get(task_id)
        d = self.task_log_dir(task_id)
        d.mkdir(parents=True, exist_ok=True)
        entry_id = self._new_entry_id(task_id, run_date)
        md_path = d / f"{entry_id}.md"

        # next-due as-of this run (rebased from run_date for interval cadences)
        next_due = None
        if task is not None:
            from . import cadence
            next_due = cadence.next_due(task.cadence_spec, run_date)

        fm = {
            "task_id": task_id,
            "run_date": run_date.isoformat(),
        }
        if summary:
            fm["summary"] = summary
        if next_due is not None:
            fm["next_due"] = next_due.isoformat()

        write_markdown(md_path, fm, body or "")

        entry = LogEntry(task_id=task_id, entry_id=entry_id, run_date=run_date,
                         md_path=str(md_path), summary=summary, body=body)
        if task is not None:
            task.entries.append(entry)
            task.entries.sort(key=lambda e: e.sort_key())
        return entry

    def read_entry(self, entry: LogEntry) -> tuple[dict, str]:
        return parse_markdown(Path(entry.md_path))

    def save_entry_notes(self, entry: LogEntry, body: str,
                         summary: str | None = None) -> None:
        fm, _old = parse_markdown(Path(entry.md_path))
        fm.setdefault("task_id", entry.task_id)
        fm.setdefault("run_date", entry.run_date.isoformat())
        if summary is not None:
            if summary:
                fm["summary"] = summary
            else:
                fm.pop("summary", None)
            entry.summary = summary
        write_markdown(Path(entry.md_path), fm, body)
        entry.body = body

    def delete_entry(self, entry: LogEntry) -> None:
        try:
            Path(entry.md_path).unlink()
        except OSError:
            pass
        task = self.tasks.get(entry.task_id)
        if task is not None:
            task.entries = [e for e in task.entries
                            if e.entry_id != entry.entry_id]

    # --- convenience -----------------------------------------------------
    def categories(self) -> list[str]:
        cats = {t.category for t in self.tasks.values() if t.category}
        return sorted(cats)
