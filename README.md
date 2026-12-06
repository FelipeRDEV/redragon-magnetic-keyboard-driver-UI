# Redragon Magnetic — web UI for Redragon Hall-effect keyboards

An open, single-file web interface for **Redragon magnetic (Hall-effect) keyboards**, built from
a reverse-engineering of the official *Redragon Driver* (v1.0.0.3). It talks to the keyboard
directly over **WebHID** from Chrome/Edge — no driver, no install — and is modeled on the
[Sayo Device](https://sayodevice.com) interface.

> **Tested model:** Redragon **K729RGB-M** (87-key, ABNT2, firmware 1.07, PID `FB52`).
> It should also work on other boards that use the same driver (VID `19F5`, PIDs `FB3A`, `AF08`, `FB52`, `AF28`),
> but only the K729RGB-M has been verified. Use at your own risk and make a backup first.

## Features

- **Live key travel**: every key shows its analog position in real time (bar inside the key, depth gauge and a scrolling graph).
- **Per-key performance**: actuation point (0.01–3.40 mm), Rapid Trigger (press/release sensitivity, continuous mode),
  top/bottom dead zones, switch type — edit one key, a selection or all keys; presets; Ctrl+Z / Ctrl+Y history.
- **Profiles** (0–3), general options (report rate, debounce, bottom rapid trigger, tachyon mode…).
- **Lighting**: light mode / brightness / speed / color, per-key colors (custom mode), side strips and arrow bar,
  effect preview in the page, and software animations over your custom colors (breathing, wave, reactive to touch…).
- **Calibration** (select keys, press to bottom, done).
- **Backup / restore** of a profile as JSON.
- **Key index mapping** tools (the firmware's per-key memory index is discovered by lighting LEDs — no guessing).

## How to use

1. Close the official Redragon Driver (it sits in the tray and holds the device).
2. Double-click `run.bat` (starts a tiny local server and opens the page in your browser), or run `create_shortcut.vbs`
   once to get a desktop shortcut with the Redragon icon. Python 3 is required for the local server;
   alternatively just open `redragon_web.html` directly in Chrome/Edge.
3. Click **Connect keyboard** and pick the keyboard in the browser prompt (it reconnects automatically afterwards).
4. First time: **Key map → Map by lights** (one keypress per key) so the page knows which memory slot is which physical key.
5. Select keys, drag the handles / type values, **Save**.

Everything saved with *Save*, *Apply mode* and *Send colors* is written to the keyboard's own memory and survives
closing the page, rebooting or moving the keyboard to another PC. Software lighting animations run only while the page is open.

## Files

| File | What it is |
|------|------------|
| `redragon_web.html` | The whole app (HTML/CSS/JS, WebHID). |
| `run.bat` / `create_shortcut.vbs` / `redragon.ico` | Windows launcher and desktop shortcut helper. |
| `redragon_protocol.py` | Reference Python implementation of the HID protocol (documented in the header). |
| `PROTOCOL.pt-BR.md` | Reverse-engineering notes (Portuguese). |

## Protocol in one paragraph

65-byte HID output reports: `00 55 <cmd> 00 <checksum> <len> <addr lo> <addr hi> 00 <data…>`; the keyboard answers with
`AA <cmd> …`. Commands include `0xA0/0xA1` (read/write 128 × 8-byte per-key performance records at `profile*0x400`),
`0x05/0x06` (profile config block: report rate, debounce, flags, lighting), `0x0A/0x0B` and `0xDD/0xDE` (per-key RGB),
`0x04` (status), `0xA8/0xA9` (calibration), `0xEE` (factory reset). The keyboard also streams unsolicited `0xA0`
reports with the HID usage and analog position of every key while it moves — that is what powers the live view.
Travel unit is 0.01 mm. See `redragon_protocol.py` for the exact record layout.

## Disclaimer

This is an independent project, not affiliated with or endorsed by Redragon. The icon belongs to Redragon.
Writing to the keyboard's memory is done exactly as the official driver does, but it is still reverse-engineered
software: keep a backup, and the official driver (or the `0xEE` factory reset) can always restore defaults.

## License

MIT
