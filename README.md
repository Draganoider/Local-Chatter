# Local Chatter

A small two-person voice-call app for Windows, designed for talking with a friend over a LAN — for example a Wi-Fi hotspot shared from a phone. No cloud service, no account, no Discord.

Built as a learning project: the goal is to keep every layer (audio capture, UDP transport, TCP control, GUI) transparent and readable rather than hiding behind a black-box framework.

## Status

Work in progress. Roadmap below.

| Phase | Scope | State |
|------:|-------|:-----:|
| 0 | Project scaffold + GUI window + TCP handshake | done |
| 1 | One-way audio (host mic → client speakers) | done |
| 2 | Two-way audio + jitter buffer + VAD with hangover/pre-roll | planned |
| 3 | GUI polish: volume slider, mute, status LED, device dropdowns, config persistence | planned |
| 4 | Robustness: heartbeat, audio-device-loss recovery, drift mitigation | planned |
| 5 | Stretch: µ-law / Opus compression, level meter | optional |

## Requirements

- Windows 10 / 11
- Python 3.11 or newer
- A working microphone and speakers (or, recommended, a headset)

## Install

```powershell
git clone https://github.com/<your-user>/local-chatter.git
cd local-chatter
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
```

Note: Microsoft Store Python (the one in `WindowsApps`) can be flaky for `pip install -e .`. If you have multiple Pythons, pick the python.org install explicitly:

```powershell
& "C:\Users\<you>\AppData\Local\Programs\Python\Python311\python.exe" -m venv .venv
```

## Run

One brother runs **host**, the other runs **client**. Easiest setup: the brother sharing the phone hotspot is the host.

```powershell
# Host
python -m local_chatter.main --mode host --name Alice

# Client (replace 192.168.x.x with the host's IPv4 from `ipconfig`)
python -m local_chatter.main --mode client --peer 192.168.x.x --name Bob
```

Both sides will get a small CTk window to choose mode, name, port, and (for the client) the host IP. Click **Start** on each side. The client connects to the host over TCP, both exchange names, then audio negotiation happens automatically over UDP.

To list your audio devices:

```powershell
python -m local_chatter.audio.devices
```

## Architecture

```
TCP control (port 50777, line-delimited JSON)
  └─ hello / audio_ready / bye / ping / pong

UDP audio (ephemeral ports, negotiated via audio_ready)
  └─ 6-byte header (uint16 seq, uint32 ts_ms) + 16-bit mono PCM, 16 kHz, 20 ms frames
```

Audio pipeline (per side):

```
Mic ─► sd.InputStream callback ─► (Phase 2: VAD) ─► send queue
                                                       │
                                                       ▼
                                                 UDP send thread
                                                       │
                                                ───────┴───────
                                                  (network)
                                                ───────┬───────
                                                       │
                                                 UDP recv thread
                                                       │
                                                       ▼
                                          (Phase 2: jitter buffer)
                                                       │
                                                       ▼
                              sd.OutputStream callback ─► gain × frame ─► Speakers
```

Threads + queues, not asyncio. PortAudio callbacks bridge poorly to asyncio, and Tk has its own event loop on the main thread. Each PortAudio callback writes/reads `bytes` from a thread-safe queue or deque; network threads do the I/O.

## Gotchas

1. **Windows Firewall.** First run will prompt to allow Python on private networks. Click **Allow**. If you click Cancel, UDP gets silently blocked. To add the rule manually:

   ```powershell
   New-NetFirewallRule -DisplayName "Local Chatter" -Direction Inbound -Protocol UDP -Action Allow -Program "<full path to python.exe in your .venv>"
   ```

2. **Hotspot client isolation.** Some Android hotspots block peer-to-peer traffic between two clients on the same hotspot. If `ping <host-ip>` from the client laptop fails, this is why. iOS Personal Hotspot generally allows it. Check the hotspot settings or try a different one.

3. **Use headphones.** No acoustic echo cancellation in v1. Open speakers + open mic = feedback loop.

4. **Audio device picked by name.** Device indices change between reboots; the app remembers the device by name in its config.

## Where it stores data

```
%APPDATA%\LocalChatter\config.json    # last host IP, port, username, device names
%APPDATA%\LocalChatter\logs\          # rotating log files
```

## License

[MIT](LICENSE) © 2026 Draganoider.

## Contributing

This is a personal learning project. Issues and PRs welcome but the architecture is intentionally constrained — see the design notes in the source. We deliberately chose `sounddevice` + raw UDP + `webrtcvad` over `aiortc`/WebRTC for transparency, not for production polish.
