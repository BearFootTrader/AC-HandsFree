from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sounddevice as sd

from .audio import AudioRecorder, resample_audio
from .config import Config, load_config
from .dpi import enable_dpi_awareness
from .hotkey import HotkeyListener, parse_hotkey
from .input_injector import (
    click_at,
    paste_from_clipboard,
    press_key,
    send_text,
    set_clipboard_text,
)
from .stt import SpeechToText
from .window import is_target_window


def cli() -> None:
    enable_dpi_awareness()
    parser = argparse.ArgumentParser(description="Assetto Corsa voice-to-chat helper.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.toml"),
        help="Path to config.toml (default: ./config.toml)",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="List audio input devices and exit.",
    )
    args = parser.parse_args()

    if args.list_devices:
        _print_devices()
        return

    try:
        config = load_config(args.config)
    except Exception as exc:
        print(f"Config error: {exc}")
        sys.exit(1)

    _configure_logging(config)
    app = VoiceChatApp(config)
    app.run()


def _configure_logging(config: Config) -> None:
    logging.basicConfig(
        level=getattr(logging, config.app.log_level, logging.INFO),
        format="[%(asctime)s] %(levelname)s: %(message)s",
    )


def _print_devices() -> None:
    devices = sd.query_devices()
    for index, device in enumerate(devices):
        if device["max_input_channels"] > 0:
            print(f"{index}: {device['name']}")


class VoiceChatApp:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.recorder = AudioRecorder(
            sample_rate=config.recording.sample_rate,
            channels=config.recording.channels,
            device=config.recording.device,
            max_seconds=config.recording.max_seconds,
        )
        self.stt = SpeechToText(
            model_size=config.stt.model_size,
            device=config.stt.device,
            compute_type=config.stt.compute_type,
            beam_size=config.stt.beam_size,
            vad_filter=config.stt.vad_filter,
        )
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.recording_active = False
        self.processing_lock = threading.Lock()
        self.last_trigger = 0.0

    def run(self) -> None:
        hotkey = parse_hotkey(self.config.hotkey.key)
        listener = HotkeyListener(
            hotkey=hotkey,
            mode=self.config.hotkey.mode,
            on_start=self._start_recording,
            on_stop=self._stop_recording,
            on_toggle=self._toggle_recording,
        )

        logging.info("Ready. Hotkey: %s (%s)", self.config.hotkey.key, self.config.hotkey.mode)
        listener.start()

        try:
            listener.join()
        except KeyboardInterrupt:
            logging.info("Shutting down.")

    def _start_recording(self) -> None:
        if not self._cooldown_ok():
            return
        if self.recording_active:
            return
        self.recording_active = True
        logging.info("Recording...")
        try:
            self.recorder.start()
        except Exception as exc:
            self.recording_active = False
            logging.error("Failed to start recording: %s", exc)

    def _stop_recording(self) -> None:
        if not self.recording_active:
            return
        self.recording_active = False
        result = self.recorder.stop()
        if not result:
            return
        if result.status:
            logging.warning("Audio status: %s", result.status)
        if result.duration < self.config.recording.min_seconds:
            logging.info("Recording too short (%.2fs). Skipping.", result.duration)
            return

        self.executor.submit(self._process_audio, result.audio)

    def _toggle_recording(self) -> None:
        if self.recording_active:
            self._stop_recording()
        else:
            self._start_recording()

    def _process_audio(self, audio) -> None:
        if not self.processing_lock.acquire(blocking=False):
            logging.info("Busy. Skipping transcription.")
            return

        try:
            audio = resample_audio(audio, self.config.recording.sample_rate, 16000)
            text = self._transcribe(audio, sample_rate=16000)
            if not text:
                logging.info("No speech detected.")
                return

            if not is_target_window(self.config.app.only_when_window_title_contains):
                logging.info("Target window not active. Not sending chat.")
                return

            self._send_chat(text)
        finally:
            self.processing_lock.release()

    def _transcribe(self, audio, sample_rate: int) -> str:
        result = self.stt.transcribe(
            audio=audio,
            sample_rate=sample_rate,
            language=self.config.stt.language,
        )
        text = result.text.replace("\n", " ").strip()
        logging.info("Transcript: %s", text)
        return text

    def _send_chat(self, text: str) -> None:
        try:
            if self.config.chat.open_chat_key:
                logging.info("Chat: opening input with key '%s'.", self.config.chat.open_chat_key)
                press_key(self.config.chat.open_chat_key)
                time.sleep(self.config.chat.open_delay_ms / 1000.0)

            if self.config.chat.focus_click:
                if self.config.chat.focus_x is None or self.config.chat.focus_y is None:
                    raise ValueError("focus_click is true but focus_x/focus_y are not set.")
                logging.info(
                    "Chat: focusing at %s,%s.",
                    self.config.chat.focus_x,
                    self.config.chat.focus_y,
                )
                click_at(
                    self.config.chat.focus_x,
                    self.config.chat.focus_y,
                    restore_position=self.config.chat.restore_mouse_position,
                )
                time.sleep(self.config.chat.open_delay_ms / 1000.0)

            if self.config.chat.use_clipboard_paste:
                logging.info("Chat: pasting from clipboard.")
                set_clipboard_text(text)
                paste_from_clipboard()
            else:
                logging.info("Chat: typing text.")
                send_text(text, delay_ms=self.config.chat.type_delay_ms)

            if self.config.chat.send_delay_ms > 0:
                time.sleep(self.config.chat.send_delay_ms / 1000.0)

            if self.config.chat.send_key:
                logging.info("Chat: sending with key '%s'.", self.config.chat.send_key)
                press_key(self.config.chat.send_key)
            logging.info("Sent chat.")
        except Exception as exc:
            logging.error("Failed to send chat: %s", exc)

    def _cooldown_ok(self) -> bool:
        now = time.monotonic()
        cooldown = self.config.app.cooldown_ms / 1000.0
        if now - self.last_trigger < cooldown:
            return False
        self.last_trigger = now
        return True


if __name__ == "__main__":
    cli()
