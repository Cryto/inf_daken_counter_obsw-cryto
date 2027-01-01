"""Optional plugin loader.

Plugins are Python files in the ``plugins`` folder next to the app (a single
``name.py`` or a ``name/__init__.py`` package). They are only loaded when
"Enable plugins" is ticked in Tool > Plugins (off by default), because a
plugin is ordinary Python code and runs with the app's permissions.

A plugin defines ``register(api)``. It can also define ``PLUGIN_NAME`` and
``PLUGIN_DESCRIPTION`` (shown in the Plugins dialog). ``api.subscribe`` takes
an event name and a function:

``app_start``      payload ``{}``, once, after all plugins are registered.
``result_saved``   payload = the new row of the ``results`` table as a dict
                   (``id``, ``title``, ``play_style``, ``difficulty``, ``lamp``,
                   ``score``, ``bp``, ``notes``, ``timestamp`` ...), sent when
                   a play is first stored.
``app_exit``       payload ``{}``, once, while the app closes.

``api.add_action(label, function)`` adds a button for the plugin in the
Plugins dialog, for work that should only run when the user asks for it. The
function takes no arguments, runs on its own thread, and may return a short
message that the dialog shows when it finishes (an exception is shown as an
error).

Handlers run one after another on a background thread, never on the UI or
screen-recognition thread, so a slow handler (a network call) does not slow
the app. An exception in a plugin is logged and does not stop the app or the
other plugins. A plugin can only import what the app itself bundles.
"""

import importlib.util
import os
import queue
import sys
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from src.logger import get_logger

logger = get_logger(__name__)

EVENTS = ("app_start", "result_saved", "app_exit")
_STOP = object()


class PluginAPI:
    """What a plugin is given in ``register(api)``."""

    def __init__(self, manager: "PluginManager", plugin_id: str, plugin_dir: Path):
        self._manager = manager
        self._plugin_id = plugin_id
        self.plugin_dir = Path(plugin_dir)
        """The plugins folder. Keep a plugin's own settings or state next to it."""
        self.app_version = manager.app_version
        self.logger = get_logger(f"plugin.{plugin_id}")

    def add_action(self, label: str, function: Callable[[], object]) -> None:
        """Adds a button to the Plugins dialog that runs ``function`` on demand."""
        self._manager._add_action(self._plugin_id, label, function)

    @property
    def database_path(self) -> str:
        """Path of the current account's daken_counter.db (read it read-only)."""
        return self._manager.database_path()

    def subscribe(self, event: str, handler: Callable[[dict], None]) -> None:
        if event not in EVENTS:
            raise ValueError(f"unknown event {event!r} (known: {', '.join(EVENTS)})")
        self._manager._subscribe(self._plugin_id, event, handler)


@dataclass
class PluginInfo:
    plugin_id: str
    path: Path
    name: str
    description: str = ""
    enabled: bool = True
    loaded: bool = False
    error: str = ""
    handlers: dict = field(default_factory=dict)
    actions: dict = field(default_factory=dict)


class PluginManager:
    def __init__(
        self,
        plugins_dir,
        app_version: str = "",
        database_path: Callable[[], str] = lambda: "daken_counter.db",
    ):
        self.plugins_dir = Path(plugins_dir)
        self.app_version = app_version
        self.database_path = database_path
        self.plugins: dict[str, PluginInfo] = {}
        self._queue: "queue.Queue" = queue.Queue()
        self._worker: threading.Thread | None = None
        self._loaded = False

    # --- discovery ----------------------------------------------------------

    def discover(self, disabled=()) -> list[PluginInfo]:
        """Lists the plugins in the folder without running any of their code."""
        found: dict[str, PluginInfo] = {}
        if self.plugins_dir.is_dir():
            for entry in sorted(self.plugins_dir.iterdir(), key=lambda p: p.name.lower()):
                if entry.name.startswith(("_", ".")):
                    continue
                if entry.is_file() and entry.suffix == ".py":
                    plugin_id = entry.stem
                elif entry.is_dir() and (entry / "__init__.py").is_file():
                    plugin_id = entry.name
                else:
                    continue
                previous = self.plugins.get(plugin_id)
                info = previous if previous and previous.path == entry else PluginInfo(plugin_id, entry, plugin_id)
                info.enabled = plugin_id not in disabled
                found[plugin_id] = info
        self.plugins = found
        return list(found.values())

    # --- loading ------------------------------------------------------------

    def load_all(self, disabled=()) -> None:
        """Imports every enabled plugin and calls its ``register``."""
        for info in self.discover(disabled):
            if not info.enabled:
                continue
            self._load(info)
        self._loaded = True
        self._start_worker()

    def _load(self, info: PluginInfo) -> None:
        init = info.path if info.path.is_file() else info.path / "__init__.py"
        module_name = f"daken_plugin_{info.plugin_id}"
        try:
            spec = importlib.util.spec_from_file_location(
                module_name,
                init,
                submodule_search_locations=None if info.path.is_file() else [str(info.path)],
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            info.name = getattr(module, "PLUGIN_NAME", info.plugin_id)
            info.description = getattr(module, "PLUGIN_DESCRIPTION", "")
            register = getattr(module, "register", None)
            if not callable(register):
                raise RuntimeError("the plugin has no register(api) function")
            register(PluginAPI(self, info.plugin_id, self.plugins_dir))
            info.loaded = True
            info.error = ""
            logger.info(f"plugin loaded: {info.name} ({init})")
        except Exception as exc:
            info.loaded = False
            info.error = f"{type(exc).__name__}: {exc}"
            info.handlers.clear()
            info.actions.clear()
            sys.modules.pop(module_name, None)
            logger.error(f"plugin {info.plugin_id} failed to load:\n{traceback.format_exc()}")

    def _subscribe(self, plugin_id: str, event: str, handler) -> None:
        self.plugins[plugin_id].handlers.setdefault(event, []).append(handler)

    def _add_action(self, plugin_id: str, label: str, function) -> None:
        self.plugins[plugin_id].actions[label] = function

    def run_action(self, plugin_id: str, label: str, on_done: Callable[[str, bool], None]) -> None:
        """Runs a plugin's action on a new thread, then calls ``on_done(message, ok)``."""
        function = self.plugins[plugin_id].actions[label]

        def work():
            try:
                result = function()
                on_done("" if result is None else str(result), True)
            except Exception as exc:
                logger.error(f"plugin {plugin_id} action {label!r} failed:\n{traceback.format_exc()}")
                on_done(f"{type(exc).__name__}: {exc}", False)

        threading.Thread(target=work, name=f"plugin-action-{plugin_id}", daemon=True).start()

    # --- events -------------------------------------------------------------

    def emit(self, event: str, payload: dict | None = None) -> None:
        """Queues an event for the plugins; returns immediately."""
        if not self._loaded:
            return
        self._queue.put((event, payload or {}))

    def _start_worker(self) -> None:
        if self._worker is None:
            self._worker = threading.Thread(target=self._run, name="plugin-events", daemon=True)
            self._worker.start()

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            event, payload = item
            for info in list(self.plugins.values()):
                for handler in info.handlers.get(event, []):
                    try:
                        handler(dict(payload))
                    except Exception:
                        logger.error(f"plugin {info.plugin_id} failed on {event}:\n{traceback.format_exc()}")

    def shutdown(self, timeout: float = 5.0) -> None:
        """Sends ``app_exit``, lets queued events finish (up to ``timeout``) and stops the worker."""
        if not self._loaded or self._worker is None:
            return
        self._queue.put(("app_exit", {}))
        self._queue.put(_STOP)
        self._worker.join(timeout)
        self._worker = None
        self._loaded = False
