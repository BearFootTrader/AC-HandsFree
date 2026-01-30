from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

import sounddevice as sd

from .config import (
    AppConfig,
    ChatConfig,
    Config,
    HotkeyConfig,
    RecordingConfig,
    SttConfig,
    load_config,
    save_config,
)
from .dpi import enable_dpi_awareness
from .input_injector import (
    click_at,
    get_cursor_pos,
    paste_from_clipboard,
    press_key,
    send_text,
    set_clipboard_text,
)
from .window import get_foreground_window_title


BASE_DIR = Path(__file__).resolve().parents[2]
CONFIG_PATH = BASE_DIR / "config.toml"


class VoiceChatUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("AC Voice Chat")
        self.resizable(False, False)
        self.configure(background="#0f1115")

        self.process: subprocess.Popen | None = None
        self.last_started_admin = False
        self.device_options = self._load_devices()

        self._build_vars()
        self._build_style()
        self._build_ui()
        self._load_config()
        self._refresh_status()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_vars(self) -> None:
        self.log_level = tk.StringVar(value="INFO")
        self.window_title = tk.StringVar(value="Assetto Corsa")
        self.cooldown_ms = tk.StringVar(value="500")

        self.hotkey_mode = tk.StringVar(value="hold")
        self.hotkey_key = tk.StringVar(value="F9")

        self.sample_rate = tk.StringVar(value="16000")
        self.channels = tk.StringVar(value="1")
        self.device_label = tk.StringVar(value="Default (system)")
        self.max_seconds = tk.StringVar(value="8")
        self.min_seconds = tk.StringVar(value="0.3")

        self.model_size = tk.StringVar(value="small")
        self.stt_device = tk.StringVar(value="cpu")
        self.compute_type = tk.StringVar(value="int8")
        self.language = tk.StringVar(value="")
        self.beam_size = tk.StringVar(value="5")
        self.vad_filter = tk.BooleanVar(value=True)

        self.open_chat_key = tk.StringVar(value="")
        self.send_key = tk.StringVar(value="enter")
        self.open_delay_ms = tk.StringVar(value="150")
        self.type_delay_ms = tk.StringVar(value="1")
        self.send_delay_ms = tk.StringVar(value="80")
        self.use_clipboard = tk.BooleanVar(value=True)
        self.focus_click = tk.BooleanVar(value=True)
        self.focus_x = tk.StringVar(value="0")
        self.focus_y = tk.StringVar(value="0")
        self.restore_mouse = tk.BooleanVar(value=True)
        self.test_message = tk.StringVar(value="Test message from AC Voice Chat")

        self.ac_process_status = tk.StringVar(value="Checking...")
        self.foreground_title = tk.StringVar(value="")
        self.target_match = tk.StringVar(value="Checking...")

        self.run_as_admin = tk.BooleanVar(value=True)

    def _build_ui(self) -> None:
        padding = {"padx": 16, "pady": 8}

        header = ttk.Frame(self)
        header.pack(fill="x", padx=16, pady=(16, 8))
        ttk.Label(header, text="AC Voice Chat", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Push-to-talk transcription and chat injection",
            style="Subheader.TLabel",
        ).pack(anchor="w")

        notebook = ttk.Notebook(self, style="Modern.TNotebook")
        notebook.pack(fill="both", expand=True, **padding)

        tab_general = ttk.Frame(notebook)
        tab_audio = ttk.Frame(notebook)
        tab_stt = ttk.Frame(notebook)
        tab_chat = ttk.Frame(notebook)
        notebook.add(tab_general, text="General")
        notebook.add(tab_audio, text="Audio")
        notebook.add(tab_stt, text="Speech")
        notebook.add(tab_chat, text="Chat")

        self._section_general(tab_general)
        self._section_audio(tab_audio)
        self._section_stt(tab_stt)
        self._section_chat(tab_chat)

        status_frame = ttk.LabelFrame(self, text="Status", style="Card.TLabelframe")
        status_frame.pack(fill="x", padx=16, pady=(0, 8))
        self._row(status_frame, "AC process", ttk.Label(status_frame, textvariable=self.ac_process_status))
        self._row(status_frame, "Foreground window", ttk.Label(status_frame, textvariable=self.foreground_title))
        self._row(status_frame, "Target match", ttk.Label(status_frame, textvariable=self.target_match))

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=16, pady=(0, 16))
        ttk.Button(actions, text="Save Config", command=self._save, style="Ghost.TButton").pack(side="left")
        ttk.Button(actions, text="Start", command=self._start_app, style="Primary.TButton").pack(side="left", padx=8)
        ttk.Button(actions, text="Stop", command=self._stop_app, style="Ghost.TButton").pack(side="left")

        self.status = tk.StringVar(value="Idle")
        ttk.Label(actions, textvariable=self.status, style="Status.TLabel").pack(side="right")

    def _build_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        base_bg = "#0f1115"
        panel_bg = "#151823"
        text_fg = "#e6e8ef"
        muted_fg = "#9aa3b2"
        accent = "#4da3ff"
        border = "#23283a"

        style.configure(".", background=base_bg, foreground=text_fg, fieldbackground=panel_bg)
        style.configure("TFrame", background=base_bg)
        style.configure("TLabel", background=base_bg, foreground=text_fg)
        style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Subheader.TLabel", foreground=muted_fg, font=("Segoe UI", 10))
        style.configure("Status.TLabel", foreground=muted_fg)

        style.configure("TEntry", fieldbackground=panel_bg, foreground=text_fg, bordercolor=border)
        style.configure("TCombobox", fieldbackground=panel_bg, foreground=text_fg)

        style.configure(
            "Primary.TButton",
            background=accent,
            foreground="#0b0f16",
            padding=(16, 8),
            borderwidth=0,
        )
        style.map("Primary.TButton", background=[("active", "#6bb5ff")])

        style.configure(
            "Ghost.TButton",
            background=panel_bg,
            foreground=text_fg,
            padding=(14, 8),
            borderwidth=1,
        )
        style.map("Ghost.TButton", background=[("active", "#1c2130")])

        style.configure("Modern.TNotebook", background=base_bg, borderwidth=0)
        style.configure("Modern.TNotebook.Tab", background=panel_bg, foreground=text_fg, padding=(12, 6))
        style.map("Modern.TNotebook.Tab", background=[("selected", "#1b2030")])

        style.configure("Card.TLabelframe", background=base_bg, foreground=text_fg)
        style.configure("Card.TLabelframe.Label", background=base_bg, foreground=muted_fg)
        style.configure("TLabelframe", background=base_bg, foreground=text_fg)
        style.configure("TLabelframe.Label", background=base_bg, foreground=muted_fg)

    def _section_general(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="App")
        frame.pack(fill="x", padx=12, pady=12)

        self._row(frame, "Log level", ttk.Combobox(frame, textvariable=self.log_level, values=["DEBUG", "INFO", "WARNING", "ERROR"], state="readonly"))
        self._row(frame, "Window title contains", ttk.Entry(frame, textvariable=self.window_title, width=30))
        self._row(frame, "Cooldown (ms)", ttk.Entry(frame, textvariable=self.cooldown_ms, width=10))

        hotkey = ttk.LabelFrame(parent, text="Hotkey")
        hotkey.pack(fill="x", padx=12, pady=12)
        self._row(hotkey, "Mode", ttk.Combobox(hotkey, textvariable=self.hotkey_mode, values=["hold", "toggle"], state="readonly"))
        self._row(hotkey, "Key", ttk.Entry(hotkey, textvariable=self.hotkey_key, width=10))

        launch = ttk.LabelFrame(parent, text="Launch")
        launch.pack(fill="x", padx=12, pady=12)
        self._row(launch, "Run as admin (Windows)", ttk.Checkbutton(launch, variable=self.run_as_admin))

    def _section_audio(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Recording")
        frame.pack(fill="x", padx=12, pady=12)

        device_values = list(self.device_options.keys())
        device_box = ttk.Combobox(frame, textvariable=self.device_label, values=device_values, state="readonly", width=40)

        self._row(frame, "Input device", device_box)
        self._row(frame, "Sample rate", ttk.Entry(frame, textvariable=self.sample_rate, width=10))
        self._row(frame, "Channels", ttk.Entry(frame, textvariable=self.channels, width=10))
        self._row(frame, "Max seconds", ttk.Entry(frame, textvariable=self.max_seconds, width=10))
        self._row(frame, "Min seconds", ttk.Entry(frame, textvariable=self.min_seconds, width=10))

    def _section_stt(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Speech-to-text")
        frame.pack(fill="x", padx=12, pady=12)

        model_values = ["tiny", "base", "small", "medium", "large-v3"]
        compute_values = ["int8", "int8_float16", "float16", "float32"]

        self._row(frame, "Model size", ttk.Combobox(frame, textvariable=self.model_size, values=model_values, state="readonly"))
        self._row(frame, "Device", ttk.Combobox(frame, textvariable=self.stt_device, values=["cpu", "cuda"], state="readonly"))
        self._row(frame, "Compute type", ttk.Combobox(frame, textvariable=self.compute_type, values=compute_values, state="readonly"))
        self._row(frame, "Language (optional)", ttk.Entry(frame, textvariable=self.language, width=10))
        self._row(frame, "Beam size", ttk.Entry(frame, textvariable=self.beam_size, width=10))
        self._row(frame, "VAD filter", ttk.Checkbutton(frame, variable=self.vad_filter))

    def _section_chat(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Chat")
        frame.pack(fill="x", padx=12, pady=12)

        self._row(frame, "Open chat key", ttk.Entry(frame, textvariable=self.open_chat_key, width=10))
        self._row(frame, "Send key", ttk.Entry(frame, textvariable=self.send_key, width=10))
        self._row(frame, "Open delay (ms)", ttk.Entry(frame, textvariable=self.open_delay_ms, width=10))
        self._row(frame, "Type delay (ms)", ttk.Entry(frame, textvariable=self.type_delay_ms, width=10))
        self._row(frame, "Send delay (ms)", ttk.Entry(frame, textvariable=self.send_delay_ms, width=10))
        self._row(frame, "Use clipboard paste", ttk.Checkbutton(frame, variable=self.use_clipboard))
        self._row(frame, "Click to focus", ttk.Checkbutton(frame, variable=self.focus_click))
        self._row(frame, "Focus X", ttk.Entry(frame, textvariable=self.focus_x, width=10))
        self._row(frame, "Focus Y", ttk.Entry(frame, textvariable=self.focus_y, width=10))
        self._row(frame, "Restore mouse", ttk.Checkbutton(frame, variable=self.restore_mouse))
        self._row(frame, "Test message", ttk.Entry(frame, textvariable=self.test_message, width=36))

        capture = ttk.Button(frame, text="Capture Cursor Position", command=self._capture_cursor)
        capture.grid(row=10, column=0, columnspan=2, sticky="w", padx=8, pady=6)
        note = ttk.Label(
            frame,
            text="Click capture, then move cursor to the chat box within 3 seconds.",
        )
        note.grid(row=11, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 6))
        ttk.Button(frame, text="Test Chat", command=self._test_chat, style="Primary.TButton").grid(
            row=12, column=0, columnspan=2, sticky="w", padx=8, pady=6
        )

    def _row(self, parent: ttk.Frame, label: str, widget: ttk.Widget) -> None:
        row = parent.grid_size()[1]
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=8, pady=4)
        widget.grid(row=row, column=1, sticky="w", padx=8, pady=4)

    def _capture_cursor(self) -> None:
        self.status.set("Move cursor to chat input. Capturing in 3 seconds...")
        self.after(3000, self._do_capture_cursor)

    def _do_capture_cursor(self) -> None:
        try:
            x, y = get_cursor_pos()
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to read cursor position: {exc}")
            return
        self.focus_x.set(str(x))
        self.focus_y.set(str(y))
        self.status.set(f"Captured cursor: {x}, {y}")

    def _test_chat(self) -> None:
        try:
            config = self._gather_config()
        except ValueError as exc:
            messagebox.showerror("Invalid config", str(exc))
            return

        message = self.test_message.get().strip()
        if not message:
            messagebox.showerror("Test message", "Please enter a test message.")
            return

        try:
            if config.chat.open_chat_key:
                press_key(config.chat.open_chat_key)
                time.sleep(config.chat.open_delay_ms / 1000.0)

            if config.chat.focus_click:
                if config.chat.focus_x is None or config.chat.focus_y is None:
                    raise ValueError("Focus click is enabled but focus_x/focus_y are not set.")
                click_at(
                    config.chat.focus_x,
                    config.chat.focus_y,
                    restore_position=config.chat.restore_mouse_position,
                )
                time.sleep(config.chat.open_delay_ms / 1000.0)

            if config.chat.use_clipboard_paste:
                set_clipboard_text(message)
                paste_from_clipboard()
            else:
                send_text(message, delay_ms=config.chat.type_delay_ms)

            if config.chat.send_delay_ms > 0:
                time.sleep(config.chat.send_delay_ms / 1000.0)

            if config.chat.send_key:
                press_key(config.chat.send_key)

            self.status.set("Test chat sent")
        except Exception as exc:
            messagebox.showerror("Test chat failed", str(exc))

    def _refresh_status(self) -> None:
        try:
            running = _is_process_running(["acs.exe", "acs_x64.exe"])
            self.ac_process_status.set("Running" if running else "Not running")
        except Exception:
            self.ac_process_status.set("Unknown")

        title = get_foreground_window_title()
        if not title:
            self.foreground_title.set("(none)")
        else:
            self.foreground_title.set(_trim(title, 60))

        target = self.window_title.get().strip()
        if not target:
            self.target_match.set("Any (disabled)")
        else:
            self.target_match.set("Yes" if target.lower() in title.lower() else "No")

        self.after(1500, self._refresh_status)

    def _load_config(self) -> None:
        if not CONFIG_PATH.exists():
            return
        try:
            config = load_config(CONFIG_PATH)
        except Exception as exc:
            messagebox.showerror("Config error", str(exc))
            return

        self.log_level.set(config.app.log_level)
        self.window_title.set(config.app.only_when_window_title_contains or "")
        self.cooldown_ms.set(str(config.app.cooldown_ms))

        self.hotkey_mode.set(config.hotkey.mode)
        self.hotkey_key.set(config.hotkey.key)

        self.sample_rate.set(str(config.recording.sample_rate))
        self.channels.set(str(config.recording.channels))
        self.device_label.set(self._device_label(config.recording.device))
        self.max_seconds.set(str(config.recording.max_seconds))
        self.min_seconds.set(str(config.recording.min_seconds))

        self.model_size.set(config.stt.model_size)
        self.stt_device.set(config.stt.device)
        self.compute_type.set(config.stt.compute_type)
        self.language.set(config.stt.language or "")
        self.beam_size.set(str(config.stt.beam_size))
        self.vad_filter.set(config.stt.vad_filter)

        self.open_chat_key.set(config.chat.open_chat_key or "")
        self.send_key.set(config.chat.send_key)
        self.open_delay_ms.set(str(config.chat.open_delay_ms))
        self.type_delay_ms.set(str(config.chat.type_delay_ms))
        self.send_delay_ms.set(str(config.chat.send_delay_ms))
        self.use_clipboard.set(config.chat.use_clipboard_paste)
        self.focus_click.set(config.chat.focus_click)
        self.focus_x.set(str(config.chat.focus_x or 0))
        self.focus_y.set(str(config.chat.focus_y or 0))
        self.restore_mouse.set(config.chat.restore_mouse_position)

    def _save(self) -> None:
        try:
            config = self._gather_config()
        except ValueError as exc:
            messagebox.showerror("Invalid config", str(exc))
            return

        save_config(CONFIG_PATH, config)
        self.status.set("Config saved")

    def _gather_config(self) -> Config:
        return Config(
            app=AppConfig(
                log_level=self.log_level.get().strip() or "INFO",
                only_when_window_title_contains=self.window_title.get().strip() or None,
                cooldown_ms=_parse_int(self.cooldown_ms.get(), "Cooldown (ms)"),
            ),
            hotkey=HotkeyConfig(
                mode=self.hotkey_mode.get().strip() or "hold",
                key=self.hotkey_key.get().strip() or "F9",
            ),
            recording=RecordingConfig(
                sample_rate=_parse_int(self.sample_rate.get(), "Sample rate"),
                channels=_parse_int(self.channels.get(), "Channels"),
                device=self._device_value(self.device_label.get()),
                max_seconds=_parse_float(self.max_seconds.get(), "Max seconds"),
                min_seconds=_parse_float(self.min_seconds.get(), "Min seconds"),
            ),
            stt=SttConfig(
                model_size=self.model_size.get().strip() or "small",
                device=self.stt_device.get().strip() or "cpu",
                compute_type=self.compute_type.get().strip() or "int8",
                language=self.language.get().strip() or None,
                beam_size=_parse_int(self.beam_size.get(), "Beam size"),
                vad_filter=bool(self.vad_filter.get()),
            ),
            chat=ChatConfig(
                open_chat_key=self.open_chat_key.get().strip() or None,
                send_key=self.send_key.get().strip() or "enter",
                open_delay_ms=_parse_int(self.open_delay_ms.get(), "Open delay (ms)"),
                type_delay_ms=_parse_int(self.type_delay_ms.get(), "Type delay (ms)"),
                send_delay_ms=_parse_int(self.send_delay_ms.get(), "Send delay (ms)"),
                use_clipboard_paste=bool(self.use_clipboard.get()),
                focus_click=bool(self.focus_click.get()),
                focus_x=_parse_optional_int(self.focus_x.get()),
                focus_y=_parse_optional_int(self.focus_y.get()),
                restore_mouse_position=bool(self.restore_mouse.get()),
            ),
        )

    def _start_app(self) -> None:
        if self.process and self.process.poll() is None:
            self.status.set("Already running")
            return
        self._save()
        if sys.platform.startswith("win") and self.run_as_admin.get():
            if self._start_admin():
                self.status.set("Started (admin)")
                self.last_started_admin = True
            else:
                self.status.set("Admin start failed")
            return

        creationflags = 0
        if sys.platform.startswith("win"):
            creationflags = subprocess.CREATE_NEW_CONSOLE
        self.process = subprocess.Popen(
            [sys.executable, "-m", "ac_voice_chat"],
            cwd=str(BASE_DIR),
            creationflags=creationflags,
        )
        self.status.set("Running")
        self.last_started_admin = False

    def _stop_app(self) -> None:
        if self.last_started_admin and (not self.process or self.process.poll() is not None):
            messagebox.showinfo(
                "Stop",
                "The app was started as admin in a separate console. Close that console to stop it.",
            )
            return
        if not self.process or self.process.poll() is not None:
            self.status.set("Stopped")
            return
        self.process.terminate()
        self.status.set("Stopped")

    def _on_close(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
        self.destroy()

    def _start_admin(self) -> bool:
        if not sys.platform.startswith("win"):
            return False
        command = (
            "Start-Process -Verb RunAs "
            f"-FilePath '{sys.executable}' "
            "-ArgumentList '-m ac_voice_chat' "
            f"-WorkingDirectory '{BASE_DIR}'"
        )
        try:
            subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return True
        except Exception as exc:
            messagebox.showerror("Admin start failed", str(exc))
            return False

    def _load_devices(self) -> dict[str, int | None]:
        options: dict[str, int | None] = {"Default (system)": None}
        try:
            devices = sd.query_devices()
        except Exception:
            return options
        for index, device in enumerate(devices):
            if device.get("max_input_channels", 0) > 0:
                label = f"{index}: {device.get('name', 'Unknown')}"
                options[label] = index
        return options

    def _device_label(self, device: str | int | None) -> str:
        if device is None or device == "":
            return "Default (system)"
        if isinstance(device, int):
            for label, value in self.device_options.items():
                if value == device:
                    return label
            return f"{device}: (unknown)"
        return str(device)

    def _device_value(self, label: str) -> str | int | None:
        if label in self.device_options:
            return self.device_options[label]
        if label.strip() == "":
            return None
        if label.isdigit():
            return int(label)
        return label


def _parse_int(value: str, label: str) -> int:
    text = value.strip()
    if text == "":
        raise ValueError(f"{label} is required.")
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError(f"{label} must be an integer.") from exc


def _parse_float(value: str, label: str) -> float:
    text = value.strip()
    if text == "":
        raise ValueError(f"{label} is required.")
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc


def _parse_optional_int(value: str) -> int | None:
    text = value.strip()
    if text == "":
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError("Focus coordinates must be integers.") from exc


def _is_process_running(names: list[str]) -> bool:
    creationflags = 0
    if sys.platform.startswith("win"):
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        output = subprocess.check_output(
            ["tasklist"],
            text=True,
            creationflags=creationflags,
        )
    except Exception:
        return False
    lower = output.lower()
    return any(name.lower() in lower for name in names)


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def main() -> None:
    enable_dpi_awareness()
    app = VoiceChatUI()
    app.mainloop()


if __name__ == "__main__":
    main()
