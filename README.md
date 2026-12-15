# Android ↔ MacBook connector

Move files between an Android phone and a Mac over the home Wi-Fi, with no cloud
upload and nothing to install on either device. The Mac runs a small server; each
device uses a page in its browser.

## Use

On the Mac:

```bash
python3 connector.py
```

This opens the **Mac window** in your browser (`http://127.0.0.1:8765/mac`, or the port it prints). Scan
the QR code there with the phone's camera to open the **phone page**. Pairing
lasts, so you only scan once; add the phone page to the home screen for quick access.

| | Mac window | Phone page |
| --- | --- | --- |
| Send | Drop files or use *Choose files…*; they appear on the phone under *Get from Mac* | *Choose files* under *Send to Mac* |
| Receive | Files land in the folder under *Save received files to* | Tap a file under *Get from Mac* |
| Progress | *Transfers* lists every transfer in both directions, live | Each upload shows its own bar; downloads show in Chrome's download list |

The phone page can also push text to the Mac clipboard, or show the Mac clipboard.

## Where files are saved

- **Mac**: set the folder in the Mac window (type a path and *Save*, or *Browse…*). It is remembered across restarts. Default: `~/PhoneShare`.
- **Phone**: downloads go to the phone's Downloads folder. To choose the folder for each file, turn on Chrome menu → Settings → Downloads → *Ask where to save files*. A web page cannot pick the folder itself.

## Options

| Flag | Meaning |
| --- | --- |
| `--dir PATH` | Folder for received files (remembered) |
| `--port N` | Port. Default: the one used last time, starting at `8765`; if another program has taken it, the next free one |
| `--no-open` | Do not open the Mac window automatically |
| `--no-notify` | No macOS notification when a file arrives |
| `--new-token` | Unpair every phone and create a new pairing link |

## Code layout

```
connector.py          launcher (same as `python3 -m macbridge`)
macbridge/
  cli.py              command line options and start-up
  server.py           HTTP server: routes, pairing, streaming files
  state.py            files on offer, transfers in progress, save folder
  settings.py         pairing token and remembered settings
  macos.py            dialogs, clipboard, notifications, Finder
  qr.py               QR code encoder
  web/                the phone page, the Mac window, the "not paired" page
tests/                unit tests, plus server tests against a real local server
```

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

The tests need nothing installed. They use temporary folders and a stand-in for
macOS, so they never touch your clipboard, settings, or real files.

## Notes

- Both devices must be on the same Wi-Fi network. If macOS asks whether Python may accept incoming connections, allow it.
- The phone needs the pairing token in the QR link (stored in `~/.config/android_macbook_connector/`). The Mac window only answers the Mac itself. Traffic is plain HTTP, so use it on a network you trust.
- Files offered to the phone stay available until you remove them with × or stop the server.
- If the router gives the Mac a new IP address, the QR code updates: scan it again.
- Needs only the Python 3 that ships with macOS.
