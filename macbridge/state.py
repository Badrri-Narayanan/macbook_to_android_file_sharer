"""What the bridge is doing right now: files on offer, transfers, and the save folder."""
import os
import secrets
import shutil
import tempfile
import threading
import time

HISTORY = 50


class State:
    def __init__(self, settings, clock=time.time):
        self.settings = settings
        self.clock = clock
        self.save_dir = ""
        self.stage_dir = tempfile.mkdtemp(prefix="macbridge-")
        self.lock = threading.Lock()
        self.outbox = []
        self.transfers = []

    def close(self):
        shutil.rmtree(self.stage_dir, ignore_errors=True)

    def set_save_dir(self, raw):
        """Change where received files go and remember it. Returns (ok, path or reason)."""
        path = os.path.abspath(os.path.expanduser(raw.strip()))
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as error:
            return False, "Cannot use that folder: %s" % error.strerror
        if not os.access(path, os.W_OK):
            return False, "That folder is not writable."
        self.save_dir = path
        self.settings.update(save_dir=path)
        return True, path

    def claim_name(self, directory, name):
        """Pick a name that does not clash with an existing file and reserve it."""
        stem, ext = os.path.splitext(name)
        with self.lock:
            candidate, n = name, 0
            while True:
                path = os.path.join(directory, candidate)
                try:
                    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
                    return path
                except FileExistsError:
                    n += 1
                    candidate = "%s (%d)%s" % (stem, n, ext)

    def offer(self, path, staged=False):
        """Make a file on the Mac available to the phone. `staged` files are deleted on withdrawal."""
        if not os.path.isfile(path):
            return None
        item = {"id": secrets.token_hex(6), "name": os.path.basename(path), "path": path,
                "size": os.path.getsize(path), "staged": staged}
        with self.lock:
            self.outbox.insert(0, item)
        return item

    def find(self, item_id):
        with self.lock:
            return next((item for item in self.outbox if item["id"] == item_id), None)

    def withdraw(self, item_id):
        with self.lock:
            gone = [item for item in self.outbox if item["id"] == item_id]
            self.outbox = [item for item in self.outbox if item["id"] != item_id]
        for item in gone:
            if item["staged"]:
                try:
                    os.remove(item["path"])
                except OSError:
                    pass

    def track(self, direction, name, total):
        """Start recording a transfer ("in" = phone to Mac, "out" = Mac to phone)."""
        transfer = {"id": secrets.token_hex(4), "dir": direction, "name": name, "total": total,
                    "done": 0, "state": "active", "started": self.clock(), "ended": None}
        with self.lock:
            self.transfers.insert(0, transfer)
            del self.transfers[HISTORY:]
        return transfer

    def finish(self, transfer, ok):
        transfer["ended"] = self.clock()
        transfer["state"] = "done" if ok else "failed"

    def snapshot(self):
        now = self.clock()
        with self.lock:
            transfers = [dict(t, elapsed=(t["ended"] or now) - t["started"]) for t in self.transfers]
            outbox = [{"id": i["id"], "name": i["name"], "size": i["size"]} for i in self.outbox]
        return {"save_dir": self.save_dir, "outbox": outbox, "transfers": transfers}
