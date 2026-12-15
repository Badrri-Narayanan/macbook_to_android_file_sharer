"""The HTTP server. The phone pairs with a token; the Mac window only answers the Mac itself."""
import hmac
import json
import os
import secrets
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .qr import qr_svg

COOKIE = "bridge"
CHUNK = 256 * 1024
MAX_CLIP_BYTES = 1024 * 1024
HTML = "text/html; charset=utf-8"


def _page(name):
    with open(os.path.join(os.path.dirname(__file__), "web", name), encoding="utf-8") as handle:
        return handle.read()


PHONE_PAGE, MAC_PAGE, DENIED_PAGE = _page("phone.html"), _page("mac.html"), _page("denied.html")


def safe_name(raw):
    """Reduce a client-supplied name to a plain visible file name, or None."""
    name = os.path.basename(unquote(raw).replace("\\", "/")).strip()
    if not name or name.startswith(".") or "\x00" in name:
        return None
    return name


def lan_address():
    """The Mac's address on the local network. No packets are sent."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


class Bridge(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, state, token, mac, notifications=True, lan_address=lan_address, log=print):
        super().__init__(address, Handler)
        self.state = state
        self.token = token
        self.mac = mac
        self.notifications = notifications
        self.lan_address = lan_address
        self.log = log

    @property
    def port(self):
        return self.server_address[1]

    def link(self):
        """The address the phone opens to pair."""
        return "http://%s:%d/?t=%s" % (self.lan_address(), self.port, self.token)

    def handle_error(self, request, client_address):
        # Phones routinely drop idle connections; that is not worth a traceback.
        if isinstance(sys.exc_info()[1], (ConnectionError, socket.timeout)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MacBridge"
    timeout = 120

    def log_message(self, fmt, *args):
        pass

    def reply(self, status, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def reply_json(self, value):
        self.reply(200, json.dumps(value), "application/json")

    def token_matches(self, value):
        return hmac.compare_digest(value.encode("utf-8"), self.server.token.encode("utf-8"))

    def from_phone(self):
        for part in self.headers.get("Cookie", "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == COOKIE and self.token_matches(value):
                return True
        return False

    def from_mac(self):
        """True for the Mac's own browser. The Host and header checks keep other websites out."""
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        if self.client_address[0] != "127.0.0.1" or host not in ("localhost", "127.0.0.1"):
            return False
        return self.command in ("GET", "HEAD") or self.headers.get("X-Bridge") == "1"

    def deny(self):
        self.close_connection = True
        self.reply(403, DENIED_PAGE, HTML)

    def body_length(self, limit=None):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return -1
        return length if length >= 0 and (limit is None or length <= limit) else -1

    def json_body(self):
        length = self.body_length(64 * 1024)
        try:
            body = json.loads(self.rfile.read(length)) if length > 0 else {}
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    def do_GET(self):
        server, state = self.server, self.server.state
        url = urlsplit(self.path)
        if url.path.startswith("/mac"):
            if not self.from_mac():
                return self.deny()
            if url.path == "/mac":
                return self.reply(200, MAC_PAGE, HTML)
            if url.path == "/mac/state":
                link = server.link()
                return self.reply_json(dict(state.snapshot(), link=link, qr=qr_svg(link)))
            return self.reply(404, "Not found")

        offered = parse_qs(url.query).get("t", [""])[0]
        if offered:
            if not self.token_matches(offered):
                return self.deny()
            cookie = "%s=%s; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax" % (COOKIE, server.token)
            return self.reply(302, headers={"Location": "/", "Set-Cookie": cookie})
        if not self.from_phone():
            if url.path == "/" and self.from_mac():
                return self.reply(302, headers={"Location": "/mac"})
            return self.deny()
        if url.path == "/":
            return self.reply(200, PHONE_PAGE, HTML)
        if url.path == "/api/files":
            return self.reply_json(state.snapshot()["outbox"])
        if url.path == "/api/clip":
            return self.reply(200, server.mac.read_clipboard()[:MAX_CLIP_BYTES])
        if url.path.startswith("/dl/"):
            return self.send_file(url.path[len("/dl/"):])
        self.reply(404, "Not found")

    do_HEAD = do_GET

    def do_POST(self):
        server, state = self.server, self.server.state
        if self.path.startswith("/mac/"):
            if not self.from_mac():
                return self.deny()
            body = self.json_body()
            if self.path == "/mac/pick-files":
                for path in server.mac.choose_files():
                    state.offer(path)
                return self.reply(200)
            if self.path == "/mac/pick-folder":
                chosen = server.mac.choose_folder()
                if not chosen:
                    return self.reply(200)
                ok, detail = state.set_save_dir(chosen)
                return self.reply(200 if ok else 400, detail)
            if self.path == "/mac/save-dir":
                wanted = str(body.get("path", ""))
                if not wanted.strip():
                    return self.reply(400, "Enter a folder path.")
                ok, detail = state.set_save_dir(wanted)
                return self.reply(200 if ok else 400, detail)
            if self.path == "/mac/reveal":
                server.mac.open(state.save_dir)
                return self.reply(200)
            if self.path == "/mac/remove":
                state.withdraw(str(body.get("id", "")))
                return self.reply(200)
            return self.reply(404, "Not found")

        if not self.from_phone():
            return self.deny()
        length = self.body_length(MAX_CLIP_BYTES)
        if self.path != "/api/clip" or length < 0:
            self.close_connection = True
            return self.reply(400, "Bad request")
        text = self.rfile.read(length)
        server.mac.write_clipboard(text)
        server.log("  phone -> Mac  clipboard text (%d bytes)" % len(text))
        self.reply(200, "ok")

    def do_PUT(self):
        server, state = self.server, self.server.state
        staging = self.path.startswith("/mac/stage/")
        if not (self.from_mac() if staging else self.from_phone() and self.path.startswith("/up/")):
            return self.deny()
        name = safe_name(self.path[len("/mac/stage/" if staging else "/up/"):])
        length = self.body_length() if "Content-Length" in self.headers else -1
        if not name or length < 0:
            self.close_connection = True
            return self.reply(400, "Bad upload request")

        if staging:
            final = self.receive(state.stage_dir, name, length)
            if final:
                state.offer(final, staged=True)
                self.reply(200, os.path.basename(final))
            return

        transfer = state.track("in", name, length)
        final = self.receive(state.save_dir, name, length, transfer)
        state.finish(transfer, bool(final))
        if not final:
            return
        saved = os.path.basename(final)
        transfer["name"] = saved
        server.log("  phone -> Mac  %s" % saved)
        if server.notifications:
            server.mac.notify("Received from phone", saved)
        self.reply(200, saved)

    def receive(self, directory, name, length, transfer=None):
        """Stream the request body into `directory`. Returns the saved path, or None after a failure."""
        partial = os.path.join(directory, ".%s.%s.part" % (secrets.token_hex(4), name[:100]))
        remaining = length
        try:
            with open(partial, "wb") as target:
                while remaining > 0:
                    chunk = self.rfile.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    target.write(chunk)
                    remaining -= len(chunk)
                    if transfer:
                        transfer["done"] = length - remaining
            if remaining:
                raise ConnectionError("upload interrupted")
            final = self.server.state.claim_name(directory, name)
            os.replace(partial, final)
            return final
        except (OSError, ConnectionError) as error:
            if os.path.exists(partial):
                os.remove(partial)
            self.close_connection = True
            if remaining == 0:
                self.reply(500, "Could not save: %s" % error)
            return None

    def send_file(self, item_id):
        state = self.server.state
        item = state.find(item_id)
        if not item or not os.path.isfile(item["path"]):
            return self.reply(404, "That file is no longer offered.")
        total = os.path.getsize(item["path"])
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(total))
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(item["name"]))
        self.end_headers()
        if self.command == "HEAD":
            return
        transfer = state.track("out", item["name"], total)
        remaining = total
        try:
            with open(item["path"], "rb") as source:
                while remaining > 0:
                    chunk = source.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
                    transfer["done"] = total - remaining
        except OSError:
            pass
        state.finish(transfer, remaining == 0)
        if remaining:
            self.close_connection = True
        else:
            self.server.log("  Mac -> phone  %s" % item["name"])
