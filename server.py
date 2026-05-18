#!/usr/bin/env python3
"""Local bridge from browser speech recognition to the Codex desktop app."""

from __future__ import annotations

import argparse
import json
import subprocess
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
COMPUTER_USE_PREFIX = "@Computer Use computer use to complete this task: "
SEND_MODES = ("paste-only", "paste-enter", "paste-cmd-enter")


class VoiceRequestHandler(SimpleHTTPRequestHandler):
    dry_run = False
    prefix = COMPUTER_USE_PREFIX
    confirm_before_send = False
    app_name = "Codex"
    send_mode = "paste-enter"
    restore_target_window = False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def do_POST(self) -> None:
        if self.path != "/submit":
            self.send_error(404, "Unknown endpoint")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            command = str(payload.get("command", "")).strip()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"ok": False, "error": f"Bad request: {exc}"}, status=400)
            return

        if not command:
            self._send_json({"ok": False, "error": "No command was captured."}, status=400)
            return

        prompt = build_codex_prompt(command, self.prefix)
        print(f"\nCaptured command:\n{command}\n", flush=True)

        try:
            submit_to_codex(
                prompt,
                dry_run=self.dry_run,
                confirm_before_send=self.confirm_before_send,
                app_name=self.app_name,
                send_mode=self.send_mode,
                restore_target_window=self.restore_target_window,
            )
        except RuntimeError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        self._send_json({"ok": True, "dryRun": self.dry_run, "command": command})

    def _send_json(self, body: dict[str, Any], status: int = 200) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def build_codex_prompt(command: str, prefix: str = COMPUTER_USE_PREFIX) -> str:
    """Build the exact prompt submitted to Codex."""
    return f"{prefix}{command.strip()}"


def submit_to_codex(
    prompt: str,
    *,
    dry_run: bool = False,
    confirm_before_send: bool = False,
    app_name: str = "Codex",
    send_mode: str = "paste-enter",
    restore_target_window: bool = False,
    hands_free: bool = False,
) -> None:
    """Submit a prompt to Codex, or print it in dry-run mode."""
    validate_send_mode(send_mode)
    print_submission_summary(
        prompt,
        app_name=app_name,
        send_mode=send_mode,
        dry_run=dry_run,
        confirm_before_send=confirm_before_send,
    )

    if dry_run:
        return

    if confirm_before_send:
        input("Press Enter to send, or Ctrl-C to cancel. ")

    send_to_codex(
        prompt,
        app_name=app_name,
        send_mode=send_mode,
        restore_target_window=restore_target_window,
        hands_free=hands_free,
    )


def send_to_codex(
    prompt: str,
    *,
    app_name: str = "Codex",
    send_mode: str = "paste-enter",
    restore_target_window: bool = False,
    hands_free: bool = False,
) -> None:
    """Paste a prompt into the Codex app and optionally send it."""
    validate_send_mode(send_mode)
    app_literal = _applescript_string(app_name)
    not_running_literal = _applescript_string(f"{app_name} is not running")

    if hands_free:
        print(f"TARGET_APP: {app_name}", flush=True)

    if restore_target_window:
        restore_target(prompt, app_name, app_literal, hands_free=hands_free)
    else:
        check_script = f"""
tell application "System Events"
    if not (exists process {app_literal}) then error {not_running_literal}
end tell
"""
        check_result = subprocess.run(["osascript", "-e", check_script], capture_output=True, text=True)
        if check_result.returncode != 0:
            detail = check_result.stderr.strip() or check_result.stdout.strip() or "Unknown AppleScript error"
            raise RuntimeError(
                "Could not send the command to Codex. Make sure Codex is open and your "
                "terminal has Accessibility permission.\n"
                f"Manual fallback prompt:\n{prompt}\n"
                f"Details: {detail}"
            )

    try:
        subprocess.run(["pbcopy"], input=prompt, text=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            "Could not copy the command to the clipboard.\n"
            f"Manual fallback prompt:\n{prompt}\n"
            f"Details: {exc}"
        ) from exc

    print("ACTIVATING_CODEX", flush=True)
    activate_script = f"""
tell application {app_literal} to activate
delay 0.6
tell application "System Events"
    if exists process {app_literal} then set frontmost of process {app_literal} to true
end tell
delay 0.4
"""
    run_osascript(activate_script, prompt)

    print("PASTING_PROMPT", flush=True)
    paste_script = """
tell application "System Events"
    keystroke "v" using command down
    delay 0.3
end tell
"""
    run_osascript(paste_script, prompt)

    if send_mode == "paste-only":
        print("DONE", flush=True)
        return

    print("SENDING_PROMPT", flush=True)
    send_script = """
tell application "System Events"
    key code 36
    delay 0.2
end tell
"""
    if send_mode == "paste-cmd-enter":
        send_script = """
tell application "System Events"
    key code 36 using command down
    delay 0.2
end tell
"""
    run_osascript(send_script, prompt)
    print("DONE", flush=True)


def restore_target(prompt: str, app_name: str, app_literal: str, *, hands_free: bool) -> None:
    if hands_free:
        print("RESTORING_TARGET_WINDOW", flush=True)

    open_result = subprocess.run(["open", "-a", app_name], capture_output=True, text=True)
    if open_result.returncode != 0:
        detail = open_result.stderr.strip() or open_result.stdout.strip() or "Unknown open -a error"
        print(
            "WARNING: could not open target app before restore; continuing with AppleScript restore attempt.\n"
            f"Manual fallback prompt:\n{prompt}\n"
            f"Details: {detail}",
            flush=True,
        )

    restore_script = f"""
tell application {app_literal}
    launch
    reopen
    activate
end tell
delay 0.8
tell application "System Events"
    if exists process {app_literal} then
        tell process {app_literal}
            set frontmost to true
            try
                repeat with targetWindow in windows
                    try
                        set value of attribute "AXMinimized" of targetWindow to false
                    end try
                end repeat
            end try
        end tell
    else
        error { _applescript_string(f"{app_name} process is not running after launch") }
    end if
end tell
delay 0.8
"""
    result = subprocess.run(["osascript", "-e", restore_script], capture_output=True, text=True)
    if result.returncode == 0:
        return

    detail = result.stderr.strip() or result.stdout.strip() or "Unknown AppleScript error"
    print(
        "WARNING: target window restore failed; continuing with activate/paste attempt.\n"
        f"Manual fallback prompt:\n{prompt}\n"
        f"Details: {detail}",
        flush=True,
    )


def run_osascript(script: str, prompt: str) -> None:
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "Unknown AppleScript error"
        raise RuntimeError(
            "Could not send the command to Codex. Make sure Codex is open and your "
            "terminal has Accessibility permission.\n"
            f"Manual fallback prompt:\n{prompt}\n"
            f"Details: {detail}"
        )


def _applescript_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def validate_send_mode(send_mode: str) -> None:
    if send_mode not in SEND_MODES:
        raise RuntimeError(f"Unsupported send mode: {send_mode}")


def print_submission_summary(
    prompt: str,
    *,
    app_name: str,
    send_mode: str,
    dry_run: bool,
    confirm_before_send: bool,
) -> None:
    print(
        "\nSubmission details:"
        f"\nTarget app: {app_name}"
        f"\nFinal prompt: {prompt}"
        f"\nSend mode: {send_mode}"
        f"\nDry run: {str(dry_run).lower()}"
        f"\nConfirmation: {str(confirm_before_send).lower()}",
        flush=True,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Voice activation bridge for Codex Computer Use.")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind. Default: 127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="Port to bind. Default: 8765")
    parser.add_argument("--dry-run", action="store_true", help="Log commands without sending them to Codex.")
    parser.add_argument(
        "--prefix",
        default=COMPUTER_USE_PREFIX,
        help="Prompt prefix added before the captured voice command.",
    )
    parser.add_argument(
        "--confirm-before-send",
        action="store_true",
        help="Require pressing Enter in the terminal before sending to Codex.",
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
        help="Try to open, activate, and unminimize the target app before pasting.",
    )
    parser.add_argument("--app-name", default="Codex", help="macOS app name to focus. Default: Codex")
    args = parser.parse_args()
    if args.paste_only:
        args.send_mode = "paste-only"
    return args


def main() -> None:
    args = parse_args()
    VoiceRequestHandler.dry_run = args.dry_run
    VoiceRequestHandler.prefix = args.prefix
    VoiceRequestHandler.confirm_before_send = args.confirm_before_send
    VoiceRequestHandler.app_name = args.app_name
    VoiceRequestHandler.send_mode = args.send_mode
    VoiceRequestHandler.restore_target_window = args.restore_target_window

    server = ThreadingHTTPServer((args.host, args.port), VoiceRequestHandler)
    url = f"http://{args.host}:{args.port}"
    mode = "dry run" if args.dry_run else "Codex submit"
    print(f"Listening at {url} ({mode} mode)")
    print("Debug UI only: open that URL in Chrome, click Start listening, then say: codex ... over")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
