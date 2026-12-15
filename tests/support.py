"""Shared test helpers: a fake Mac and a real server on a spare port."""
import http.client
import os
import shutil
import tempfile
import threading
import time
import unittest

from macbridge.server import Bridge
from macbridge.settings import Settings
from macbridge.state import State

TOKEN = "test-token"
MAC = {"X-Bridge": "1"}
PHONE = {"Cookie": "bridge=" + TOKEN}


class FakeMac:
    """Stands in for macbridge.macos.Mac so tests never touch the real clipboard or dialogs."""

    def __init__(self):
        self.clipboard = b""
        self.notifications = []
        self.opened = []
        self.files_to_choose = []
        self.folder_to_choose = None

    def choose_files(self):
        return list(self.files_to_choose)

    def choose_folder(self):
        return self.folder_to_choose

    def notify(self, title, message):
        self.notifications.append((title, message))

    def read_clipboard(self):
        return self.clipboard

    def write_clipboard(self, data):
        self.clipboard = data

    def open(self, target):
        self.opened.append(target)


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="macbridge-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, data=b"data"):
        with open(self.path(name), "wb") as handle:
            handle.write(data)
        return self.path(name)


class ServerCase(TempDirCase):
    """Runs a Bridge on a spare loopback port for each test."""

    def setUp(self):
        super().setUp()
        self.settings = Settings(self.path("config"))
        self.state = State(self.settings)
        self.addCleanup(self.state.close)
        self.state.set_save_dir(self.path("inbox"))
        self.mac = FakeMac()
        self.logged = []
        self.server = Bridge(("127.0.0.1", 0), self.state, TOKEN, self.mac,
                             lan_address=lambda: "192.168.1.50", log=self.logged.append)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        """Returns (status, headers, body bytes)."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def wait_for(self, condition, timeout=3):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return
            time.sleep(0.01)
        self.fail("condition not met within %ss" % timeout)
