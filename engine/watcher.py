"""Live background folder watcher using watchdog (stages new files without moving)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from engine.db import Database
from engine.planner import plan_directory
from engine.scanner import DEFAULT_IGNORE_DIRS, scan_directory


class _StagingEventHandler(FileSystemEventHandler):
    def __init__(self, on_file: Callable[[Path], None]) -> None:
        super().__init__()
        self._on_file = on_file

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._on_file(Path(str(event.src_path)))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and hasattr(event, "dest_path"):
            self._on_file(Path(str(event.dest_path)))


class AavanamWatcher:
    """Watches configured folders and automatically stages newly arrived files."""

    def __init__(
        self,
        watch_dirs: list[Path | str],
        db_path: Path | str,
        output_root: Path | str | None = None,
    ) -> None:
        self.watch_dirs = [Path(d).resolve() for d in watch_dirs]
        self.db_path = Path(db_path).resolve()
        self.output_root = Path(output_root).resolve() if output_root else None
        self._observer: Observer | None = None
        self._lock = threading.Lock()
        self._staged_events: list[Path] = []

    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()

    @property
    def staged_count(self) -> int:
        return len(self._staged_events)

    def process_new_file(self, file_path: Path | str) -> int:
        """Scan and stage a newly detected file (never moves it silently)."""
        path = Path(file_path).resolve()
        if not path.exists() or not path.is_file():
            return 0
        if any(part in DEFAULT_IGNORE_DIRS for part in path.parts):
            return 0

        root = next((w for w in self.watch_dirs if path.is_relative_to(w)), path.parent)
        with self._lock:
            with Database(self.db_path) as db:
                scan_directory(root, db)
                staged = plan_directory(root, db, output_root=self.output_root or root)
            self._staged_events.append(path)
            return len(staged)

    def start(self) -> None:
        """Start background filesystem observers for all configured watch directories."""
        if self.is_running:
            return
        observer = Observer()
        handler = _StagingEventHandler(self.process_new_file)
        for folder in self.watch_dirs:
            if folder.exists() and folder.is_dir():
                observer.schedule(handler, str(folder), recursive=True)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        """Stop the background observer cleanly."""
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None
