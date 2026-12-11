"""Which lorebooks are switched off, persisted at `data/disabled_lorebooks.json`.

A switched-off lorebook is left out of every card the archive hands out
(`GET /api/v1/characters/{id}/png`); the cards on disk keep it. The switch is
global, keyed on the lorebook's id (`aspect.cards.lorebook_filter.key_for`), not
per card: the lorebooks worth switching off are the utility books stacked onto
dozens of cards, and one switch per book is the point.

Everything is on unless listed here, so a missing file means nothing is off. A
file that exists but cannot be read raises rather than reading as "nothing off":
quietly exporting every card with the books the user turned off is the failure
this file exists to prevent.

Its own file, not a key in `data/settings.json`: that blob belongs to the client
and is replaced whole by it (see `aspect.state.ui_settings`), and the server has
to read this on every download.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from aspect.cards import edit

logger = logging.getLogger("aspect.state.lorebook_toggles")

# One key is "<namespace>:<uuid>", ~45 bytes; this is tens of thousands of them.
MAX_BYTES = 4 * 1024 * 1024
MAX_KEY_CHARS = 200

# A toggle is a read-modify-write of the whole file, and route handlers run on a
# threadpool: two quick clicks must not lose one of the two changes.
_lock = threading.Lock()


class TogglesError(Exception):
    """The stored toggles could not be read or written."""


class LorebookToggles:
    def __init__(self, path: Path) -> None:
        self.path = path

    def disabled(self) -> frozenset[str]:
        """The keys switched off. Empty when nothing has been switched off yet."""
        if not self.path.is_file():
            return frozenset()
        try:
            raw = self.path.read_bytes()
        except OSError as exc:
            raise TogglesError(f"could not read {self.path}: {exc}") from exc
        if len(raw) > MAX_BYTES:
            raise TogglesError(f"{self.path} is {len(raw)} bytes, over the {MAX_BYTES}-byte ceiling")
        try:
            blob = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TogglesError(f"{self.path} is not valid JSON: {exc}") from exc
        keys = blob.get("disabled") if isinstance(blob, dict) else None
        if not isinstance(keys, list):
            raise TogglesError(f'{self.path} has no "disabled" list')
        return frozenset(k for k in keys if isinstance(k, str) and k)

    def set_enabled(self, key: str, enabled: bool) -> frozenset[str]:
        """Switch one lorebook on or off. Returns the new disabled set."""
        key = key.strip()
        if not key or len(key) > MAX_KEY_CHARS:
            raise TogglesError(f"not a lorebook key: {key!r}")
        with _lock:
            current = set(self.disabled())
            if enabled:
                current.discard(key)
            else:
                current.add(key)
            self._write(current)
            return frozenset(current)

    def _write(self, keys: set[str]) -> None:
        # Atomic (sibling temp file, then a rename): a torn write would read back
        # as a damaged file, and every download would then refuse.
        encoded = json.dumps({"disabled": sorted(keys)}, indent=2).encode("utf-8")
        try:
            edit.write_atomic(self.path, encoded)
        except OSError as exc:
            raise TogglesError(f"could not write {self.path}: {exc}") from exc
        logger.info("lorebooks: %d switched off", len(keys))
