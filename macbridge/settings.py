"""What the bridge remembers between runs: the pairing token and the save folder."""
import json
import os
import secrets

DEFAULT_DIRECTORY = os.path.expanduser("~/.config/android_macbook_connector")
DEFAULT_SAVE_DIR = "~/PhoneShare"


class Settings:
    def __init__(self, directory=DEFAULT_DIRECTORY):
        self.directory = directory
        self.config_path = os.path.join(directory, "config.json")
        self.token_path = os.path.join(directory, "token")

    def load(self):
        try:
            with open(self.config_path) as handle:
                config = json.load(handle)
            return config if isinstance(config, dict) else {}
        except (OSError, ValueError):
            return {}

    def update(self, **values):
        config = dict(self.load(), **values)
        os.makedirs(self.directory, mode=0o700, exist_ok=True)
        with open(self.config_path, "w") as handle:
            json.dump(config, handle, indent=2)

    def token(self):
        """The pairing token. It survives restarts, so a phone bookmark keeps working."""
        try:
            with open(self.token_path) as handle:
                token = handle.read().strip()
            if token:
                return token
        except OSError:
            pass
        token = secrets.token_urlsafe(12)
        os.makedirs(self.directory, mode=0o700, exist_ok=True)
        with open(os.open(self.token_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as handle:
            handle.write(token)
        return token

    def reset_token(self):
        """Forget the token, which unpairs every phone."""
        try:
            os.remove(self.token_path)
        except OSError:
            pass
