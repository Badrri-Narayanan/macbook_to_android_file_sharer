import json
import os
import socket

from macbridge.server import safe_name
from tests.support import MAC, PHONE, TOKEN, ServerCase, TempDirCase


class SafeNameTest(TempDirCase):
    def test_keeps_ordinary_names(self):
        self.assertEqual(safe_name("holiday%20photo.jpg"), "holiday photo.jpg")
        self.assertEqual(safe_name("r%C3%A9sum%C3%A9.pdf"), "résumé.pdf")

    def test_strips_folders(self):
        self.assertEqual(safe_name("..%2F..%2Fetc%2Fpasswd"), "passwd")
        self.assertEqual(safe_name("C%3A%5CUsers%5Cme%5Ca.txt"), "a.txt")

    def test_rejects_empty_hidden_and_dot_names(self):
        for raw in ("", "%20", ".bashrc", "..", "a%2F..", "x%2F"):
            self.assertIsNone(safe_name(raw), raw)


class PairingTest(ServerCase):
    def test_right_token_sets_cookie_and_redirects(self):
        status, headers, _ = self.request("GET", "/?t=" + TOKEN)
        self.assertEqual((status, headers["Location"]), (302, "/"))
        self.assertIn("bridge=" + TOKEN, headers["Set-Cookie"])
        self.assertIn("HttpOnly", headers["Set-Cookie"])

    def test_wrong_token_is_refused(self):
        status, headers, _ = self.request("GET", "/?t=wrong")
        self.assertEqual(status, 403)
        self.assertIsNone(headers["Set-Cookie"])

    def test_paired_phone_gets_the_phone_page(self):
        status, _, body = self.request("GET", "/", headers=PHONE)
        self.assertEqual(status, 200)
        self.assertIn(b"Send to Mac", body)

    def test_unpaired_requests_are_refused(self):
        wrong = {"Cookie": "bridge=wrong"}
        for method, path, headers in (("GET", "/api/files", {}), ("GET", "/api/clip", {}), ("GET", "/dl/abc", {}),
                                      ("PUT", "/up/a.txt", {}), ("POST", "/api/clip", {}), ("GET", "/api/files", wrong)):
            status, _, _ = self.request(method, path, body=b"x" if method != "GET" else None, headers=headers)
            self.assertEqual(status, 403, "%s %s" % (method, path))
        self.assertEqual(os.listdir(self.state.save_dir), [])


class PhoneToMacTest(ServerCase):
    def upload(self, name, data):
        return self.request("PUT", "/up/" + name, body=data, headers=PHONE)

    def saved(self, name):
        with open(os.path.join(self.state.save_dir, name), "rb") as handle:
            return handle.read()

    def test_upload_lands_in_the_save_folder(self):
        data = os.urandom(700 * 1024)
        status, _, body = self.upload("clip%20one.mp4", data)
        self.assertEqual((status, body), (200, b"clip one.mp4"))
        self.assertEqual(self.saved("clip one.mp4"), data)

    def test_upload_is_recorded_announced_and_logged(self):
        self.upload("a.txt", b"hello")
        transfer = self.state.snapshot()["transfers"][0]
        self.assertEqual((transfer["dir"], transfer["name"], transfer["done"], transfer["total"], transfer["state"]),
                         ("in", "a.txt", 5, 5, "done"))
        self.assertEqual(self.mac.notifications, [("Received from phone", "a.txt")])
        self.assertEqual(self.logged, ["  phone -> Mac  a.txt"])

    def test_notifications_can_be_turned_off(self):
        self.server.notifications = False
        self.upload("a.txt", b"hello")
        self.assertEqual(self.mac.notifications, [])

    def test_same_name_twice_keeps_both(self):
        self.upload("a.txt", b"first")
        _, _, body = self.upload("a.txt", b"second")
        self.assertEqual(body, b"a (1).txt")
        self.assertEqual((self.saved("a.txt"), self.saved("a (1).txt")), (b"first", b"second"))
        self.assertEqual(self.state.snapshot()["transfers"][0]["name"], "a (1).txt")

    def test_upload_cannot_escape_the_save_folder(self):
        status, _, body = self.upload("..%2F..%2Fescaped.txt", b"x")
        self.assertEqual((status, body), (200, b"escaped.txt"))
        self.assertEqual(os.listdir(self.state.save_dir), ["escaped.txt"])
        self.assertFalse(os.path.exists(self.path("escaped.txt")))

    def test_hidden_file_name_is_refused(self):
        status, _, _ = self.upload(".zshrc", b"x")
        self.assertEqual(status, 400)
        self.assertEqual(os.listdir(self.state.save_dir), [])

    def test_empty_file_is_accepted(self):
        status, _, _ = self.upload("empty.txt", b"")
        self.assertEqual((status, self.saved("empty.txt")), (200, b""))

    def test_upload_follows_a_changed_save_folder(self):
        self.state.set_save_dir(self.path("elsewhere"))
        self.upload("a.txt", b"x")
        self.assertEqual(os.listdir(self.path("elsewhere")), ["a.txt"])
        self.assertEqual(os.listdir(self.path("inbox")), [])

    def test_interrupted_upload_leaves_nothing_behind(self):
        connection = socket.create_connection(("127.0.0.1", self.server.port))
        connection.sendall(("PUT /up/big.bin HTTP/1.1\r\nHost: x\r\nCookie: bridge=%s\r\n"
                            "Content-Length: 1000\r\n\r\n" % TOKEN).encode() + b"x" * 100)
        connection.close()
        self.wait_for(lambda: self.state.transfers and self.state.transfers[0]["state"] == "failed")
        self.assertEqual(os.listdir(self.state.save_dir), [])
        self.assertEqual(self.mac.notifications, [])


class MacToPhoneTest(ServerCase):
    def test_offered_file_can_be_listed_and_downloaded(self):
        data = os.urandom(600 * 1024)
        item = self.state.offer(self.write("trip photo.jpg", data))
        _, _, listing = self.request("GET", "/api/files", headers=PHONE)
        self.assertEqual(json.loads(listing), [{"id": item["id"], "name": "trip photo.jpg", "size": len(data)}])

        status, headers, body = self.request("GET", "/dl/" + item["id"], headers=PHONE)
        self.assertEqual((status, body), (200, data))
        self.assertEqual(headers["Content-Disposition"], "attachment; filename*=UTF-8''trip%20photo.jpg")
        self.wait_for(lambda: self.state.transfers[0]["state"] == "done")
        transfer = self.state.snapshot()["transfers"][0]
        self.assertEqual((transfer["dir"], transfer["name"], transfer["done"]), ("out", "trip photo.jpg", len(data)))

    def test_only_offered_files_can_be_downloaded(self):
        self.write("secret.txt")
        for target in ("nope", "secret.txt", "..%2Fsecret.txt"):
            status, _, _ = self.request("GET", "/dl/" + target, headers=PHONE)
            self.assertEqual(status, 404)

    def test_withdrawn_or_deleted_file_is_gone(self):
        first = self.state.offer(self.write("a.txt"))
        second = self.state.offer(self.write("b.txt"))
        self.state.withdraw(first["id"])
        os.remove(self.path("b.txt"))
        for item in (first, second):
            status, _, _ = self.request("GET", "/dl/" + item["id"], headers=PHONE)
            self.assertEqual(status, 404)
        self.assertEqual(self.state.transfers, [])

    def test_head_request_is_not_counted_as_a_transfer(self):
        item = self.state.offer(self.write("a.txt", b"12345"))
        status, headers, body = self.request("HEAD", "/dl/" + item["id"], headers=PHONE)
        self.assertEqual((status, headers["Content-Length"], body), (200, "5", b""))
        self.assertEqual(self.state.transfers, [])


class ClipboardTest(ServerCase):
    def test_phone_can_set_and_read_the_mac_clipboard(self):
        status, _, _ = self.request("POST", "/api/clip", body="héllo".encode(), headers=PHONE)
        self.assertEqual((status, self.mac.clipboard), (200, "héllo".encode()))
        _, _, body = self.request("GET", "/api/clip", headers=PHONE)
        self.assertEqual(body, "héllo".encode())

    def test_oversized_text_is_refused(self):
        # The server refuses on the declared size alone, before any of the text is sent.
        connection = socket.create_connection(("127.0.0.1", self.server.port), timeout=5)
        self.addCleanup(connection.close)
        connection.sendall(("POST /api/clip HTTP/1.1\r\nHost: x\r\nCookie: bridge=%s\r\n"
                            "Content-Length: %d\r\n\r\n" % (TOKEN, 1024 * 1024 + 1)).encode())
        self.assertTrue(connection.recv(64).startswith(b"HTTP/1.1 400"))
        self.assertEqual(self.mac.clipboard, b"")


class MacWindowTest(ServerCase):
    def post(self, path, body=None, headers=MAC):
        return self.request("POST", path, body=json.dumps(body) if body is not None else None, headers=headers)

    def test_root_sends_the_mac_to_its_window(self):
        status, headers, _ = self.request("GET", "/")
        self.assertEqual((status, headers["Location"]), (302, "/mac"))
        status, _, body = self.request("GET", "/mac")
        self.assertEqual(status, 200)
        self.assertIn(b"Connect your phone", body)

    def test_state_has_pairing_link_qr_and_save_folder(self):
        _, _, body = self.request("GET", "/mac/state")
        state = json.loads(body)
        self.assertEqual(state["link"], "http://192.168.1.50:%d/?t=%s" % (self.server.port, TOKEN))
        self.assertTrue(state["qr"].startswith("<svg"))
        self.assertEqual(state["save_dir"], self.path("inbox"))
        self.assertEqual((state["outbox"], state["transfers"]), ([], []))

    def test_other_websites_cannot_reach_the_mac_window(self):
        # A page on another site reaches this server with its own Host, or cannot add the custom header.
        status, _, _ = self.request("GET", "/mac/state", headers={"Host": "evil.example:%d" % self.server.port})
        self.assertEqual(status, 403)
        for path in ("/mac/save-dir", "/mac/reveal", "/mac/remove", "/mac/pick-files", "/mac/pick-folder"):
            status, _, _ = self.post(path, {"path": self.path("x")}, headers={})
            self.assertEqual(status, 403, path)
        status, _, _ = self.request("PUT", "/mac/stage/a.txt", body=b"x")
        self.assertEqual(status, 403)
        self.assertEqual(self.state.save_dir, self.path("inbox"))
        self.assertEqual(self.mac.opened, [])

    def test_phone_cookie_does_not_open_the_mac_window(self):
        status, _, _ = self.request("GET", "/mac/state", headers=dict(PHONE, Host="192.168.1.50:8765"))
        self.assertEqual(status, 403)

    def test_save_folder_can_be_typed(self):
        status, _, body = self.post("/mac/save-dir", {"path": self.path("typed")})
        self.assertEqual((status, body.decode()), (200, self.path("typed")))
        self.assertEqual(self.state.save_dir, self.path("typed"))

    def test_bad_save_folder_is_explained_and_ignored(self):
        blocker = self.write("file.txt")
        status, _, body = self.post("/mac/save-dir", {"path": os.path.join(blocker, "sub")})
        self.assertEqual(status, 400)
        self.assertIn(b"Cannot use that folder", body)
        status, _, _ = self.post("/mac/save-dir", {"path": "  "})
        self.assertEqual(status, 400)
        self.assertEqual(self.state.save_dir, self.path("inbox"))

    def test_save_folder_can_be_browsed_for(self):
        self.mac.folder_to_choose = self.path("picked")
        status, _, body = self.post("/mac/pick-folder")
        self.assertEqual((status, body.decode()), (200, self.path("picked")))
        self.assertEqual(self.state.save_dir, self.path("picked"))

    def test_cancelled_folder_chooser_changes_nothing(self):
        status, _, body = self.post("/mac/pick-folder")
        self.assertEqual((status, body), (200, b""))
        self.assertEqual(self.state.save_dir, self.path("inbox"))

    def test_chosen_files_are_offered_in_place(self):
        self.mac.files_to_choose = [self.write("a.txt"), self.write("b.txt")]
        self.post("/mac/pick-files")
        self.assertEqual(sorted(item["path"] for item in self.state.outbox), self.mac.files_to_choose)
        self.assertFalse(any(item["staged"] for item in self.state.outbox))

    def test_dropped_file_is_staged_then_removed_on_withdrawal(self):
        status, _, _ = self.request("PUT", "/mac/stage/dropped.txt", body=b"dropped", headers=MAC)
        self.assertEqual(status, 200)
        item = self.state.outbox[0]
        self.assertEqual((item["name"], item["size"], item["staged"]), ("dropped.txt", 7, True))
        self.assertEqual(os.path.dirname(item["path"]), self.state.stage_dir)
        self.assertEqual(self.state.transfers, [])

        _, _, body = self.request("GET", "/dl/" + item["id"], headers=PHONE)
        self.assertEqual(body, b"dropped")
        self.post("/mac/remove", {"id": item["id"]})
        self.assertEqual(self.state.outbox, [])
        self.assertFalse(os.path.exists(item["path"]))

    def test_reveal_opens_the_save_folder(self):
        self.post("/mac/reveal")
        self.assertEqual(self.mac.opened, [self.path("inbox")])

    def test_unknown_mac_routes_are_not_found(self):
        self.assertEqual(self.request("GET", "/mac/nope")[0], 404)
        self.assertEqual(self.post("/mac/nope")[0], 404)
