# Codex Voice Activation

This is a local macOS voice listener for sending commands to the active Codex desktop app/thread.

The browser-button prototype is now only a debug UI. The primary workflow is:

```bash
python3 voice_daemon.py
```

The daemon continuously listens for `codex`, records until it hears `over`, then submits the captured command to Codex with this required prefix:

```text
@Computer Use computer use to complete this task:
```

Example:

```text
Spoken:    codex open Chrome and search for latest OpenAI Codex docs over
Submitted: @Computer Use computer use to complete this task: open chrome and search for latest openai codex docs
```

## Requirements

- macOS
- Python 3.9+
- Codex desktop app running
- Codex Computer Use plugin installed
- `speech_recognition` plus a microphone backend for native listening
- Microphone permission for Terminal/Python
- Accessibility permission for Terminal/Python so it can paste into Codex
- Screen Recording and Accessibility permissions for Codex itself, so Computer Use can operate the Mac

Install the Python microphone dependencies if needed:

```bash
python3 -m pip install SpeechRecognition PyAudio
```

`voice_daemon.py --engine auto` prefers local Whisper or PocketSphinx if those packages are installed, then falls back to SpeechRecognition's Google recognizer. No API keys or secrets are stored by this project.

## Run

```bash
python3 voice_daemon.py
```

## Hands-free usage

Run the daemon once, then say `codex ... over` without touching the keyboard or mouse:

```bash
python3 voice_daemon.py --hands-free
python3 voice_daemon.py --hands-free --hands-free-send-mode paste-cmd-enter
```

Hands-free mode activates Codex, pastes the final `@Computer Use computer use...` prompt, and submits it automatically. It requires:

- Codex app installed and allowed by macOS permissions
- Correct Codex thread open
- Terminal Accessibility permission
- Codex Computer Use permissions already configured

## Background listening and minimized Codex

Terminal does not need to stay focused after the daemon starts. The Python process keeps listening through the microphone while you work in Safari, Chrome, Notes, or another app. When the wake word is detected, the script restores Codex only long enough to paste and submit the prompt.

In hands-free mode the script tries to restore Codex if it is minimized. It will launch/reopen Codex, activate it, set the Codex process frontmost, and attempt to clear `AXMinimized` on Codex windows before pasting.

Required permissions:

- Terminal/Python: Microphone + Accessibility
- Codex: Accessibility + Screen Recording

If macOS blocks automation, re-toggle those permissions in System Settings, then restart Terminal and Codex.

Background-safe restore/paste/send test without using the microphone:

```bash
python3 voice_daemon.py --hands-free --once-text "codex open Notes and create a note called minimized codex test over"
```

Useful modes:

```bash
python3 voice_daemon.py --dry-run
python3 voice_daemon.py --confirm-before-send
python3 voice_daemon.py --dry-run --once-text "codex open notes and create a note called shopping list over"
python3 voice_daemon.py --paste-only --once-text "codex open Notes and create a note called paste only test over"
python3 voice_daemon.py --send-mode paste-enter
python3 voice_daemon.py --send-mode paste-cmd-enter
python3 voice_daemon.py --restore-target-window --send-mode paste-enter
```

Console states:

- `IDLE: listening for wake word`
- `IDLE: listening in background for wake word`
- `RECORDING: capturing command until "over"`
- `SUBMITTING: restoring Codex and sending prompt`
- `SUBMITTING: sending to Codex`
- `DONE: command submitted`
- `DONE` / `ERROR`

## Safety

Use `--dry-run` to see the final Codex prompt without sending it.

Use `--confirm-before-send` when running from a terminal if you want to press Enter before each command is sent.

Use `--paste-only` or `--send-mode paste-only` if you want the helper to focus Codex and paste the final prompt without pressing Enter. The default mode is `paste-enter`; `paste-cmd-enter` is available for Codex input fields that require Command+Enter to send.

The daemon refuses to automatically submit commands that appear to involve passwords, secrets, payments, purchases, or destructive system/file actions. It prints a manual fallback prompt instead.

## What This Tool Can And Cannot Do

This tool does not programmatically toggle Codex's internal Computer Use button or automate Codex's own Computer Use UI. It asks Codex to use Computer Use by submitting an `@Computer Use computer use...` prompt into the active thread.

Codex must be installed and the intended thread should be available. If Codex cannot be restored or focused, the daemon prints the full manual fallback prompt.

## Optional LaunchAgent

A template is included at:

```text
launchagents/com.codex.voice-daemon.plist.template
```

The template starts `voice_daemon.py --hands-free` at login.

Install it for login startup:

```bash
mkdir -p ~/Library/LaunchAgents
cp launchagents/com.codex.voice-daemon.plist.template ~/Library/LaunchAgents/com.codex.voice-daemon.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.codex.voice-daemon.plist
launchctl enable gui/$(id -u)/com.codex.voice-daemon
```

Logs:

```text
/tmp/codex-voice-daemon.log
/tmp/codex-voice-daemon.err
```

For initial permission setup, run `python3 voice_daemon.py --confirm-before-send` from Terminal first. LaunchAgents do not provide an interactive terminal for confirmation prompts.

## Browser Debug UI

The old browser workflow is still available for debugging:

```bash
python3 server.py --dry-run
```

Then open:

```text
http://127.0.0.1:8765
```

Click **Start listening** and say:

```text
codex open Notes and create a note called shopping list over
```

The browser page should not be required for the normal workflow.
