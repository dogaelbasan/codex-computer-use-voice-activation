# Codex Voice Activation

A local-only macOS voice activation bridge for Codex Computer Use, powered by Whisper.

The daemon listens for spoken commands in this form:

```text
codex ... over
```

It transcribes the command locally with Whisper, removes the wake word and stop word, then sends the result to the active Codex thread with this required prefix:

```text
@Computer Use computer use to complete this task:
```

Example:

```text
Spoken:    codex open Notes and create a note called voice test over
Submitted: @Computer Use computer use to complete this task: open notes and create a note called voice test
```

No audio is intentionally sent to cloud speech APIs. Google/cloud fallback is disabled. Codex must already have Computer Use installed/configured and macOS permissions granted.

## Installation

Install system audio support:

```bash
brew install ffmpeg
```

Install Python dependencies:

```bash
python3 -m pip install SpeechRecognition PyAudio openai-whisper soundfile
```

If `soundfile` fails to install or import:

```bash
brew install libsndfile
python3 -m pip install soundfile
```

## Usage

Start hands-free listening with Whisper:

```bash
python3 voice_daemon.py --hands-free --engine whisper
```

Then say:

```text
codex open Notes and create a note called voice test over
```

Dry-run test without microphone input:

```bash
python3 voice_daemon.py --dry-run --engine whisper --once-text "codex open Notes and create a note called dry run test over"
```

Hands-free live mode:

```bash
python3 voice_daemon.py --hands-free --engine whisper
```

## Local-Only Speech

Whisper runs locally on your Mac. The daemon does not intentionally send audio to cloud speech APIs, and it does not fall back to Google/cloud recognizers.

`--engine auto` is still available, but it only tries local engines. Whisper is the recommended and primary supported path. PocketSphinx remains available through `--engine sphinx` as a local fallback, but it is not the recommended default.

## Permissions

Grant these before relying on hands-free mode:

- Terminal/Python: Microphone + Accessibility
- Codex: Accessibility + Screen Recording
- Codex Computer Use plugin/configuration must already be enabled

If macOS blocks automation, re-toggle the permissions in System Settings, then restart Terminal and Codex.

## Debug Modes

```bash
python3 voice_daemon.py --dry-run --engine whisper
python3 voice_daemon.py --paste-only --engine whisper
python3 voice_daemon.py --confirm-before-send --engine whisper
python3 voice_daemon.py --send-mode paste-enter --engine whisper
python3 voice_daemon.py --send-mode paste-cmd-enter --engine whisper
```

- `--dry-run` prints the final Codex prompt without sending it.
- `--paste-only` restores Codex and pastes the prompt without pressing Enter.
- `--confirm-before-send` waits for Enter in the terminal before pasting/sending.
- `--send-mode paste-enter` sends with Enter after paste.
- `--send-mode paste-cmd-enter` sends with Command+Enter after paste.

## Known Limitations

- Codex must be open or restorable by macOS automation.
- The intended Codex thread should be available.
- macOS permissions can block restore, paste, or send.
- Whisper may use more CPU than cloud recognizers, but keeps recognition local.
- The tool does not toggle Codex's internal Computer Use UI; it requests Computer Use by submitting the `@Computer Use computer use...` prompt.

## Optional LaunchAgent

A template is included at:

```text
launchagents/com.codex.voice-daemon.plist.template
```

The template starts `voice_daemon.py --hands-free` at login. Edit the template paths before installing it.

## Browser Debug UI

The old browser workflow is still available only for debugging:

```bash
python3 server.py --dry-run
```

Then open:

```text
http://127.0.0.1:8765
```
