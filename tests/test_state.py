import os

from macbridge.settings import Settings
from macbridge.state import HISTORY, State
from tests.support import TempDirCase


class StateCase(TempDirCase):
    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.settings = Settings(self.path("config"))
        self.state = State(self.settings, clock=lambda: self.now)
        self.addCleanup(self.state.close)


class SaveDirTest(StateCase):
    def test_creates_the_folder_and_remembers_it(self):
        ok, path = self.state.set_save_dir(self.path("new", "inbox"))
        self.assertTrue(ok)
        self.assertTrue(os.path.isdir(path))
        self.assertEqual(self.state.save_dir, path)
        self.assertEqual(self.settings.load()["save_dir"], path)

    def test_expands_home_and_trims_spaces(self):
        ok, path = self.state.set_save_dir("  " + self.path("inbox") + "  ")
        self.assertEqual((ok, path), (True, self.path("inbox")))

    def test_rejects_a_path_that_cannot_be_a_folder(self):
        self.state.set_save_dir(self.path("inbox"))
        blocker = self.write("file.txt")
        ok, reason = self.state.set_save_dir(os.path.join(blocker, "sub"))
        self.assertFalse(ok)
        self.assertIn("Cannot use that folder", reason)
        self.assertEqual(self.state.save_dir, self.path("inbox"))
        self.assertEqual(self.settings.load()["save_dir"], self.path("inbox"))

    def test_rejects_a_read_only_folder(self):
        locked = self.path("locked")
        os.mkdir(locked, 0o500)
        self.addCleanup(os.chmod, locked, 0o700)
        self.assertEqual(self.state.set_save_dir(locked), (False, "That folder is not writable."))


class ClaimNameTest(StateCase):
    def test_numbers_names_that_are_taken(self):
        claimed = [os.path.basename(self.state.claim_name(self.tmp, "photo.jpg")) for _ in range(3)]
        self.assertEqual(claimed, ["photo.jpg", "photo (1).jpg", "photo (2).jpg"])

    def test_reserves_the_name_on_disk(self):
        self.assertTrue(os.path.exists(self.state.claim_name(self.tmp, "a")))


class OutboxTest(StateCase):
    def test_offered_file_is_listed_newest_first_without_its_path(self):
        self.state.offer(self.write("one.txt", b"1"))
        item = self.state.offer(self.write("two.txt", b"22"))
        self.assertEqual(self.state.snapshot()["outbox"],
                         [{"id": item["id"], "name": "two.txt", "size": 2},
                          {"id": self.state.outbox[1]["id"], "name": "one.txt", "size": 1}])
        self.assertEqual(self.state.find(item["id"])["path"], self.path("two.txt"))

    def test_missing_file_and_folder_are_not_offered(self):
        self.assertIsNone(self.state.offer(self.path("missing")))
        self.assertIsNone(self.state.offer(self.tmp))
        self.assertEqual(self.state.outbox, [])

    def test_withdrawing_leaves_the_users_own_file_alone(self):
        path = self.write("mine.txt")
        self.state.withdraw(self.state.offer(path)["id"])
        self.assertEqual(self.state.outbox, [])
        self.assertTrue(os.path.exists(path))

    def test_withdrawing_deletes_a_staged_copy(self):
        path = os.path.join(self.state.stage_dir, "copy.txt")
        open(path, "w").close()
        self.state.withdraw(self.state.offer(path, staged=True)["id"])
        self.assertFalse(os.path.exists(path))

    def test_withdrawing_an_unknown_id_does_nothing(self):
        self.state.offer(self.write("a"))
        self.state.withdraw("nope")
        self.assertEqual(len(self.state.outbox), 1)

    def test_close_removes_the_staging_folder(self):
        self.state.close()
        self.assertFalse(os.path.exists(self.state.stage_dir))


class TransferTest(StateCase):
    def test_reports_progress_and_elapsed_time(self):
        transfer = self.state.track("in", "a.bin", 100)
        transfer["done"] = 40
        self.now += 2
        shown = self.state.snapshot()["transfers"][0]
        self.assertEqual((shown["dir"], shown["name"], shown["done"], shown["total"], shown["state"], shown["elapsed"]),
                         ("in", "a.bin", 40, 100, "active", 2))

    def test_elapsed_time_stops_when_finished(self):
        transfer = self.state.track("out", "a.bin", 100)
        self.now += 3
        self.state.finish(transfer, True)
        self.now += 60
        shown = self.state.snapshot()["transfers"][0]
        self.assertEqual((shown["state"], shown["elapsed"]), ("done", 3))

    def test_failed_transfer_is_marked(self):
        transfer = self.state.track("in", "a.bin", 100)
        self.state.finish(transfer, False)
        self.assertEqual(self.state.snapshot()["transfers"][0]["state"], "failed")

    def test_keeps_only_recent_history_newest_first(self):
        for i in range(HISTORY + 5):
            self.state.track("in", str(i), 1)
        names = [t["name"] for t in self.state.snapshot()["transfers"]]
        self.assertEqual(len(names), HISTORY)
        self.assertEqual(names[0], str(HISTORY + 4))
