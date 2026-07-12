"""Application configuration, stored as YAML at an XDG config location.

The config lives at ``$XDG_CONFIG_HOME/qdvc-logbook/config.yml`` (falling back
to ``~/.config/qdvc-logbook/config.yml``). It holds *application* preferences —
which workspace was last open, the window size, and the chosen UI backend — and
never any task data. Task data lives entirely inside the workspace folder.
"""

import os
from pathlib import Path

import yaml


def xdg_config_home() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base)
    return Path.home() / ".config"


def config_dir() -> Path:
    d = xdg_config_home() / "qdvc-logbook"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return config_dir() / "config.yml"


DEFAULTS = {
    "last_workspace": None,      # str path or None
    "recent_workspaces": [],     # list[str]
    "window": {"width": 1000, "height": 680},
    "ui_backend": "gtk3",        # "gtk3" (default) or "gtk4"
    "upcoming_horizon_days": 14,  # how far ahead the "Upcoming" filter looks
    "toolbar_style": "beside",   # "beside" (icon+label) or "below"
}

# Valid UI backends the launcher can dispatch to.
UI_BACKENDS = ("gtk3", "gtk4")


class Config:
    """Thin wrapper over the config.yml file."""

    def __init__(self, data: dict | None = None):
        self._data = dict(DEFAULTS)
        if data:
            self._data.update(data)

    # --- persistence -----------------------------------------------------
    @classmethod
    def load(cls) -> "Config":
        p = config_path()
        if p.exists():
            try:
                with p.open("r", encoding="utf-8") as fh:
                    data = yaml.safe_load(fh) or {}
                return cls(data)
            except (OSError, yaml.YAMLError):
                pass
        return cls()

    def save(self) -> None:
        p = config_path()
        try:
            with p.open("w", encoding="utf-8") as fh:
                yaml.safe_dump(self._data, fh, sort_keys=True,
                               allow_unicode=True)
        except OSError:
            pass

    # --- accessors -------------------------------------------------------
    @property
    def last_workspace(self):
        return self._data.get("last_workspace")

    @last_workspace.setter
    def last_workspace(self, value):
        self._data["last_workspace"] = value

    @property
    def recent_workspaces(self) -> list:
        return self._data.setdefault("recent_workspaces", [])

    def push_recent(self, path: str, limit: int = 10) -> None:
        recents = self.recent_workspaces
        if path in recents:
            recents.remove(path)
        recents.insert(0, path)
        del recents[limit:]

    @property
    def window(self) -> dict:
        return self._data.setdefault("window", {"width": 1000, "height": 680})

    @property
    def upcoming_horizon_days(self) -> int:
        try:
            return int(self._data.get("upcoming_horizon_days", 14))
        except (TypeError, ValueError):
            return 14

    @upcoming_horizon_days.setter
    def upcoming_horizon_days(self, value):
        try:
            self._data["upcoming_horizon_days"] = max(1, int(value))
        except (TypeError, ValueError):
            self._data["upcoming_horizon_days"] = 14

    @property
    def toolbar_style(self) -> str:
        """Toolbar text placement, normalised to 'beside' or 'below'."""
        value = str(self._data.get("toolbar_style", "beside") or "beside").lower()
        return value if value in ("beside", "below") else "beside"

    @toolbar_style.setter
    def toolbar_style(self, value):
        value = str(value or "").lower()
        self._data["toolbar_style"] = value if value in ("beside", "below") \
            else "beside"

    @property
    def ui_backend(self) -> str:
        """The selected UI toolkit backend, normalised to a valid value.

        Anything unrecognised (or unset) falls back to the default, "gtk3", so
        a corrupt or hand-edited config can never leave the launcher without a
        backend to dispatch to."""
        value = str(self._data.get("ui_backend", "gtk3") or "gtk3").lower()
        return value if value in UI_BACKENDS else "gtk3"

    @ui_backend.setter
    def ui_backend(self, value):
        value = str(value or "").lower()
        self._data["ui_backend"] = value if value in UI_BACKENDS else "gtk3"

    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value
