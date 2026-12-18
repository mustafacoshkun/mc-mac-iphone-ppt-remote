# mc-mac-iphone-ppt-remote

Control a PowerPoint slide show on your Mac from your iPhone's browser. No app to install on the phone: scan a QR code in the terminal and the remote opens in the browser.

## Features

- Lists the open presentations; start any of them from the first slide or from the slide selected in the editor.
- Picks up a show that was started on the Mac.
- Next / back that step through animations one at a time, like the arrow keys.
- Current slide number, a show timer and the speaker notes of the current slide, plus the first sentence of the next slide's notes.
- Jump to a slide by number.
- Black screen, white screen and End show.
- Laser pointer: use the phone as a touchpad and a red dot moves on the projected show. Sensitivity can be adjusted, and the screen is found automatically or chosen by hand.
- When the show ends, the phone goes back to the list. If the connection drops, the phone reconnects on its own.

## Requirements

- macOS with Microsoft PowerPoint
- Python 3.12 ([uv](https://github.com/astral-sh/uv) is used if installed)
- iPhone (or any phone) on the same network as the Mac, or connected to it with [Tailscale](https://tailscale.com)

## Install

```sh
git clone https://github.com/mustafacoshkun/mc-mac-iphone-ppt-remote.git
cd mc-mac-iphone-ppt-remote
./install.sh
```

This creates `.venv`, installs the dependencies and links `mcremote` into `~/.local/bin`.

## Usage

```sh
mcremote start      # start a session and print QR codes
mcremote stop       # stop it from any terminal
mcremote status     # is a session running?
mcremote help
```

1. Open your presentations in PowerPoint and connect the projector.
2. Run `mcremote start` in Terminal (or iTerm).
3. Scan the QR code with the phone camera. One QR code is printed for each address the Mac can be reached at: local network and Tailscale.
4. Choose a presentation and tap **From start** or **From slide N**.

Turn off Auto-Lock on the phone during a talk. Browsers do not allow keeping the screen awake over plain HTTP.

## macOS permissions

The first time it runs, macOS asks for permissions. Give them to the terminal app that runs `mcremote`:

- **Automation:** Microsoft PowerPoint and System Events
- **Accessibility:** needed to send the arrow keys to the show

You can find these in System Settings → Privacy & Security.

## Connecting

- **Same Wi-Fi:** scan the local network QR code.
- **iPhone hotspot:** connect the Mac to the phone's hotspot and scan the local network QR code. This is useful when the venue's Wi-Fi does not let devices see each other.
- **Different networks:** turn on Tailscale on both devices and scan the Tailscale QR code.

## Security

- Every `start` creates a new random token. It is only shown in the QR code in the terminal, and requests without it are refused.
- The first phone that connects is paired with the session; other devices are refused.
- The connection is plain HTTP. Anyone on the same network can read the traffic.

## License

MIT
