"""Command line entry point."""
import argparse
import signal
import sys

from .macos import Mac
from .server import Bridge
from .settings import DEFAULT_SAVE_DIR, Settings
from .state import State


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="connector.py",
                                     description="Share files between this Mac and a phone over Wi-Fi.")
    parser.add_argument("--dir", help="folder for files received from the phone (remembered; default ~/PhoneShare)")
    parser.add_argument("--port", type=int, default=8765, help="port to listen on (default: 8765)")
    parser.add_argument("--no-open", action="store_true", help="do not open the Mac window in the browser")
    parser.add_argument("--no-notify", action="store_true", help="no macOS notification when a file arrives")
    parser.add_argument("--new-token", action="store_true", help="unpair every phone and create a new pairing link")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    settings, mac = Settings(), Mac()
    if args.new_token:
        settings.reset_token()

    state = State(settings)
    try:
        wanted = args.dir or settings.load().get("save_dir") or DEFAULT_SAVE_DIR
        ok, detail = state.set_save_dir(wanted)
        if not ok:
            sys.exit("%s (%s)" % (detail, wanted))
        try:
            server = Bridge(("0.0.0.0", args.port), state, settings.token(), mac, not args.no_notify)
        except OSError as error:
            sys.exit("Cannot listen on port %d: %s. Try --port with another number." % (args.port, error))

        mac_url = "http://localhost:%d/mac" % server.port
        print()
        print("  Mac window:    " + mac_url + "   (QR code, send files, progress, settings)")
        print("  Phone link:    " + server.link())
        print("  Saving to:     " + state.save_dir)
        print("  Press Ctrl+C to stop.")
        print()
        sys.stdout.flush()
        if not args.no_open:
            mac.open(mac_url)
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n  Stopped.")
        finally:
            server.server_close()
    finally:
        state.close()
