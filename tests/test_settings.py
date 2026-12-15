import os
import stat

from macbridge.settings import Settings
from tests.support import TempDirCase


class SettingsTest(TempDirCase):
    def setUp(self):
        super().setUp()
        self.settings = Settings(self.path("config"))

    def test_token_is_created_once_and_then_reused(self):
        token = self.settings.token()
        self.assertGreaterEqual(len(token), 16)
        self.assertEqual(self.settings.token(), token)
        self.assertEqual(Settings(self.path("config")).token(), token)

    def test_token_file_is_private(self):
        self.settings.token()
        self.assertEqual(stat.S_IMODE(os.stat(self.settings.token_path).st_mode), 0o600)

    def test_reset_token_gives_a_new_one(self):
        token = self.settings.token()
        self.settings.reset_token()
        self.assertNotEqual(self.settings.token(), token)

    def test_reset_token_without_a_token_is_harmless(self):
        self.settings.reset_token()

    def test_config_starts_empty(self):
        self.assertEqual(self.settings.load(), {})

    def test_update_keeps_other_values(self):
        self.settings.update(save_dir="/a")
        self.settings.update(other=1)
        self.assertEqual(self.settings.load(), {"save_dir": "/a", "other": 1})

    def test_damaged_config_is_treated_as_empty(self):
        os.makedirs(self.settings.directory)
        for content in ("{not json", "[1, 2]"):
            with open(self.settings.config_path, "w") as handle:
                handle.write(content)
            self.assertEqual(self.settings.load(), {})
