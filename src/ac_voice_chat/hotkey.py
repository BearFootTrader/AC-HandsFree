from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from pynput import keyboard


@dataclass
class Hotkey:
    keys: set


class HotkeyListener:
    def __init__(
        self,
        hotkey: Hotkey,
        mode: str,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        on_toggle: Callable[[], None],
    ) -> None:
        self.hotkey = hotkey
        self.mode = mode
        self.on_start = on_start
        self.on_stop = on_stop
        self.on_toggle = on_toggle
        self._pressed: set = set()
        self._combo_active = False
        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)

    def start(self) -> None:
        self._listener.start()

    def join(self) -> None:
        self._listener.join()

    def _on_press(self, key) -> None:
        self._pressed.add(key)
        if self.hotkey.keys.issubset(self._pressed) and not self._combo_active:
            self._combo_active = True
            if self.mode == "hold":
                self.on_start()
            else:
                self.on_toggle()

    def _on_release(self, key) -> None:
        if key in self._pressed:
            self._pressed.remove(key)
        if self._combo_active and not self.hotkey.keys.issubset(self._pressed):
            self._combo_active = False
            if self.mode == "hold":
                self.on_stop()


def parse_hotkey(hotkey: str) -> Hotkey:
    if not hotkey or not hotkey.strip():
        raise ValueError("hotkey.key is empty.")

    tokens = [token.strip() for token in hotkey.split("+") if token.strip()]
    keys = set(_parse_key(token) for token in tokens)
    return Hotkey(keys=keys)


def _parse_key(token: str):
    lower = token.lower()
    if lower in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[lower]
    if lower.startswith("f") and lower[1:].isdigit():
        return getattr(keyboard.Key, f"f{int(lower[1:])}")
    if len(lower) == 1:
        return keyboard.KeyCode.from_char(lower)
    raise ValueError(f"Unsupported hotkey token: {token}")


_SPECIAL_KEYS = {
    "ctrl": keyboard.Key.ctrl_l,
    "control": keyboard.Key.ctrl_l,
    "shift": keyboard.Key.shift,
    "alt": keyboard.Key.alt_l,
    "enter": keyboard.Key.enter,
    "return": keyboard.Key.enter,
    "space": keyboard.Key.space,
    "tab": keyboard.Key.tab,
    "esc": keyboard.Key.esc,
    "escape": keyboard.Key.esc,
}
