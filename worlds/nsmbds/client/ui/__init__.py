"""NSMBDS-specific extensions for the standard Archipelago client UI."""

from __future__ import annotations

import math
import sys
from typing import Any


def install_kivy_density_guards() -> None:
    """Install the DPI guards after Archipelago has initialized Kivy."""
    if sys.platform == "win32":
        from kivy.core.window import Window

        sdl2 = sys.modules.get("kivy.core.window.window_sdl2")
        if sdl2 is not None:
            _use_fixed_windows_dpi(Window, sdl2)

    install_kivy_hover_density_guard()


def _use_fixed_windows_dpi(window: Any, sdl2: Any) -> None:
    watcher_type = getattr(sdl2, "_WindowsSysDPIWatch", None)
    if watcher_type is None or not isinstance(window, sdl2.WindowSDL):
        return

    window_type = sdl2.WindowSDL
    update_density = window_type._update_density_and_dpi
    if getattr(update_density, "__module__", None) != sdl2.__name__:
        return

    # Backport Archipelago #6341. Windows already scales the DPI-unaware client.
    # Stopping the SDL watcher keeps a monitor switch from dispatching a zero scale to Kivy's canvas.
    def set_fixed_density(instance: Any) -> None:
        instance._density = 1.0
        instance.dpi = 96.0

    def ignore_dpi_changes(_watcher: Any) -> None:
        pass

    window_type._update_density_and_dpi = set_fixed_density
    watcher_type.start = ignore_dpi_changes
    if window._win_dpi_watch is not None:
        window._win_dpi_watch.stop()
        window._win_dpi_watch = None
    window._update_density_and_dpi()


def install_kivy_hover_density_guard(provider_type: type[Any] | None = None) -> None:
    """Prevent Kivy hover events from dividing by a transient zero DPI scale.

    On Windows, Kivy can temporarily receive a DPI value of zero while a window
    is being created or moved between display states. Kivy 2.3.1 stores that as
    ``Window._density == 0`` and then divides the hover coordinates by it.
    """
    if provider_type is None:
        from kivy.input.providers.mouse import MouseMotionEventProvider

        provider_type = MouseMotionEventProvider

    original_create_hover = provider_type.create_hover
    if getattr(original_create_hover, "_nsmbds_density_guard", False):
        return

    def create_hover_with_valid_density(self: Any, win: Any, etype: str) -> Any:
        try:
            density = float(win._density)
        except (AttributeError, TypeError, ValueError):
            density = 0.0

        if not math.isfinite(density) or density <= 0.0:
            try:
                dpi = float(win.dpi)
            except (AttributeError, TypeError, ValueError):
                dpi = 0.0
            win._density = dpi / 96.0 if math.isfinite(dpi) and dpi > 0.0 else 1.0

        return original_create_hover(self, win, etype)

    create_hover_with_valid_density._nsmbds_density_guard = True  # type: ignore[attr-defined]
    provider_type.create_hover = create_hover_with_valid_density
