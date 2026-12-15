"""Command line entry point."""
import argparse
import signal
import socket
import sys

from .macos import Mac
from .server import Bridge
from .settings import DEFAULT_SAVE_DIR, Settings
from .state import State

DEFAULT_PORT = 8765
PORTS_TO_TRY = 20


def port_in_use(port):
    """True if another program already answers on this port on the Mac itself.

    The server's bind alone cannot tell: it allows address reuse, so macOS lets it share a
    port that another program holds on 127.0.0.1, and the Mac window would reach that program.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def choose_port(requested, remembered, in_use=port_in_use):
    """The port to listen on, or None if the one asked for with --port is taken.

    Without --port, start from the port used last time, so the phone's saved link keeps
    working, and move up to the next free one if another program has taken it.
    """
    if requested:
        return None if in_use(requested) else requested
    start = remembered or DEFAULT_PORT
    return next((port for port in range(start, start + PORTS_TO_TRY) if not in_use(port)), None)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="connector.py",
                                     description="Share files between this Mac and a phone over Wi-Fi.")
    parser.add_argument("--dir", help="folder for files received from the phone (remembered; default ~/PhoneShare)")
    parser.add_argument("--port", type=int,
                        help="port to listen on (default: the last one used, starting at %d)" % DEFAULT_PORT)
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
        remembered = settings.load().get("port")
        port = choose_port(args.port, remembered)
        if port is None:
            if args.port:
                sys.exit("Port %d is already used by another program. Try --port with another number." % args.port)
            sys.exit("No free port found from %d to %d. Try --port with another number."
                     % (remembered or DEFAULT_PORT, (remembered or DEFAULT_PORT) + PORTS_TO_TRY - 1))
        try:
            server = Bridge(("0.0.0.0", port), state, settings.token(), mac, not args.no_notify)
        except OSError as error:
            sys.exit("Cannot listen on port %d: %s. Try --port with another number." % (port, error))
        settings.update(port=port)

        mac_url = "http://127.0.0.1:%d/mac" % server.port
        print()
        if remembered and port != remembered:
            print("  Port %d is now used by another program, so the bridge moved to %d." % (remembered, port))
            print("  Scan the new QR code on your phone.")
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
