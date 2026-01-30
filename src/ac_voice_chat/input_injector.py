from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# ctypes.wintypes doesn't always expose ULONG_PTR on some Python builds.
ULONG_PTR = getattr(wintypes, "ULONG_PTR", ctypes.c_size_t)

user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
user32.VkKeyScanW.restype = wintypes.SHORT
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.restype = wintypes.BOOL
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.CloseClipboard.restype = wintypes.BOOL

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.FormatMessageW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPWSTR,
    wintypes.DWORD,
    wintypes.LPVOID,
]
kernel32.FormatMessageW.restype = wintypes.DWORD
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [wintypes.INT, wintypes.INT]
user32.SetCursorPos.restype = wintypes.BOOL

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
FORMAT_MESSAGE_FROM_SYSTEM = 0x00001000
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12  # Alt

SPECIAL_KEYS = {
    "enter": VK_RETURN,
    "return": VK_RETURN,
    "tab": 0x09,
    "space": 0x20,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def _send_input(inputs: list[INPUT]) -> None:
    n = len(inputs)
    array_type = INPUT * n
    sent = user32.SendInput(n, array_type(*inputs), ctypes.sizeof(INPUT))
    if sent != n:
        error_code = ctypes.get_last_error()
        message = _format_error(error_code)
        raise RuntimeError(f"SendInput failed (code {error_code}): {message}")


def _format_error(code: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    length = kernel32.FormatMessageW(
        FORMAT_MESSAGE_FROM_SYSTEM,
        None,
        code,
        0,
        buffer,
        len(buffer),
        None,
    )
    if length == 0:
        return "Unknown error"
    return buffer.value.strip()


def _key_event(vk: int, flags: int = 0) -> INPUT:
    ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    return INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=ki))


def _unicode_event(char: str, flags: int = 0) -> INPUT:
    ki = KEYBDINPUT(
        wVk=0,
        wScan=ord(char),
        dwFlags=flags | KEYEVENTF_UNICODE,
        time=0,
        dwExtraInfo=0,
    )
    return INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=ki))


def _mouse_event(flags: int) -> INPUT:
    mi = MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0)
    return INPUT(type=0, union=_INPUTUNION(mi=mi))


def press_key(name: str) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Key name is empty.")

    lower = name.lower()
    if lower in SPECIAL_KEYS:
        vk = SPECIAL_KEYS[lower]
        _send_input([_key_event(vk), _key_event(vk, KEYEVENTF_KEYUP)])
        return

    if lower.startswith("f") and lower[1:].isdigit():
        number = int(lower[1:])
        if 1 <= number <= 24:
            vk = 0x70 + (number - 1)
            _send_input([_key_event(vk), _key_event(vk, KEYEVENTF_KEYUP)])
            return

    if len(name) == 1:
        _press_char(name)
        return

    raise ValueError(f"Unsupported key name: {name}")


def _press_char(char: str) -> None:
    value = user32.VkKeyScanW(char)
    if value == -1:
        raise ValueError(f"Cannot map character: {char}")

    vk = value & 0xFF
    shift_state = (value >> 8) & 0xFF

    inputs: list[INPUT] = []
    if shift_state & 1:
        inputs.append(_key_event(VK_SHIFT))
    if shift_state & 2:
        inputs.append(_key_event(VK_CONTROL))
    if shift_state & 4:
        inputs.append(_key_event(VK_MENU))

    inputs.append(_key_event(vk))
    inputs.append(_key_event(vk, KEYEVENTF_KEYUP))

    if shift_state & 4:
        inputs.append(_key_event(VK_MENU, KEYEVENTF_KEYUP))
    if shift_state & 2:
        inputs.append(_key_event(VK_CONTROL, KEYEVENTF_KEYUP))
    if shift_state & 1:
        inputs.append(_key_event(VK_SHIFT, KEYEVENTF_KEYUP))

    _send_input(inputs)


def send_text(text: str, delay_ms: int = 0) -> None:
    delay = max(0, delay_ms) / 1000.0
    for char in text:
        _send_input([_unicode_event(char), _unicode_event(char, KEYEVENTF_KEYUP)])
        if delay:
            time.sleep(delay)


def set_clipboard_text(text: str) -> None:
    if not user32.OpenClipboard(None):
        raise RuntimeError("OpenClipboard failed.")
    try:
        if not user32.EmptyClipboard():
            raise RuntimeError("EmptyClipboard failed.")

        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        hglobal = kernel32.GlobalAlloc(0x0002, size)
        if not hglobal:
            raise RuntimeError("GlobalAlloc failed.")

        locked = kernel32.GlobalLock(hglobal)
        if not locked:
            raise RuntimeError("GlobalLock failed.")

        try:
            ctypes.memmove(locked, data, size)
        finally:
            kernel32.GlobalUnlock(hglobal)

        if not user32.SetClipboardData(13, hglobal):
            raise RuntimeError("SetClipboardData failed.")

        # Do not free hglobal after SetClipboardData; the system owns it.
    finally:
        user32.CloseClipboard()


def paste_from_clipboard() -> None:
    _send_input([
        _key_event(VK_CONTROL),
        _key_event(0x56),  # V
        _key_event(0x56, KEYEVENTF_KEYUP),
        _key_event(VK_CONTROL, KEYEVENTF_KEYUP),
    ])


def click_at(x: int, y: int, restore_position: bool = True) -> None:
    previous = wintypes.POINT()
    if restore_position:
        user32.GetCursorPos(ctypes.byref(previous))
    user32.SetCursorPos(x, y)
    _send_input([_mouse_event(MOUSEEVENTF_LEFTDOWN), _mouse_event(MOUSEEVENTF_LEFTUP)])
    if restore_position:
        user32.SetCursorPos(previous.x, previous.y)


def get_cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        raise RuntimeError("GetCursorPos failed.")
    return point.x, point.y
