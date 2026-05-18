#!/usr/bin/env python3
"""Native terminal voice listener for sending Codex Computer Use prompts."""

from __future__ import annotations

import argparse
import importlib.util
import re
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from server import SEND_MODES, build_codex_prompt, submit_to_codex


WAKE_WORD = "codex"
STOP_WORD = "over"
DEFAULT_RECORD_TIMEOUT_SECONDS = 20.0
LOCAL_ENGINE_SETUP = (
    "Cloud speech recognition is disabled. Install a local engine such as Whisper or PocketSphinx.\n"
    "Whisper: python3 -m pip install openai-whisper\n"
    "PocketSphinx: python3 -m pip install pocketsphinx"
)

BLOCKED_COMMAND_PATTERNS = (
    (r"\b(password|passcode|2fa|two factor|otp|secret)\b", "passwords or secrets"),
    (r"\b(pay|payment|purchase|buy|checkout|credit card|bank transfer|wire transfer)\b", "payments or purchases"),
    (r"\b(delete|erase|wipe|format|factory reset|rm -rf|empty trash)\b", "destructive actions"),
    (r"\b(shutdown|reboot|restart this mac|log out)\b", "system-destructive actions"),
)


@dataclass
class StateEvent:
    kind: str
    message: str
    command: str = ""


@dataclass
class VoiceStateMachine:
    record_timeout: float = DEFAULT_RECORD_TIMEOUT_SECONDS
    state: str = "IDLE"
    chunks: List[str] = field(default_factory=list)
    started_at: Optional[float] = None

    def process_transcript(self, text: str, now: Optional[float] = None) -> Optional[StateEvent]:
        now = time.monotonic() if now is None else now
        normalized = normalize_transcript(text)
        if not normalized:
            return None

        if self.state == "IDLE":
            split = split_at_word(normalized, WAKE_WORD)
            if split is None:
                return None

            self.state = "RECORDING"
            self.started_at = now
            self.chunks = []
            before_stop = self._append_until_stop(split[1])
            if before_stop is not None:
                return self._complete()
            return StateEvent("RECORDING", "RECORDING: capturing command until \"over\"")

        timeout = self.check_timeout(now)
        if timeout is not None:
            return timeout

        before_stop = self._append_until_stop(normalized)
        if before_stop is not None:
            return self._complete()

        return None

    def check_timeout(self, now: Optional[float] = None) -> Optional[StateEvent]:
        if self.state != "RECORDING" or self.started_at is None:
            return None

        now = time.monotonic() if now is None else now
        if now - self.started_at < self.record_timeout:
            return None

        self.reset()
        return StateEvent("ERROR", "ERROR: recording timed out before hearing \"over\"")

    def reset(self) -> None:
        self.state = "IDLE"
        self.chunks = []
        self.started_at = None

    def _append_until_stop(self, text: str) -> Optional[str]:
        split = split_at_word(text, STOP_WORD)
        if split is None:
            self._append(text)
            return None

        self._append(split[0])
        return split[0]

    def _append(self, text: str) -> None:
        clean = normalize_transcript(text)
        if clean:
            self.chunks.append(clean)

    def _complete(self) -> StateEvent:
        command = normalize_transcript(" ".join(self.chunks))
        self.reset()
        if not command:
            return StateEvent("DONE", "DONE: ignored empty command")
        return StateEvent("COMMAND", "SUBMITTING: sending to Codex", command)


def normalize_transcript(text: str) -> str:
    """Normalize recognized speech into stable command text."""
    lowered = text.lower()
    without_punctuation = re.sub(r"[^\w\s']", " ", lowered)
    return re.sub(r"\s+", " ", without_punctuation).strip()


def split_at_word(text: str, word: str) -> Optional[Tuple[str, str]]:
    words = normalize_transcript(text).split()
    try:
        index = words.index(word)
    except ValueError:
        return None
    return " ".join(words[:index]), " ".join(words[index + 1 :])


def safety_block_reason(command: str) -> Optional[str]:
    for pattern, reason in BLOCKED_COMMAND_PATTERNS:
        if re.search(pattern, command):
            return reason
    return None


def beep(enabled: bool) -> None:
    if enabled:
        print("\a", end="", flush=True)


def idle_status(args: argparse.Namespace) -> str:
    if args.hands_free:
        return "IDLE: listening in background for wake word"
    return "IDLE: listening for wake word"


def handle_event(event: StateEvent, args: argparse.Namespace) -> None:
    if event.kind == "RECORDING":
        beep(not args.no_beep)
        print(event.message, flush=True)
        return

    if event.kind in {"DONE", "ERROR"}:
        print(event.message, flush=True)
        print(idle_status(args), flush=True)
        return

    if event.kind != "COMMAND":
        return

    command = event.command.strip()
    if not command:
        print("DONE: ignored empty command", flush=True)
        print(idle_status(args), flush=True)
        return

    prompt = build_codex_prompt(command)
    blocked_reason = safety_block_reason(command)
    if blocked_reason is not None:
        print(
            "ERROR: refusing to automatically submit a command involving "
            f"{blocked_reason}.\nManual fallback prompt:\n{prompt}",
            flush=True,
        )
        print(idle_status(args), flush=True)
        return

    submitting_message = (
        "SUBMITTING: restoring Codex and sending prompt" if args.hands_free else event.message
    )
    print(submitting_message, flush=True)
    try:
        submit_to_codex(
            prompt,
            dry_run=args.dry_run,
            confirm_before_send=args.confirm_before_send,
            app_name=args.app_name,
            send_mode=args.send_mode,
            restore_target_window=args.restore_target_window,
            hands_free=args.hands_free,
        )
    except (KeyboardInterrupt, EOFError):
        print("\nERROR: send cancelled", flush=True)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", flush=True)
    else:
        beep(not args.no_beep)
        if args.dry_run:
            print("DONE: dry run complete", flush=True)
        elif args.send_mode == "paste-only":
            print("DONE: prompt pasted", flush=True)
        else:
            print("DONE: command submitted", flush=True)
    finally:
        print(idle_status(args), flush=True)


def transcribe_audio(recognizer: object, audio: object, engine: str, language: str) -> str:
    if engine == "google":
        raise RuntimeError(LOCAL_ENGINE_SETUP)

    engines = [engine]
    if engine == "auto":
        engines = []
        if importlib.util.find_spec("whisper") is not None:
            engines.append("whisper")
        if importlib.util.find_spec("pocketsphinx") is not None:
            engines.append("sphinx")
        if not engines:
            raise RuntimeError(LOCAL_ENGINE_SETUP)

    last_error: Optional[Exception] = None
    for candidate in engines:
        try:
            if candidate == "whisper":
                return recognizer.recognize_whisper(audio, language=language.split("-")[0])
            if candidate == "sphinx":
                return recognizer.recognize_sphinx(audio, language=language)
        except AttributeError as exc:
            last_error = exc
        except Exception as exc:  # SpeechRecognition exception classes are loaded dynamically.
            class_name = exc.__class__.__name__
            if class_name == "UnknownValueError":
                raise
            last_error = exc

    if last_error is not None:
        raise last_error
    raise RuntimeError(f"Unsupported speech recognition engine: {engine}")


def run_microphone_loop(args: argparse.Namespace) -> None:
    try:
        import speech_recognition as sr
    except ImportError as exc:
        raise RuntimeError(
            "Missing microphone dependency. Install SpeechRecognition and a microphone backend, "
            "for example: python3 -m pip install SpeechRecognition PyAudio"
        ) from exc

    state = VoiceStateMachine(record_timeout=args.record_timeout)
    recognizer = sr.Recognizer()

    print(idle_status(args), flush=True)
    with sr.Microphone(device_index=args.device_index) as source:
        if args.ambient_duration > 0:
            print("Calibrating microphone noise level...", flush=True)
            recognizer.adjust_for_ambient_noise(source, duration=args.ambient_duration)
            print(idle_status(args), flush=True)

        while True:
            timeout = state.check_timeout()
            if timeout is not None:
                handle_event(timeout, args)

            try:
                audio = recognizer.listen(
                    source,
                    timeout=args.listen_timeout,
                    phrase_time_limit=args.phrase_time_limit,
                )
            except sr.WaitTimeoutError:
                continue

            try:
                transcript = transcribe_audio(recognizer, audio, args.engine, args.language)
            except sr.UnknownValueError:
                continue
            except Exception as exc:
                print(f"ERROR: speech recognition failed: {exc}", flush=True)
                continue

            event = state.process_transcript(transcript)
            if event is not None:
                handle_event(event, args)


def run_once_text(args: argparse.Namespace) -> None:
    state = VoiceStateMachine(record_timeout=args.record_timeout)
    print(idle_status(args), flush=True)
    event = state.process_transcript(args.once_text, now=0.0)
    if event is not None:
        handle_event(event, args)
    else:
        print("DONE: no wake word detected", flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Native Codex voice activation daemon.")
    parser.add_argument(
        "--hands-free",
        action="store_true",
        help="Run with automatic Codex paste and submit: no dry-run, no confirmation.",
    )
    parser.add_argument(
        "--hands-free-send-mode",
        choices=("paste-enter", "paste-cmd-enter"),
        default="paste-enter",
        help="Send mode used by --hands-free. Default: paste-enter",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the Codex prompt without sending it.")
    parser.add_argument(
        "--confirm-before-send",
        action="store_true",
        help="Require pressing Enter before pasting and sending to Codex.",
    )
    parser.add_argument(
        "--paste-only",
        action="store_true",
        help="Activate Codex and paste the prompt without pressing Enter.",
    )
    parser.add_argument(
        "--send-mode",
        choices=SEND_MODES,
        default="paste-enter",
        help="How to submit after pasting. Default: paste-enter",
    )
    parser.add_argument(
        "--restore-target-window",
        action="store_true",
        default=None,
        help="Try to open, activate, and unminimize Codex before pasting.",
    )
    parser.add_argument(
        "--no-restore-target-window",
        action="store_false",
        dest="restore_target_window",
        help="Disable target app restore before pasting.",
    )
    parser.add_argument("--app-name", default="Codex", help="macOS app name to focus. Default: Codex")
    parser.add_argument(
        "--engine",
        default="auto",
        metavar="{auto,sphinx,whisper}",
        help="Local speech recognition engine. Default: auto",
    )
    parser.add_argument("--language", default="en-US", help="Speech recognition language. Default: en-US")
    parser.add_argument("--device-index", type=int, default=None, help="Optional microphone device index.")
    parser.add_argument("--listen-timeout", type=float, default=1.0, help="Seconds to wait for speech chunks.")
    parser.add_argument("--phrase-time-limit", type=float, default=5.0, help="Max seconds per speech chunk.")
    parser.add_argument(
        "--record-timeout",
        type=float,
        default=DEFAULT_RECORD_TIMEOUT_SECONDS,
        help="Seconds to wait for \"over\" after wake word.",
    )
    parser.add_argument("--ambient-duration", type=float, default=0.6, help="Seconds for noise calibration.")
    parser.add_argument("--no-beep", action="store_true", help="Disable terminal bell on wake and submit.")
    parser.add_argument(
        "--once-text",
        default="",
        help="Process a supplied transcript once for dry-run testing without the microphone.",
    )
    args = parser.parse_args()
    if args.engine in {"google", "cloud"}:
        parser.error("Cloud speech recognition is disabled. Install a local engine such as Whisper or PocketSphinx.")
    if args.engine not in {"auto", "sphinx", "whisper"}:
        parser.error("argument --engine: choose from auto, sphinx, whisper")
    if args.hands_free:
        args.dry_run = False
        args.confirm_before_send = False
        args.send_mode = args.hands_free_send_mode
    elif args.paste_only:
        args.send_mode = "paste-only"
    if args.restore_target_window is None:
        args.restore_target_window = args.hands_free
    return args


def main() -> None:
    args = parse_args()
    try:
        if args.once_text:
            run_once_text(args)
        else:
            run_microphone_loop(args)
    except KeyboardInterrupt:
        print("\nDONE: stopped", flush=True)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", flush=True)


if __name__ == "__main__":
    main()
