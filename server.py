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


class VoiceRequestHandler(SimpleHTTPRequestHandler):
    dry_run = False
    prefix = COMPUTER_USE_PREFIX
    confirm_before_send = False
    app_name = "Codex"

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

        if not self.dry_run:
            try:
                submit_to_codex(
                    prompt,
                    confirm_before_send=self.confirm_before_send,
                    app_name=self.app_name,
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
) -> None:
    """Submit a prompt to Codex, or print it in dry-run mode."""
    if dry_run:
        print(f"DRY RUN prompt:\n{prompt}", flush=True)
        return

    if confirm_before_send:
        print(f"Ready to send to {app_name}:\n{prompt}", flush=True)
        input("Press Enter to send, or Ctrl-C to cancel. ")

    send_to_codex(prompt, app_name=app_name)


def send_to_codex(prompt: str, *, app_name: str = "Codex") -> None:
    """Paste a prompt into the Codex app and press Return."""
    app_literal = _applescript_string(app_name)
    not_running_literal = _applescript_string(f"{app_name} is not running")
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

    subprocess.run(["pbcopy"], input=prompt, text=True, check=True)

    script = f"""
tell application {app_literal} to activate
delay 0.4
tell application "System Events"
    keystroke "v" using command down
    delay 0.1
    key code 36
end tell
"""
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
    parser.add_argument("--app-name", default="Codex", help="macOS app name to focus. Default: Codex")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    VoiceRequestHandler.dry_run = args.dry_run
    VoiceRequestHandler.prefix = args.prefix
    VoiceRequestHandler.confirm_before_send = args.confirm_before_send
    VoiceRequestHandler.app_name = args.app_name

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
