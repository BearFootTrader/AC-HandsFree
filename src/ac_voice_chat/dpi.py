from __future__ import annotations

import ctypes
import sys


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness for correct screen coordinates on Windows."""
    if not sys.platform.startswith("win"):
        return

    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_int
        # 2 = PROCESS_PER_MONITOR_DPI_AWARE
        shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass

    try:
        user32 = ctypes.WinDLL("user32")
        user32.SetProcessDPIAware.argtypes = []
        user32.SetProcessDPIAware.restype = ctypes.c_bool
        user32.SetProcessDPIAware()
    except Exception:
        pass
