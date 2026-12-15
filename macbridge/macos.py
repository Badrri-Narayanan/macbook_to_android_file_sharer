"""Everything that touches macOS itself. Tests replace `Mac` with a fake."""
import os
import subprocess

_PICK_FILES = '''activate
set out to ""
repeat with f in (choose file with prompt "Choose files to send to your phone" with multiple selections allowed)
    set out to out & POSIX path of f & linefeed
end repeat
return out'''

_PICK_FOLDER = '''activate
return POSIX path of (choose folder with prompt "Save files received from your phone to")'''

_NOTIFY = ["-e", "on run argv", "-e",
           "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run"]

_UTF8 = dict(os.environ, LC_CTYPE="UTF-8")


def _ask(script):
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return [line for line in result.stdout.splitlines() if line.strip()]


class Mac:
    def choose_files(self):
        """Show the native file chooser. Returns the chosen paths (empty if cancelled)."""
        return _ask(_PICK_FILES)

    def choose_folder(self):
        """Show the native folder chooser. Returns the path, or None if cancelled."""
        chosen = _ask(_PICK_FOLDER)
        return chosen[0] if chosen else None

    def notify(self, title, message):
        try:
            subprocess.Popen(["osascript"] + _NOTIFY + [title, message],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def read_clipboard(self):
        return subprocess.run(["pbpaste"], capture_output=True, env=_UTF8).stdout

    def write_clipboard(self, data):
        subprocess.run(["pbcopy"], input=data, env=_UTF8)

    def open(self, target):
        """Open a folder in Finder or a URL in the default browser."""
        subprocess.Popen(["open", target])
